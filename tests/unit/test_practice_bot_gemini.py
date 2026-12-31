"""The practice bot with a model at Google: what is sent, every error, the key, the page. No test calls Google."""

from __future__ import annotations

import contextlib
import json
import logging
import socket
import ssl
import threading
import time
import traceback
from collections.abc import Iterator
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from typing import Any

import pytest
from practice_bot_sim import (
    ScriptedModel,
    ask,
    call,
    check_gemini_payload,
    fake_ollama,
    play,
    saved_state,
    send,
    served,
    turn_body,
)

from vaa_reference_agent import gemini, llm, page
from vaa_reference_agent import server as srv
from vaa_reference_agent.contract import Turn
from vaa_reference_agent.gemini import GeminiModel, generation_config, make_payload, read_gemini_answer
from vaa_reference_agent.llm import Answer, ConfigError, ModelError, OllamaModel, ToolRequest, model_timeout
from vaa_reference_agent.loop import LLMAgent, _size, build_messages
from vaa_reference_agent.prompt import SILENCE, system_prompt
from vaa_reference_agent.state import DEFAULT_CUSTOMER, CallState
from vaa_reference_agent.tools import TOOL_SPECS

pytestmark = pytest.mark.unit

NAME = "gemini:gemini-3.5-flash-lite"
KEY = "test-key-hunter2-not-real"
LOOKUP = {
    "functionCall": {"name": "lookup_account", "args": {}, "id": "id-1"},
    "thoughtSignature": "c2lnbmF0dXJl",
    "somethingNew": {"kept": True},
}


def _body(*parts: Any, finish: str | None = "STOP", **more: Any) -> bytes:
    candidate: dict[str, Any] = {"content": {"role": "model", "parts": list(parts)}}
    if finish:
        candidate["finishReason"] = finish
    return json.dumps({"candidates": [candidate], **more}).encode()


HELLO = _body({"text": "Hello."})


# ---------- what is sent ----------


def test_a_turn_with_a_tool_as_google_sees_it(monkeypatch: pytest.MonkeyPatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # nothing listens there
    monkeypatch.setenv("NO_PROXY", "")
    thought = {"text": "hmm", "thought": True, "thoughtSignature": "dGhvdWdodA=="}
    answers = [_body(thought, LOOKUP, LOOKUP | {"thoughtSignature": "Mg=="}), HELLO]
    with fake_ollama(lambda handler: send(handler, 200, answers.pop(0))) as google:
        agent = LLMAgent(GeminiModel(NAME, KEY, google.url))
        reply = agent.turn(ask("Yes, this is Arjun.", ("agent", "Hello?")))
    assert reply["agent_utterance"] == "Hello."
    assert [c["name"] for c in reply["tool_calls"]] == ["lookup_account"] * 2
    (path, headers, first), (_, _, second) = google.requests
    assert path == "/v1beta/models/gemini-3.5-flash-lite:generateContent"  # no key in the address
    assert headers["x-goog-api-key"] == KEY and "authorization" not in headers and "cookie" not in headers
    assert KEY not in json.dumps([first, second])
    start = [
        {"role": "model", "parts": [{"text": "Hello?"}]},
        {"role": "user", "parts": [{"text": "Yes, this is Arjun."}]},
    ]
    assert first == {
        "systemInstruction": {"parts": [{"text": system_prompt(DEFAULT_CUSTOMER, datetime(2026, 12, 28, 11))}]},
        "contents": start,
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 1200,
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
        "tools": [{"functionDeclarations": [spec["function"] for spec in TOOL_SPECS]}],
    }
    sent_back = [thought, LOOKUP, LOOKUP | {"thoughtSignature": "Mg=="}]
    result = reply["tool_calls"][0]["result"]
    response = {"functionResponse": {"name": "lookup_account", "id": "id-1", "response": result}}
    assert second["contents"] == [
        *start,
        {"role": "model", "parts": sent_back},
        {"role": "user", "parts": [response, response]},
    ]
    check_gemini_payload(second, [sent_back])


def test_the_last_call_has_no_tools():
    assert "tools" not in make_payload("gemini-3.5-flash-lite", [{"role": "user", "content": "hi"}], None)


@pytest.mark.parametrize(
    ("name", "tokens", "thinking"),
    [
        ("gemini-3.5-flash-lite", 1200, {"thinkingLevel": "minimal"}),
        ("gemini-3-flash-preview", 1200, {"thinkingLevel": "minimal"}),
        ("gemini-3.1-pro-preview", 4200, {"thinkingLevel": "low"}),
        ("gemini-2.5-flash-lite", 200, {"thinkingBudget": 0}),
        ("gemini-2.5-pro", 1200, {"thinkingBudget": 128}),
        ("gemini-2.0-flash", 200, None),
        ("gemini-flash-latest", 200, None),
        ("gemma-3-27b-it", 200, None),
    ],
)
def test_thinking_is_as_low_as_the_model_allows(name: str, tokens: int, thinking: Any):
    config = generation_config(name)
    assert config.pop("thinkingConfig", None) == thinking
    assert config == {"temperature": 0, "maxOutputTokens": tokens}


@pytest.mark.parametrize(
    "history",
    [
        (),
        (("agent", "A"),),
        (("agent", "A"), ("user", "B")),
        (("agent", "A"), ("user", "B"), ("agent", "C")),
        (("agent", "A"), ("agent", "B")),
        (("user", "A"), ("user", ""), ("agent", ""), ("agent", "C"), ("agent", "D")),
        (("agent", ""),),
    ],
)
def test_the_rebuilt_loan_call_always_follows_a_user_turn(history: tuple[tuple[str, str], ...]):
    turns = tuple(Turn(role, text) for role, text in history)
    state = CallState(looked_up=DEFAULT_CUSTOMER.loan_id)
    payload = make_payload("m", build_messages(state, turns, {"role": "user", "content": "hi"}, []), TOOL_SPECS)
    check_gemini_payload(payload, [])
    words = [part["text"] for c in payload["contents"] for part in c["parts"] if "text" in part]
    assert [w for w in words if w != SILENCE] == [text for _, text in history if text] + ["hi"]


def test_signatures_do_not_push_out_old_turns():
    plain = {"role": "assistant", "content": "", "tool_calls": []}
    assert _size([plain | {"raw": ["x" * 9000]}]) == _size([plain])


# ---------- what comes back ----------


@pytest.mark.parametrize(
    ("body", "answer"),
    [
        (HELLO, Answer("Hello.")),
        (_body({"text": " Hel"}, {"text": "lo. "}), Answer("Hello.")),
        (_body({"text": "secret thought", "thought": True}, {"text": "Hello."}), Answer("Hello.")),
        (_body({"text": "Hello, I"}, finish="MAX_TOKENS"), Answer("Hello, I")),
        (_body({"text": "Hello."}, finish=None), Answer("Hello.")),
        (_body(), Answer("")),
        (b'{"candidates": [{"finishReason": "STOP"}]}', Answer("")),
        (
            _body({"functionCall": {"name": "end_call"}}),  # an empty object may be left out
            Answer("", (ToolRequest("end_call", {}),), raw=[{"functionCall": {"name": "end_call"}}]),
        ),
    ],
)
def test_usable_answers(body: bytes, answer: Answer):
    assert read_gemini_answer(200, body) == answer


BAD = [
    b"",
    b"[]",
    b"{}",
    b"not json",
    b"[" * 100_000,
    b'{"candidates": []}',
    b'{"candidates": null}',
    b'{"candidates": [null]}',
    b'{"candidates": [{"content": null}]}',
    b'{"candidates": [{"content": {"parts": {}}}]}',
    b'{"promptFeedback": {"blockReason": "SAFETY"}}',
    _body({"text": "Hello."}, promptFeedback={"blockReason": "OTHER"}),
    *(
        _body({"text": "Hello."}, finish=reason)
        for reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "MALFORMED_FUNCTION_CALL", "OTHER", "NEW_REASON")
    ),
    _body(finish="MAX_TOKENS"),
    _body({"text": " \n"}, finish="MAX_TOKENS"),
    _body({"text": "only thinking", "thought": True}, finish="MAX_TOKENS"),
    _body({"text": 5}),
    _body("Hello."),
    _body({"functionCall": None}),
    _body({"functionCall": {"args": {}}}),
    _body({"functionCall": {"name": " "}}),
]


@pytest.mark.parametrize("body", BAD, ids=lambda body: body[:60].decode())
def test_unusable_answers(body: bytes):
    with pytest.raises(ModelError) as caught:
        read_gemini_answer(200, body)
    assert (caught.value.status, caught.value.code) == (502, "model_bad_answer")


# ---------- errors and the key ----------

SECRET = b'{"error": {"message": "provider detail ' + KEY.encode() + b'"}}'
WRONG_KEY = b'{"error": {"code": 400, "details": [{"reason": "API_KEY_INVALID"}], "message": "' + KEY.encode() + b'"}}'


@pytest.mark.parametrize(
    ("status", "body", "expected", "code"),
    [
        (400, SECRET, 502, "model_bad_answer"),
        (400, WRONG_KEY, 503, "model_key_refused"),
        (401, SECRET, 503, "model_key_refused"),
        (403, SECRET, 503, "model_key_refused"),
        (404, SECRET, 503, "model_not_installed"),
        (429, SECRET, 503, "model_quota"),
        (500, SECRET, 502, "model_bad_answer"),
        (503, SECRET, 503, "model_unreachable"),
        (302, b"", 502, "model_bad_answer"),
        (200, SECRET, 502, "model_bad_answer"),
    ],
)
def test_errors_are_plain_are_not_retried_and_never_hold_the_key(
    status: int,
    body: bytes,
    expected: int,
    code: str,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
):
    monkeypatch.setenv("AGENT_LOG", "1")
    caplog.set_level(logging.DEBUG)
    with fake_ollama(lambda handler: send(handler, status, body, Location="/elsewhere")) as google:
        model = GeminiModel(NAME, KEY, google.url)
        with served(LLMAgent(model)) as port:
            got, _, raw = call(port, "POST", "/turn", turn_body("my-private-words"))
            others = [call(port, "GET", path)[2].decode() for path in ("/", "/healthz")]
        with pytest.raises(ModelError) as caught:
            model.chat([{"role": "user", "content": "hi"}], None, 20)
        assert len(google.requests) == 2  # one for each question: no retry, no redirect
    reply = json.loads(raw)
    assert (got, reply["error"], set(reply)) == (expected, code, {"error", "message"})
    if status == 429:
        assert reply["message"] == "The AI model's free limit is reached. Try again later."
    shown = [raw.decode(), *others, *capfd.readouterr(), caplog.text, repr(model), repr(caught.value)]
    shown += traceback.format_exception(caught.value)
    for text in shown:
        assert "hunter2" not in text and "provider detail" not in text
    assert "my-private-words" not in raw.decode() + caplog.text


def test_time_limit_unreachable_and_huge_answers(monkeypatch: pytest.MonkeyPatch):
    def silent(handler: BaseHTTPRequestHandler) -> None:
        handler.connection.settimeout(10)
        handler.connection.recv(1)

    question = ask("hi")
    with fake_ollama(silent) as google:
        agent = LLMAgent(GeminiModel(NAME, KEY, google.url), turn_timeout=0.3)
        assert play(agent, question) == {"status": 504, "error": "model_timeout"}
    with fake_ollama(lambda handler: send(handler, 200, _body({"text": "x" * 300_000}))) as google:
        agent = LLMAgent(GeminiModel(NAME, KEY, google.url))
        assert play(agent, question) == {"status": 502, "error": "model_bad_answer"}
    with fake_ollama(lambda handler: None) as google:  # hangs up
        with pytest.raises(ModelError) as caught:
            GeminiModel(NAME, KEY, google.url).chat([], None, 5)
        assert (caught.value.status, caught.value.code) == (503, "model_unreachable")
        assert caught.value.message == "Google's AI cannot be reached. Check the internet connection."


# ---------- while connecting ----------


class Network:
    """Real loopback sockets, but looking up the name or connecting takes `lookup` or `connect` seconds."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, lookup: float = 0, connect: float = 0, addresses: int = 1):
        self.started = threading.Event()
        self.over = threading.Event()  # ends every wait with an error
        look_up, connect_to = socket.getaddrinfo, socket.socket.connect

        def slow_lookup(*args: Any, **more: Any) -> Any:
            self.started.set()
            if self.over.wait(lookup):
                raise socket.gaierror
            return look_up(*args, **more) * addresses

        def slow_connect(sock: socket.socket, address: Any) -> None:
            limit = sock.gettimeout()
            if limit is not None and limit < connect:  # a firewall that drops packets
                self.over.wait(limit)
                raise TimeoutError
            self.over.wait(connect)
            connect_to(sock, address)

        monkeypatch.setattr(socket, "getaddrinfo", slow_lookup)
        monkeypatch.setattr(socket.socket, "connect", slow_connect)


@contextlib.contextmanager
def _silent_tls() -> Iterator[str]:
    """Takes connections and never says a word, so the TLS handshake hangs."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        yield f"https://127.0.0.1:{server.getsockname()[1]}"


SLOW = pytest.mark.parametrize("slow", ["dead addresses", "lookup", "tls"])


@contextlib.contextmanager
def _stuck(slow: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[LLMAgent, threading.Event]]:
    """A bot that never gets connected, and an event that says that it is trying."""
    with _silent_tls() as url:
        if slow == "lookup":
            network = Network(monkeypatch, lookup=3)
        elif slow == "tls":
            network = Network(monkeypatch)
        else:
            monkeypatch.setattr(llm, "CONNECT_TIMEOUT", 0.15)
            network = Network(monkeypatch, connect=60, addresses=8)
        yield LLMAgent(GeminiModel(NAME, KEY, url), turn_timeout=20), network.started
    network.over.set()
    for thread in threading.enumerate():
        if thread.name == "connect":  # none may live on into the next test
            thread.join(5)
            assert not thread.is_alive()


@SLOW
def test_the_time_limit_covers_connecting(slow: str, monkeypatch: pytest.MonkeyPatch):
    with _stuck(slow, monkeypatch) as (agent, _):
        agent.turn_timeout = 0.4
        start = time.monotonic()
        assert play(agent, ask("hi")) == {"status": 504, "error": "model_timeout"}
        assert 0.35 < time.monotonic() - start < 0.9


@SLOW
def test_a_reset_while_connecting_frees_the_turn_and_the_queue(slow: str, monkeypatch: pytest.MonkeyPatch):
    with _stuck(slow, monkeypatch) as (agent, trying):
        out: list[Any] = []
        turn = threading.Thread(target=lambda: out.append(play(agent, ask("hi"))), daemon=True)
        turn.start()
        assert trying.wait(10)
        time.sleep(0.05)
        start = time.monotonic()
        agent.reset("c1")
        other = LLMAgent(ScriptedModel(Answer("Hello.")))  # waits in the same queue
        assert play(other, ask("hi", conversation="c2"))["status"] == 200
        turn.join(5)
        assert time.monotonic() - start < 0.5
    assert out == [{"status": 409, "error": "call_reset"}]


def test_a_connection_that_comes_too_late_is_closed_unused(monkeypatch: pytest.MonkeyPatch):
    Network(monkeypatch, lookup=0.3)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(5)
        agent = LLMAgent(GeminiModel(NAME, KEY, f"http://127.0.0.1:{server.getsockname()[1]}"), turn_timeout=0.15)
        assert play(agent, ask("hi"))["status"] == 504
        late, _ = server.accept()
        with late:
            late.settimeout(5)
            assert late.recv(1) == b""  # no question, no key


def test_the_certificate_of_google_is_checked(monkeypatch: pytest.MonkeyPatch):
    seen = []

    def wrap(context: ssl.SSLContext, sock: socket.socket, **more: Any) -> Any:
        seen.append((context.verify_mode, context.check_hostname, more["server_hostname"]))
        raise ssl.SSLCertVerificationError("stop here")

    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap)
    with _silent_tls() as url:
        agent = LLMAgent(GeminiModel(NAME, KEY, url))
        assert play(agent, ask("hi")) == {"status": 503, "error": "model_unreachable"}
    assert seen == [(ssl.CERT_REQUIRED, True, "127.0.0.1")]  # and one try only


def test_a_failed_second_call_saves_nothing():
    answers = [(200, _body(LOOKUP)), (429, b"{}")]
    with fake_ollama(lambda handler: send(handler, *answers.pop(0))) as google:
        agent = LLMAgent(GeminiModel(NAME, KEY, google.url))
        assert play(agent, ask("I am Arjun")) == {"status": 503, "error": "model_quota"}
    assert saved_state(agent)["looked_up"] is None


# ---------- settings ----------


@pytest.mark.parametrize("key", ["", " ", "a b", "a\nX-Other: b", "ключ", "x" * 501])
def test_unusable_keys(key: str):
    with pytest.raises(ConfigError, match="GEMINI_API_KEY") as caught:
        GeminiModel(NAME, key)
    assert not key.strip() or key not in str(caught.value)


@pytest.mark.parametrize(
    "name",
    ["gemini:", "gemini:a/b", "gemini:../x", "gemini:a:b", "gemini:a?key=1", "gemini:a b", "gemini:a\n", "qwen3"],
)
def test_unusable_names(name: str):
    with pytest.raises(ConfigError, match="model name"):
        GeminiModel(name, KEY)


@pytest.mark.parametrize("url", ["https://evil.example", "http://evil.example", "http://127.0.0.1.evil.example", ""])
def test_the_key_goes_only_to_google(url: str):
    with pytest.raises(ConfigError):
        GeminiModel(NAME, KEY, url)


def test_the_address_is_fixed(monkeypatch: pytest.MonkeyPatch):
    asked = []

    def post(url: str, payload: Any, timeout: float, headers: dict[str, str]) -> tuple[int, bytes]:
        asked.append((url, headers))
        raise model_timeout()

    monkeypatch.setattr(gemini, "post_json", post)
    monkeypatch.setenv("AGENT_LLM_BASE_URL", "https://evil.example")
    monkeypatch.setenv("GEMINI_API_KEY", f" {KEY}\n")
    monkeypatch.delenv("AGENT_TURN_TIMEOUT", raising=False)
    agent = srv.agent_from_env(NAME)
    assert agent is not None and play(agent, ask("hi"))["status"] == 504
    host = "https://generativelanguage.googleapis.com"
    assert asked == [(f"{host}/v1beta/models/gemini-3.5-flash-lite:generateContent", {"x-goog-api-key": KEY})]


@pytest.mark.parametrize("typed", ["Gemini:gemini-3.5-flash-lite", "GEMINI:Gemini-3.5-Flash-Lite", NAME])
def test_capitals_do_not_matter(typed: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.delenv("AGENT_TURN_TIMEOUT", raising=False)
    agent = srv.agent_from_env(typed)
    assert agent is not None and isinstance(agent.model, GeminiModel) and agent.model.name == NAME


def test_the_prefix_picks_the_client(monkeypatch: pytest.MonkeyPatch):
    for name in ("AGENT_LLM_BASE_URL", "AGENT_TURN_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    google, local = srv.agent_from_env(NAME), srv.agent_from_env("gemini-like:1b")
    assert google is not None and isinstance(google.model, GeminiModel) and google.model.name == NAME
    assert local is not None and isinstance(local.model, OllamaModel)


@pytest.mark.parametrize("key", [None, "", "bad hunter2"])
def test_start_without_a_usable_key(
    key: str | None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AGENT_MODEL", NAME)
    if key is not None:
        monkeypatch.setenv("GEMINI_API_KEY", key)
    with pytest.raises(SystemExit) as caught:
        srv.main([])
    assert caught.value.code == 2
    err = capsys.readouterr().err
    assert "GEMINI_API_KEY is missing" in err and "hunter2" not in err and "Traceback" not in err


# ---------- the page ----------


def test_page_and_health_say_it_is_google():
    with served(LLMAgent(GeminiModel(NAME, KEY), check_first=False)) as port:
        _, headers, raw = call(port, "GET", "/")
        assert json.loads(call(port, "GET", "/healthz")[2]) == {"status": "ok", "agent": "llm", "model": NAME}
    html = raw.decode()
    assert (
        "Real AI from Google: gemini-3.5-flash-lite. Fictional customer and loan. What you type is sent to Google."
    ) in html
    for local in ("laptop", "Ollama", "ollama", "WAIT_NOTE", "ON_503"):
        assert local not in html
    assert "'Writing a reply... ' + seconds + ' s.'" in html and "text.textContent = message ||" in html
    script = html.split("<script>")[1].split("</script>")[0]
    assert page._hash(script) in headers["content-security-policy"]


def test_local_page_does_not_mention_google():
    with served(LLMAgent(OllamaModel("m"))) as port:
        html = call(port, "GET", "/")[2].decode()
    assert "Google" not in html and "WAIT_NOTE" not in html and "ON_503" not in html
    assert "Slow is normal on a laptop." in html and "ollama pull" in html
