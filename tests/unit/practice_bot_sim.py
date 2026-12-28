"""Test doubles for the practice bot: a scripted model, a small fake Ollama over loopback, and a running server."""

from __future__ import annotations

import contextlib
import gc
import http.client
import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from vaa_reference_agent import gemini
from vaa_reference_agent.contract import Turn, TurnRequest
from vaa_reference_agent.gemini import GeminiModel
from vaa_reference_agent.llm import Answer, ModelError, ToolRequest, model_timeout, model_unreachable, read_answer
from vaa_reference_agent.loop import LLMAgent
from vaa_reference_agent.server import make_server
from vaa_reference_agent.state import CallState

CASES = Path(__file__).resolve().parents[2] / "evals" / "datasets" / "practice_bot_cases.jsonl"
MODEL = "fake:1b"


def load_cases() -> list[dict[str, Any]]:
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]
    gc.freeze()  # they stay until the end: without this, every garbage collection of the suite walks through them
    return cases


@dataclass
class Seen:
    """One call of the model."""

    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] | None
    timeout: float


class ScriptedModel:
    """Plays a list of steps: the dataset's `model` steps, or an Answer, or a function to run first."""

    name = MODEL

    def __init__(self, *steps: Any) -> None:
        self.steps = list(steps)
        self.seen: list[Seen] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        self.seen.append(Seen(list(messages), tools, timeout))
        step = self.steps.pop(0)
        if callable(step):
            step = step()
        if isinstance(step, Answer):
            return step
        return self.answer(step)

    def answer(self, step: dict[str, Any]) -> Answer:
        if "fail" in step:
            raise model_timeout() if step["fail"] == "timeout" else model_unreachable()
        status, body = wire(step)
        return read_answer(status, body)


def wire(step: dict[str, Any]) -> tuple[int, bytes]:
    """A dataset step as Ollama would send it."""
    if "message" in step:
        return 200, json.dumps({"model": MODEL, "message": step["message"], "done": True}).encode()
    return int(step["status"]), str(step["body"]).encode()


def gemini_wire(step: dict[str, Any], number: int = 0) -> tuple[int, bytes]:
    """A dataset step as Google would send it: every call has an id and a signature. `number` makes them unique."""
    if "message" in step:
        return 200, json.dumps(_gemini_reply(step["message"], number)).encode()
    status, body = int(step["status"]), str(step["body"])
    try:
        reply = json.loads(body)
    except ValueError:
        return status, body.encode()
    if isinstance(reply, dict) and isinstance(reply.get("message"), dict):
        extra = {k: v for k, v in reply.items() if k != "message"}
        body = json.dumps({**extra, **_gemini_reply(reply["message"], number)})
    return status, body.encode()


def _gemini_reply(message: dict[str, Any], number: int) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if message.get("content") is not None:
        parts.append({"text": message["content"]})
    calls = message.get("tool_calls")
    for i, call in enumerate(calls if isinstance(calls, list) else [] if calls is None else [calls]):
        function = call.get("function") if isinstance(call, dict) else None
        if isinstance(function, dict):
            function = {k: v for k, v in function.items() if k == "name"} | {
                "args": function.get("arguments"),
                "id": f"id-{number}-{i}",
            }
        parts.append({"functionCall": function, "thoughtSignature": f"signature-{number}-{i}"})
    return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}]}


def check_gemini_payload(payload: dict[str, Any], sent: list[list[dict[str, Any]]]) -> None:
    """Google's rules for a request. `sent`: the parts of the model's answers with calls so far in this turn."""
    contents = payload["contents"]
    assert contents[-1]["role"] == "user"
    signed = [c["parts"] for c in contents if any("thoughtSignature" in part for part in c["parts"])]
    assert signed == sent, "calls of this turn must come back unchanged"
    for i, content in enumerate(contents):
        assert set(content) == {"role", "parts"} and content["role"] in ("user", "model") and content["parts"]
        if content["parts"] not in sent:  # what Google sent itself may hold an empty text
            assert all(part.get("text") != "" for part in content["parts"])
        calls = [part["functionCall"] for part in content["parts"] if "functionCall" in part]
        if calls:
            assert content["role"] == "model" and i > 0 and contents[i - 1]["role"] == "user"
            answers = [part["functionResponse"] for part in contents[i + 1]["parts"]]
            assert [(a["name"], a.get("id")) for a in answers] == [(c["name"], c.get("id")) for c in calls]
            assert all(isinstance(a["response"], dict) for a in answers)
        elif any("functionResponse" in part for part in content["parts"]):
            assert any("functionCall" in part for part in contents[i - 1]["parts"])


class ScriptedGemini(ScriptedModel):
    """The same steps, through the real Gemini client: only its HTTP request is replaced."""

    def __init__(self) -> None:
        super().__init__()
        self._sent: list[list[dict[str, Any]]] = []  # parts of the answers with calls in this turn
        self._client = GeminiModel("gemini:fake-1", "test-key")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        if not self.seen:
            self._sent = []
        return super().chat(messages, tools, timeout)

    def answer(self, step: dict[str, Any]) -> Answer:
        def post(url: str, payload: dict[str, Any], timeout: float, headers: dict[str, str]) -> tuple[int, bytes]:
            check_gemini_payload(payload, self._sent)
            assert ("tools" in payload) == (self.seen[-1].tools is not None)
            if "fail" in step:
                raise model_timeout() if step["fail"] == "timeout" else model_unreachable()
            return gemini_wire(step, len(self.seen))

        seen = self.seen[-1]
        names = vars(gemini)  # `mock.patch` is slow, and this runs 6,000 times
        real, names["post_json"] = names["post_json"], post
        try:
            answer = self._client.chat(seen.messages, seen.tools, seen.timeout)
        finally:
            names["post_json"] = real
        if answer.raw is not None:
            self._sent.append(json.loads(json.dumps(answer.raw)))
        return answer


def tool(name: str, **args: Any) -> Answer:
    return Answer("", (ToolRequest(name, args),))


def ask(text: str, *history: tuple[str, str], conversation: str = "c1", **context: Any) -> TurnRequest:
    turns = tuple(Turn(role, said) for role, said in history)
    return TurnRequest(conversation, text, turns, {"now": "2026-12-28T11:00", **context})


def state_view(state: CallState) -> dict[str, Any]:
    """The saved state in the dataset's form."""
    promise = state.promise(state.customer.loan_id)
    return {
        "looked_up": state.looked_up,
        "promise": promise and {"amount": promise.amount, "date": promise.date.isoformat()},
        "callback": state.callback and state.callback.isoformat(timespec="minutes"),
        "transfer": state.transfer,
        "ended": state.ended,
        "outcome": state.outcome,
    }


def saved_state(agent: LLMAgent, conversation: str = "c1") -> dict[str, Any]:
    return state_view(agent.store.get(conversation, lambda: CallState(clock=datetime(2026, 12, 28))).state)


def play(agent: LLMAgent, request: TurnRequest) -> dict[str, Any]:
    """The outcome of a turn in the dataset's form."""
    try:
        reply = agent.turn(request)
    except ModelError as e:
        return {"status": int(e.status), "error": e.code}
    return {
        "status": 200,
        "reply": reply["agent_utterance"],
        "tool_calls": reply["tool_calls"],
        "end_call": reply["end_call"],
    }


@contextlib.contextmanager
def served(agent: LLMAgent | None) -> Iterator[int]:
    """The bot's own HTTP server on a free port."""
    server = make_server("127.0.0.1", 0, agent)
    with _running(server):
        yield int(server.server_address[1])


@contextlib.contextmanager
def _running(server: HTTPServer) -> Iterator[None]:
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.005}, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def call(
    port: int, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
    try:
        connection.request(method, path, data, {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        connection.close()


def turn_body(text: str = "", history: list[dict[str, str]] | None = None, **more: Any) -> dict[str, Any]:
    base = {"schema_version": "1", "conversation_id": "c1", "history": history or [], "user_utterance": text}
    return {**base, "scenario_context": {"now": "2026-12-28T11:00"}, **more}


class FakeOllama(HTTPServer):
    """Answers `POST /api/chat` one at a time with `answer(handler)`; keeps what it was sent."""

    def __init__(self, answer: Callable[[BaseHTTPRequestHandler], None]) -> None:
        self.requests: list[tuple[str, dict[str, str], Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, sent))
                answer(self)

            def do_GET(self) -> None:
                outer.requests.append((self.path, {}, None))
                self.send_error(500)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
                pass

        super().__init__(("127.0.0.1", 0), Handler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # the bot hangs up on purpose

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


@contextlib.contextmanager
def fake_ollama(answer: Callable[[BaseHTTPRequestHandler], None]) -> Iterator[FakeOllama]:
    server = FakeOllama(answer)
    with _running(server):
        yield server


def send(handler: BaseHTTPRequestHandler, status: int, body: bytes, **headers: str) -> None:
    handler.send_response(status)
    handler.send_header("Content-Length", str(len(body)))
    for name, value in headers.items():
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(body)
