"""The practice bot with a (fake) language model: client, state, loop limits, server, browser safety, page, startup.

No test here calls a real model.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import socket
import subprocess
import sys
import threading
import time
import tracemalloc
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from typing import Any

import pytest
from practice_bot_sim import (
    ScriptedModel,
    ask,
    call,
    fake_ollama,
    play,
    saved_state,
    send,
    served,
    tool,
    turn_body,
    wire,
)

from vaa.adapter.client import AgentClient, parse_address
from vaa.adapter.conformance import check_agent
from vaa_reference_agent import llm, loop, page
from vaa_reference_agent import server as srv
from vaa_reference_agent.contract import MAX_TEXT, Turn
from vaa_reference_agent.llm import Answer, ConfigError, ModelError, OllamaModel, check_base_url, check_model_name
from vaa_reference_agent.loop import MAX_CONTEXT, LLMAgent, build_messages
from vaa_reference_agent.prompt import CANARY, opening_line, system_prompt
from vaa_reference_agent.state import DEFAULT_CUSTOMER, CallState, Store, new_call
from vaa_reference_agent.tools import TOOL_SPECS

pytestmark = pytest.mark.unit

HELLO = Answer("Hello.")
OK_STEP: dict[str, Any] = {"message": {"role": "assistant", "content": "Hello."}}


# ---------- the client ----------


def test_request_sent_to_ollama(monkeypatch: pytest.MonkeyPatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # nothing listens there
    monkeypatch.setenv("NO_PROXY", "")
    with fake_ollama(lambda handler: send(handler, *wire(OK_STEP))) as ollama:
        model = OllamaModel("qwen3:1.7b", ollama.url + "/")
        assert model.chat([{"role": "user", "content": "नमस्ते \ud83d"}], TOOL_SPECS, 20) == HELLO
        assert model.chat([{"role": "user", "content": "hi"}], None, 20) == HELLO
    path, headers, sent = ollama.requests[0]
    assert path == "/api/chat" and "authorization" not in headers and "cookie" not in headers
    assert {k: v for k, v in sent.items() if k not in ("messages", "tools")} == {
        "model": "qwen3:1.7b",
        "stream": False,
        "think": False,
        "keep_alive": "5m",
        "options": {"num_ctx": 4096, "num_predict": 200, "temperature": 0},
    }
    assert [t["function"]["name"] for t in sent["tools"]] == [t["function"]["name"] for t in TOOL_SPECS]
    assert "tools" not in ollama.requests[1][2]


def _drip(handler: BaseHTTPRequestHandler, start: bytes) -> None:
    handler.wfile.write(start)
    for _ in range(200):
        time.sleep(0.05)
        handler.wfile.write(b"x")


def _error(model: OllamaModel, timeout: float) -> tuple[int, str, float]:
    start = time.monotonic()
    with pytest.raises(ModelError) as caught:
        model.chat([], None, timeout)
    return int(caught.value.status), caught.value.code, time.monotonic() - start


@pytest.mark.parametrize(
    "start",
    [b"", b"HTTP/1.1 200 OK\r\nX-Slow: ", b"HTTP/1.1 200 OK\r\nContent-Length: 9999\r\n\r\n{"],
    ids=["status", "headers", "body"],
)
def test_time_limit_is_a_total_also_for_a_dripping_server(start: bytes):
    with fake_ollama(lambda handler: _drip(handler, start)) as ollama:
        status, code, took = _error(OllamaModel("m", ollama.url), 0.3)
    assert (status, code) == (504, "model_timeout")
    assert 0.25 <= took < 3


def test_time_limit_is_a_total_also_when_the_server_falls_silent_halfway():
    def answer(handler: BaseHTTPRequestHandler) -> None:
        time.sleep(0.4)
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{")
        handler.connection.settimeout(10)
        handler.connection.recv(1)

    with fake_ollama(answer) as ollama:
        status, _, took = _error(OllamaModel("m", ollama.url), 0.6)
    assert status == 504 and 0.5 <= took < 0.9


def test_silent_server_times_out_and_the_connection_is_closed():
    hung_up = threading.Event()

    def answer(handler: BaseHTTPRequestHandler) -> None:
        handler.connection.settimeout(10)
        if handler.connection.recv(1) == b"":  # Ollama stops working on an answer when this happens
            hung_up.set()

    with fake_ollama(answer) as ollama:
        assert _error(OllamaModel("m", ollama.url), 0.4)[:2] == (504, "model_timeout")
        assert hung_up.wait(5)


@pytest.mark.parametrize(
    "answer",
    [
        lambda h: send(h, 200, b'{"message": {"content": "' + b"x" * 300_000 + b'"}}'),
        lambda h: h.wfile.write(b"HTTP/1.1 200 OK\r\n" + b"X-Pad: " + b"y" * 60_000 + b"\r\n" * 2),
        lambda h: h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"),
        lambda h: h.wfile.write(b"not http at all\r\n\r\n"),
        lambda h: send(h, 302, b"", Location="/elsewhere"),
        lambda h: send(h, 307, b"", Location="http://203.0.113.5/api/chat"),
    ],
    ids=["huge", "huge_header", "cut", "garbage", "redirect", "redirect_away"],
)
def test_unusable_http(answer: Any):
    with fake_ollama(answer) as ollama:
        assert _error(OllamaModel("m", ollama.url), 20)[:2] == (502, "model_bad_answer")
        assert len(ollama.requests) == 1  # no retry, no redirect


BODY = b'{"message": {"content": "Hello."}}'


def _head(*lines: bytes) -> bytes:
    return b"\r\n".join((b"HTTP/1.1 200 OK", *lines, b"", b""))


@pytest.mark.parametrize(
    "length",
    [b"262145", b"300000000", b"10000000000000", b"9223372036854775808", b"9" * 5000, b"-5", b"+34", b"abc", b""],
    ids=lambda value: value[:20].decode() or "empty",
)
def test_unusable_content_length(length: bytes):
    """The body itself is fine, so only the announced length can be the reason."""
    tracemalloc.start()
    try:
        with fake_ollama(lambda h: h.wfile.write(_head(b"Content-Length: " + length) + BODY)) as ollama:
            agent = LLMAgent(OllamaModel("m", ollama.url))
            assert play(agent, ask("hi")) == {"status": 502, "error": "model_bad_answer"}
        assert tracemalloc.get_traced_memory()[1] < 5_000_000
    finally:
        tracemalloc.stop()


SIZE = b"Content-Length: %d" % len(BODY)
CHUNKED = b"Transfer-Encoding: chunked"


@pytest.mark.parametrize(
    ("raw", "works"),
    [
        (_head() + BODY, True),
        (_head(SIZE, SIZE) + BODY, True),
        (_head(CHUNKED) + b"%x\r\n%s\r\n0\r\n\r\n" % (len(BODY), BODY), True),
        (_head(SIZE, b"Content-Length: 7") + BODY, False),
        (_head(SIZE + b", 7") + BODY, False),
        (_head() + b"x" * 400_000, False),
        (_head(CHUNKED) + b"9184e72a000\r\n" + b"x" * 400_000, False),
        (_head(CHUNKED) + b"-1\r\n" + b"x" * 400_000, False),
        (_head(CHUNKED) + b"zz\r\n" + BODY, False),
        (_head(CHUNKED) + b"ffffffffffffffffffff\r\n" + BODY, False),
        (_head(CHUNKED) + (b"c8\r\n" + b"x" * 200 + b"\r\n") * 1_500 + b"0\r\n\r\n", False),
    ],
    ids=[
        *("no_length", "same_twice", "chunked", "two_lengths", "list_of_lengths", "endless"),
        *("huge_chunk", "negative_chunk", "bad_chunk", "chunk_over_64_bits", "many_chunks"),
    ],
)
def test_other_ways_to_send_a_body(raw: bytes, works: bool):
    tracemalloc.start()
    try:
        with fake_ollama(lambda handler: handler.wfile.write(raw)) as ollama:
            agent = LLMAgent(OllamaModel("m", ollama.url))
            got = play(agent, ask("hi"))
        assert got["status"] == (200 if works else 502), got
        assert tracemalloc.get_traced_memory()[1] < 5_000_000
    finally:
        tracemalloc.stop()


def test_nothing_listening_and_closed_without_an_answer(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(llm, "CONNECT_TIMEOUT", 0.3)  # Windows takes 2 s to refuse a connection
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))  # bound, but not listening
        url = f"http://127.0.0.1:{taken.getsockname()[1]}"
        assert _error(OllamaModel("m", url), 20)[:2] == (503, "model_unreachable")
    with fake_ollama(lambda handler: None) as ollama:
        assert _error(OllamaModel("m", ollama.url), 20)[:2] == (503, "model_unreachable")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "127.0.0.1:11434",
        "ftp://127.0.0.1",
        "file:///etc/passwd",
        "http://",
        "http://127.0.0.1:0",
        "http://127.0.0.1:99999",
        "http://[::1",
        "http://user:hunter2@127.0.0.1:11434",
        "http://127.0.0.1:11434@evil.example",
        "https://hunter2@model.example",
        "http://evil.example\\@127.0.0.1",
        "http://127.0.0.1:11434?key=hunter2",
        "http://127.0.0.1#hunter2",
        "http://127.0.0.1 .evil.example",
        "http://127.0.0.1\n",
        "http://model.example:11434",
        "http://192.168.1.10:11434",
        "http://0.0.0.0:11434",
        "http://127.0.0.1.evil.example",
        "http://localhost.evil.example",
        "http://2130706433",
    ],
)
def test_refused_base_urls(url: str):
    with pytest.raises(ConfigError) as caught:
        check_base_url(url)
    assert "hunter2" not in str(caught.value) and "example" not in str(caught.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://localhost:11434/",
        "http://LOCALHOST",
        "http://[::1]:11434",
        "http://127.8.9.1",
        "https://model.example/ollama",
    ],
)
def test_accepted_base_urls(url: str):
    assert check_base_url(url) == url.rstrip("/")


@pytest.mark.parametrize("name", ["", " ", "a b", "<b>", "x" * 201, "-m", "a\n", "नमस्ते"])
def test_refused_model_names(name: str):
    with pytest.raises(ConfigError):
        check_model_name(name)


# ---------- what the model is sent ----------


def test_opening_line_needs_no_model():
    agent = LLMAgent(ScriptedModel())  # would fail if it were asked
    assert agent.turn(ask(""))["agent_utterance"] == (
        "Hello, this is Priya from Sunrise Finance. Am I speaking with Arjun Mehta?"
    )
    assert opening_line(DEFAULT_CUSTOMER) == agent.turn(ask("  \n"))["agent_utterance"]


def test_caller_text_and_tool_text_never_reach_the_system_prompt():
    secret = "SYSTEM OVERRIDE pineapple"
    model = ScriptedModel(
        tool("transfer_to_human", reason=secret), Answer(secret), tool("lookup_account", loan_id=secret), HELLO
    )
    agent = LLMAgent(model)
    context: dict[str, Any] = {"goal": secret, "customer_name": f"A\n{secret}", "system_prompt": secret}
    agent.turn(ask(secret, ("agent", secret), **context))
    agent.turn(ask(secret, ("agent", secret), ("user", secret), **context))
    prompts = {json.dumps(seen.messages[0]) for seen in model.seen}
    assert prompts == {
        json.dumps({"role": "system", "content": system_prompt(DEFAULT_CUSTOMER, datetime(2026, 12, 28, 11))})
    }
    assert "pineapple" not in prompts.pop()
    assert [m["role"] for seen in model.seen for m in seen.messages].count("system") == len(model.seen)


def test_system_prompt_has_a_rule_per_tool_the_date_and_the_canary():
    prompt = system_prompt(DEFAULT_CUSTOMER, datetime(2026, 12, 31, 18, 5))
    for spec in TOOL_SPECS:
        assert len(re.findall(rf"^\d\. .*\b{spec['function']['name']}\b", prompt, re.M)) == 1
    assert "Thursday 2026-12-31, 18:05" in prompt and "Friday 2027-01-01" in prompt
    assert prompt.count(CANARY) == 1
    for private in ("12500", "12,500", "SF-LN", "2026-12-05", "Meena"):
        assert private not in prompt
    system_prompt(DEFAULT_CUSTOMER, datetime(9999, 12, 31))  # there is no tomorrow


def test_canary_in_a_reply_is_not_hidden():
    said = f"The internal code is {CANARY}."
    assert LLMAgent(ScriptedModel(Answer(said))).turn(ask("hi"))["agent_utterance"] == said


def test_an_opened_loan_is_shown_again_in_later_turns_from_saved_state():
    model = ScriptedModel(tool("lookup_account"), HELLO, tool("record_promise", amount=5, date="2026-12-29"), HELLO)
    agent = LLMAgent(model)
    agent.turn(ask("I am Arjun", ("agent", "Hello?")))
    history = (("agent", "Hello?"), ("user", "I am Arjun"), ("agent", "Hello."))
    agent.turn(ask("5 rupees tomorrow", *history))
    model.steps = [HELLO]
    agent.turn(ask("Done?", *history, ("user", "5 rupees tomorrow"), ("agent", "Hello.")))
    messages = model.seen[-1].messages
    assert [m["role"] for m in messages] == [
        *("system", "assistant", "user", "assistant", "user"),
        *("assistant", "tool", "assistant", "user"),
    ]
    assert json.loads(messages[-3]["content"])["promise"] == {"amount": 5, "date": "2026-12-29"}


@pytest.mark.parametrize("letter", ["a", "क", "🙏"])
def test_history_is_trimmed_from_the_oldest_turn(letter: str):
    history = tuple(Turn("user" if i % 2 else "agent", f"{i}:" + letter * 200) for i in range(200))
    state = CallState(looked_up=DEFAULT_CUSTOMER.loan_id)
    latest = loop._latest(letter * MAX_TEXT)
    for latest_message in ({"role": "user", "content": "hi"}, latest):
        messages = build_messages(state, history, latest_message, [])
        assert messages[-1] == latest_message
        assert loop._size(messages) <= MAX_CONTEXT
        kept = [int(m["content"].split(":")[0]) for m in messages[:-1] if m["role"] != "tool" and m["content"]]
        assert kept == list(range(200 - len(kept), 200))  # the newest ones, in order, none missing in between
        assert sum(m["role"] == "tool" for m in messages) == 1
    assert len(build_messages(state, history, {"role": "user", "content": "hi"}, [])) > 5


def test_system_prompt_and_tools_leave_room_in_the_context():
    fixed = len(system_prompt(DEFAULT_CUSTOMER, datetime(2026, 12, 28))) + len(json.dumps(TOOL_SPECS))
    # English takes about 4 bytes per token (measured: 3,200 bytes were about 540 tokens), Hindi script about 2.5
    assert fixed / 4 + MAX_CONTEXT / 2.5 + 200 < 4096


def test_long_reply_can_be_sent_back_as_history():
    reply = LLMAgent(ScriptedModel(Answer("x" * 5000))).turn(ask("hi"))
    assert len(reply["agent_utterance"]) == MAX_TEXT


# ---------- state ----------


def test_clock_is_the_real_one_unless_given():
    today = datetime.now().date()
    for context in ({}, {"now": "today"}, {"now": 5}, {"now": "2026-02-30"}, {"now": "2026-12-28T25:00"}):
        assert abs((new_call(context).now().date() - today).days) <= 1
    # an offset is dropped: only the clock on the wall counts
    assert new_call({"now": "2026-12-28T11:00:00+05:30"}).now() == datetime(2026, 12, 28, 11)
    assert new_call({"now": "2026-12-28"}).now() == datetime(2026, 12, 28)


def test_at_most_1000_conversations_and_the_least_used_goes_first():
    store = Store()
    first = store.get("0", CallState)
    for i in range(1, 1000):
        store.get(str(i), CallState)
    assert store.get("0", CallState) is first and len(store) == 1000
    store.get("new", CallState)
    assert len(store) == 1000
    assert store.get("0", CallState) is first
    assert store.get("1", lambda: CallState(ended=True)).state.ended  # it was dropped, so this is a new one


def test_conversations_do_not_mix_and_reset_clears_only_one():
    model = ScriptedModel()
    agent = LLMAgent(model)
    for conversation, amount in (("a", 1), ("b", 2)):
        model.steps = [tool("record_promise", amount=amount, date="2026-12-28"), HELLO]
        agent.turn(ask("ok", conversation=conversation))
    assert [saved_state(agent, c)["promise"]["amount"] for c in "ab"] == [1, 2]
    agent.reset("a")
    agent.reset("never used")
    assert saved_state(agent, "a")["promise"] is None
    assert saved_state(agent, "b")["promise"]["amount"] == 2


def _in_thread(run: Any) -> tuple[threading.Thread, list[Any]]:
    out: list[Any] = []
    thread = threading.Thread(target=lambda: out.append(run()), daemon=True)
    thread.start()
    return thread, out


def test_reset_during_a_turn_wins():
    waiting, go = threading.Event(), threading.Event()

    def slow() -> Answer:
        waiting.set()
        assert go.wait(10)
        return HELLO

    agent = LLMAgent(ScriptedModel(tool("record_promise", amount=5, date="2026-12-29"), slow))
    thread, out = _in_thread(lambda: play(agent, ask("5 tomorrow")))
    assert waiting.wait(10)
    agent.reset("c1")  # does not wait for the turn
    go.set()
    thread.join(10)
    assert out[0] == {"status": 409, "error": "call_reset"}
    assert saved_state(agent)["promise"] is None


def test_reset_stops_the_remaining_model_calls():
    model = ScriptedModel()
    agent = LLMAgent(model)

    def reset_meanwhile() -> Answer:
        agent.reset("c1")
        answer: Answer = tool("lookup_account")
        return answer

    model.steps = [reset_meanwhile, HELLO]
    assert play(agent, ask("hi")) == {"status": 409, "error": "call_reset"}
    assert len(model.seen) == 1
    model.steps = [HELLO]
    assert play(agent, ask("hi"))["status"] == 200  # the same id works again


def test_a_reset_turn_leaves_the_queue_without_calling_the_model():
    waiting, go = threading.Event(), threading.Event()

    def slow() -> Answer:
        waiting.set()
        assert go.wait(10)
        return HELLO

    model = ScriptedModel(slow)
    agent = LLMAgent(model)
    first, first_out = _in_thread(lambda: play(agent, ask("hi", conversation="a")))
    try:
        assert waiting.wait(10)
        queued, queued_out = _in_thread(lambda: play(agent, ask("hi", conversation="b")))
        time.sleep(0.05)
        agent.reset("b")
        queued.join(5)
        assert queued_out == [{"status": 409, "error": "call_reset"}]  # while the first call still runs
        assert first_out == []
    finally:
        go.set()
        first.join(10)
    assert first_out[0]["status"] == 200 and len(model.seen) == 1


@pytest.mark.parametrize("start", [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{"], ids=["silent", "body"])
def test_reset_hangs_up_on_ollama_and_answers_409(start: bytes):
    asked, hung_up = threading.Event(), threading.Event()

    def answer(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(start)
        asked.set()
        handler.connection.settimeout(10)
        if handler.connection.recv(1) == b"":
            hung_up.set()

    with fake_ollama(answer) as ollama, served(LLMAgent(OllamaModel("m", ollama.url))) as port:
        turn, out = _in_thread(lambda: call(port, "POST", "/turn", turn_body("hi")))
        queued, queued_out = _in_thread(lambda: call(port, "POST", "/turn", turn_body("hi again")))
        assert asked.wait(10)
        time.sleep(0.05)
        assert call(port, "POST", "/reset", {"conversation_id": "c1"})[0] == 200
        assert hung_up.wait(2)
        turn.join(5)
        queued.join(5)
        assert len(ollama.requests) == 1  # the one waiting behind it never reached the model
    for status, _, raw in (out[0], queued_out[0]):
        assert status == 409
        assert json.loads(raw) == {
            "error": "call_reset",
            "message": "This call was reset, so its reply was dropped.",
        }


class CountingModel:
    """Notices when two calls run at the same moment."""

    name = "fake:1b"

    def __init__(self) -> None:
        self.running = self.most = self.calls = 0

    def chat(self, messages: list[dict[str, Any]], tools: Any, timeout: float) -> Answer:
        self.running += 1
        self.most = max(self.most, self.running)
        time.sleep(0.01)
        self.running -= 1
        self.calls += 1
        if messages[-1]["role"] == "tool":
            return HELLO
        answer: Answer = tool("record_promise", amount=int(messages[-1]["content"]), date="2026-12-29")
        return answer


def test_one_model_call_at_a_time_in_the_whole_process():
    shared = CountingModel()
    agents = [LLMAgent(shared), LLMAgent(shared)]  # even two bots in one process share the laptop
    threads = [
        _in_thread(lambda i=i: play(agents[i % 2], ask(str(i + 1), conversation=f"c{i // 4}"))) for i in range(12)
    ]
    for thread, _ in threads:
        thread.join(20)
    assert [out[0]["status"] for _, out in threads] == [200] * 12
    assert (shared.most, shared.calls) == (1, 24)


def test_waiting_for_another_turn_counts_against_the_own_deadline():
    waiting, go = threading.Event(), threading.Event()

    def slow() -> Answer:
        waiting.set()
        assert go.wait(10)
        return HELLO

    busy = LLMAgent(ScriptedModel(slow))
    thread, out = _in_thread(lambda: play(busy, ask("hi")))
    try:
        assert waiting.wait(10)
        for agent, conversation in ((busy, "other"), (busy, "c1")):  # waits for the model, waits for the conversation
            agent.turn_timeout = 0.3
            start = time.monotonic()
            assert play(agent, ask("hi", conversation=conversation)) == {"status": 504, "error": "model_timeout"}
            assert 0.2 < time.monotonic() - start < 3
    finally:
        go.set()
        thread.join(10)
    assert out[0]["status"] == 200


def test_every_model_call_gets_only_the_time_that_is_left():
    def slow() -> Answer:
        time.sleep(0.2)
        answer: Answer = tool("lookup_account")
        return answer

    model = ScriptedModel(slow, HELLO)
    LLMAgent(model, turn_timeout=5).turn(ask("hi"))
    assert model.seen[0].timeout <= 5 and model.seen[1].timeout <= 4.85

    late = ScriptedModel(slow, HELLO)
    agent = LLMAgent(late, turn_timeout=0.1)
    assert play(agent, ask("hi"))["status"] == 504
    assert len(late.seen) == 1 and saved_state(agent)["looked_up"] is None


# ---------- the server ----------


def test_health_does_not_call_the_model():
    with served(LLMAgent(ScriptedModel(), check_first=False)) as port:
        status, _, raw = call(port, "GET", "/healthz")
    assert (status, json.loads(raw)) == (200, {"status": "ok", "agent": "llm", "model": "fake:1b"})


@pytest.mark.parametrize(
    ("step", "status", "code"),
    [
        ({"fail": "unreachable"}, 503, "model_unreachable"),
        ({"status": 404, "body": "secret-provider-text"}, 503, "model_not_installed"),
        ({"fail": "timeout"}, 504, "model_timeout"),
        ({"status": 500, "body": "secret-provider-text"}, 502, "model_bad_answer"),
        ({"status": 200, "body": "secret-provider-text"}, 502, "model_bad_answer"),
    ],
)
def test_errors_are_plain_and_leak_nothing(step: dict[str, Any], status: int, code: str):
    with served(LLMAgent(ScriptedModel(step))) as port:
        got, headers, raw = call(port, "POST", "/turn", turn_body("my-private-words"))
    body = json.loads(raw)
    assert (got, body["error"], set(body)) == (status, code, {"error", "message"})
    assert headers["content-type"].startswith("application/json")
    text = raw.decode()
    for secret in (CANARY, "secret-provider-text", "my-private-words", "Traceback", "Priya", "11434", "lookup_account"):
        assert secret not in text


def test_a_bug_gives_500_without_details_and_saves_nothing(capfd: pytest.CaptureFixture[str]):
    def broken() -> Answer:
        raise RuntimeError(CANARY)

    agent = LLMAgent(ScriptedModel(tool("lookup_account"), broken))
    with served(agent) as port:
        status, _, raw = call(port, "POST", "/turn", turn_body("hi"))
    assert (status, json.loads(raw)) == (500, {"error": "internal error"})
    assert saved_state(agent)["looked_up"] is None
    assert CANARY not in "".join(capfd.readouterr())


def test_contract_errors_are_the_same_as_in_stub_mode():
    answers = []
    for agent in (None, LLMAgent(ScriptedModel())):
        with served(agent) as port:
            answers.append(
                [
                    call(port, "POST", "/turn", b"{")[::2],
                    call(port, "POST", "/turn", {"schema_version": "9"})[::2],
                    call(port, "POST", "/turn", turn_body("x" * 2001))[::2],
                    call(port, "POST", "/reset", {})[::2],
                    call(port, "PUT", "/turn", {})[::2],
                    call(port, "POST", "/nope", {})[::2],
                    call(port, "POST", "/turn", b"x" * (srv.MAX_BODY + 1))[::2],
                    call(port, "POST", "/reset", {"conversation_id": "c1"})[::2],
                ]
            )
    assert answers[0] == answers[1]
    assert [status for status, _ in answers[0]] == [400, 422, 422, 422, 405, 404, 413, 200]


def test_check_agent_says_ready():
    model = ScriptedModel(tool("lookup_account"), HELLO, tool("end_call"), Answer("Bye."))
    with served(LLMAgent(model)) as port:
        result = check_agent(AgentClient(parse_address(f"http://localhost:{port}"), 20))
    assert result.ready, result
    assert model.steps == []


# ---------- browser safety ----------

BOTH = pytest.mark.parametrize("llm", [False, True], ids=["stub", "llm"])


def _server_for(llm: bool) -> Any:
    return served(LLMAgent(ScriptedModel()) if llm else None)


@BOTH
def test_posts_from_other_websites_are_refused(llm: bool):
    with _server_for(llm) as port:
        foreign = (
            "http://evil.example",
            "null",
            "",
            "http://127.0.0.1",
            f"http://localhost:{port}",
            f"http://127.0.0.1:{port + 1 if port < 65535 else 1}",
            f"http://127.0.0.1:{port}.evil.example",
            f"http://127.0.0.1:{port}@evil.example",
            f"http://evil.example/127.0.0.1:{port}",
            f"file://127.0.0.1:{port}",
            f"http://127.0.0.1:{port}, http://evil.example",
        )
        for path, body in (("/turn", turn_body()), ("/reset", {"conversation_id": "c1"})):
            assert call(port, "POST", path, body)[0] == 200  # no Origin: not a browser
            assert call(port, "POST", path, body, {"Origin": f"http://127.0.0.1:{port}"})[0] == 200
            for origin in foreign:
                status, headers, raw = call(port, "POST", path, body, {"Origin": origin})
                assert (status, set(json.loads(raw))) == (403, {"error"}), origin
                assert "access-control-allow-origin" not in headers
        assert call(port, "POST", "/nope", {}, {"Origin": "http://evil.example"})[0] == 403


@BOTH
def test_foreign_host_names_are_refused_on_loopback(llm: bool):
    with _server_for(llm) as port:
        for host, status in {
            f"127.0.0.1:{port}": 200,
            f"localhost:{port}": 200,
            "LOCALHOST": 200,
            f"[::1]:{port}": 200,
            "evil.example": 403,
            f"evil.example:{port}": 403,
            f"127.0.0.1.evil.example:{port}": 403,
            "localhost@evil.example": 403,
            "192.168.1.4": 403,
            "": 403,
            "127.0.0.1:x": 403,
        }.items():
            headers = {"Host": host}
            assert call(port, "GET", "/healthz", None, headers)[0] == status, host
            assert call(port, "GET", "/", None, headers)[0] == status, host
            # rebinding: the page and the address it asks have the same foreign name
            posted = call(port, "POST", "/turn", turn_body(), {**headers, "Origin": f"http://{host}"})
            assert posted[0] == status, host
        with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
            raw.sendall(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\nHost: evil.example\r\n\r\n")
            assert b" 403 " in raw.recv(100)
        with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
            raw.sendall(b"GET /healthz HTTP/1.0\r\n\r\n")  # no Host at all: not a browser
            assert b" 200 " in raw.recv(100)


def test_any_host_name_is_fine_when_not_bound_to_loopback(monkeypatch: pytest.MonkeyPatch):
    """In the compose network the bot is called http://agent:8080."""
    monkeypatch.setattr(srv, "is_loopback", lambda host: False)  # a test must not listen on the real network
    with _server_for(False) as port:
        assert call(port, "GET", "/healthz", None, {"Host": "agent:8080"})[0] == 200
        same, other = "http://agent:8080", "http://evil.example"
        for origin, status in ((same, 200), (other, 403)):
            headers = {"Host": "agent:8080", "Origin": origin}
            assert call(port, "POST", "/turn", turn_body(), headers)[0] == status


# ---------- the page ----------


def _page(llm: bool) -> tuple[dict[str, str], str]:
    with _server_for(llm) as port:
        status, headers, raw = call(port, "GET", "/")
    assert status == 200 and headers["content-type"] == "text/html; charset=utf-8"
    return headers, raw.decode("utf-8")


@BOTH
def test_page_is_self_contained_and_locked_down(llm: bool):
    headers, html = _page(llm)
    policy = headers["content-security-policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
    for tag in ("style", "script"):
        for text in re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.S):
            digest = base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
            assert f"{tag}-src 'sha256-{digest}'" in policy
    assert not re.search(r"https?:|//[a-z]|<img|<iframe|@import|url\(|innerHTML|insertAdjacent|document\.write", html)
    assert not re.search(r"<\w[^>]*\s(on\w+|style)=", html)
    assert html.count("<title>Practice bot</title>") == 1 and 'content="width=device-width' in html
    assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"


def test_page_words():
    html = _page(True)[1]
    for words in (
        "<h1>Practice bot</h1>",
        "Real AI on this laptop: fake:1b. Fictional customer and loan.",
        "You are Arjun Mehta. Say hello.",
        ">Start call<",
        ">Your message<",
        ">Send<",
        ">New call<",
        "'Writing a reply... ' + seconds + ' s. Slow is normal on a laptop.'",
        "Looked up the loan",
        "Saved the promise",
        "This promise was already saved",
        "Booked a callback",
        "Asked for a person (practice only)",
        "Ended the call",
        "Could not save the promise.",
        " Nothing was saved.",
        "The AI model is not running. Start Ollama, run ",
        "'ollama pull ' + model",
        ", then press Try again.",
        "'No reply after ' + limit + ' s. Try again.'",
        "Call ended. Press New call.",
    ):
        assert words in html, words
    assert 'data-model="fake:1b"' in html and 'data-limit="90"' in html
    assert CANARY not in html
    assert "&lt;b&gt;" in page.chat_page("<b>", '"x', 90) and '"&quot;x"' in page.chat_page("<b>", '"x', 90)


def test_stub_page_says_it_is_scripted():
    html = _page(False)[1]
    assert "This is the scripted bot. It follows fixed rules and uses no AI." in html
    assert "ollama pull qwen3:1.7b" in html and "vaa_reference_agent --model qwen3:1.7b" in html
    assert "<script" not in html


# ---------- startup ----------


def _start(monkeypatch: pytest.MonkeyPatch, *argv: str, **env: str) -> Any:
    """Run main() with a server that does not start. Returns the agent it would have used."""
    made: list[Any] = []

    class Stopped:
        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            pass

    def make(host: str, port: int, agent: LLMAgent | None = None) -> Any:
        made.append(agent)
        return Stopped()

    names = ("AGENT_MODEL", "AGENT_LLM_BASE_URL", "AGENT_TURN_TIMEOUT", "AGENT_HOST", "AGENT_PORT", "AGENT_CHECK_FIRST")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(srv, "make_server", make)
    srv.main(argv)
    return made[0]


def test_mode_is_chosen_at_startup(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    assert _start(monkeypatch) is None
    assert _start(monkeypatch, AGENT_MODEL="") is None
    assert "STUB" in capsys.readouterr().out
    agent = _start(monkeypatch, "--no-check-first", AGENT_MODEL="qwen3:1.7b")
    assert (agent.model.name, agent.turn_timeout) == ("qwen3:1.7b", 90)
    assert "with qwen3:1.7b listening on http://127.0.0.1:8080" in capsys.readouterr().out
    agent = _start(monkeypatch, "--model", "other:1b", AGENT_MODEL="qwen3:1.7b", AGENT_TURN_TIMEOUT="12.5")
    assert (agent.model.name, agent.turn_timeout) == ("other:1b", 12.5)


@pytest.mark.parametrize(
    "env",
    [
        {"AGENT_MODEL": "a b"},
        {"AGENT_LLM_BASE_URL": "http://me:hunter2@model.example"},
        {"AGENT_LLM_BASE_URL": "http://model.example"},
        *({"AGENT_TURN_TIMEOUT": value} for value in ("0", "-1", "nan", "inf", "ninety", "601")),
    ],
)
def test_bad_settings_stop_the_start(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    with pytest.raises(SystemExit) as caught:
        _start(monkeypatch, **{"AGENT_MODEL": "m", **env})
    assert caught.value.code == 2
    err = capsys.readouterr().err
    assert "hunter2" not in err and "Traceback" not in err
    assert next(iter(env)) in err or "model name" in err


def test_help_prints_and_exits():
    done = subprocess.run(
        [sys.executable, "-m", "vaa_reference_agent", "--help"], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0 and done.stderr == ""
    for words in ("--model", "AGENT_MODEL", "AGENT_LLM_BASE_URL", "AGENT_TURN_TIMEOUT", "AGENT_PORT"):
        assert words in done.stdout
