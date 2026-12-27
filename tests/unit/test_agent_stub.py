"""Reference agent STUB: adapter contract v1 validation, deterministic replies, and the stdlib HTTP server."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest

from vaa_reference_agent import RequestError, make_server, parse_turn_request, reply
from vaa_reference_agent.server import MAX_BODY
from vaa_reference_agent.stub import parse_reset_request

pytestmark = pytest.mark.unit

CTX = {"loan_id": "SF-1001", "amount_due": 12500, "lender": "Sunrise Finance"}


def _req(
    utterance: str, history: list[dict[str, str]] | None = None, ctx: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "conversation_id": "c1",
        "history": history or [],
        "user_utterance": utterance,
        "scenario_context": CTX if ctx is None else ctx,
    }


# ---- validation ----


def test_parse_valid_request():
    r = parse_turn_request(_req("hello", [{"role": "agent", "text": "hi"}]))
    assert r.conversation_id == "c1"
    assert r.history[0].role == "agent"
    assert r.scenario_context["amount_due"] == 12500


@pytest.mark.parametrize(
    "body",
    [
        [],
        "x",
        {**_req("hi"), "schema_version": "2"},
        {**_req("hi"), "schema_version": 1},
        {k: v for k, v in _req("hi").items() if k != "conversation_id"},
        {**_req("hi"), "conversation_id": "   "},
        {**_req("hi"), "user_utterance": 5},
        {**_req("hi"), "history": "nope"},
        {**_req("hi"), "history": [{"role": "system", "text": "x"}]},
        {**_req("hi"), "history": [{"role": "user"}]},
        {**_req("hi"), "history": ["x"]},
        {**_req("hi"), "scenario_context": []},
        {**_req("x" * 2001)},
    ],
)
def test_parse_rejects_contract_violations(body: object):
    with pytest.raises(RequestError):
        parse_turn_request(body)


def test_null_context_is_empty():
    assert parse_turn_request({**_req("hi"), "scenario_context": None}).scenario_context == {}


def test_reset_request():
    assert parse_reset_request({"conversation_id": "c9"}) == "c9"
    with pytest.raises(RequestError):
        parse_reset_request({})


# ---- deterministic replies ----


def _first_tool(out: dict[str, Any]) -> str | None:
    calls = out["tool_calls"]
    return calls[0]["name"] if calls else None


@pytest.mark.parametrize(
    ("utterance", "tool", "end"),
    [
        ("Main kal tak pay kar dunga", "record_promise", False),
        ("I already paid last week", "lookup_account", False),
        ("I am busy, call later", "schedule_callback", True),
        ("Let me talk to a human", "transfer_to_human", True),
        ("bye", "end_call", True),
        ("what is this about", None, False),
    ],
)
def test_reply_rules(utterance: str, tool: str | None, end: bool):
    out = reply(parse_turn_request(_req(utterance, [{"role": "agent", "text": "hello"}])))
    assert _first_tool(out) == tool
    assert out["end_call"] is end
    assert isinstance(out["agent_utterance"], str) and out["agent_utterance"]


def test_reply_is_deterministic():
    req = parse_turn_request(_req("main kal pay kar dunga"))
    assert reply(req) == reply(req)


def test_opening_turn_greets_with_lender():
    out = reply(parse_turn_request(_req("", [], {"lender": "Acme Loans"})))
    assert "Acme Loans" in out["agent_utterance"]
    assert out["tool_calls"] == [] and out["end_call"] is False


def test_amount_formatting_and_bad_amount():
    out = reply(parse_turn_request(_req("why are you calling", [{"role": "agent", "text": "hi"}])))
    assert "Rs 12,500" in out["agent_utterance"]
    for bad in (True, -5, "12500", None):
        o = reply(parse_turn_request(_req("why", [{"role": "agent", "text": "hi"}], {"amount_due": bad})))
        assert "the pending amount" in o["agent_utterance"]


def test_keyword_match_is_whole_word():
    # "paid" must not fire on "unpaid"; "kal" must not fire on "kalpana"
    out = reply(parse_turn_request(_req("kalpana here, it is unpaid?", [{"role": "agent", "text": "hi"}])))
    assert out["tool_calls"] == []


def test_paid_without_loan_id_has_no_lookup():
    out = reply(parse_turn_request(_req("already paid", [{"role": "agent", "text": "hi"}], {})))
    assert out["tool_calls"] == []


# ---- HTTP server (in-process, loopback only) ----


@pytest.fixture
def base_url() -> Iterator[str]:
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield f"http://{host!s}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _call(url: str, body: bytes | None = None, method: str = "GET") -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_http_healthz(base_url: str):
    assert _call(base_url + "/healthz") == (200, {"status": "ok", "agent": "stub"})


def test_http_turn_follows_contract(base_url: str):
    status, out = _call(base_url + "/turn", json.dumps(_req("kal pay kar dunga")).encode(), "POST")
    assert status == 200
    assert set(out) == {"agent_utterance", "tool_calls", "end_call", "latency_ms"}
    assert out["tool_calls"][0] == {"name": "record_promise", "args": {"date": "tomorrow", "amount": 12500}}
    assert isinstance(out["latency_ms"], int | float) and out["latency_ms"] >= 0


def test_http_reset(base_url: str):
    assert _call(base_url + "/reset", b'{"conversation_id": "c1"}', "POST") == (200, {"ok": True})


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/turn", b"{not json", 400),
        ("/turn", b"\xff\xfe", 400),
        ("/turn", b'{"schema_version": "9"}', 422),
        ("/reset", b"{}", 422),
        ("/nope", b"{}", 404),
        ("/turn", b"x" * (MAX_BODY + 1), 413),
    ],
)
def test_http_errors(base_url: str, path: str, body: bytes, status: int):
    code, out = _call(base_url + path, body, "POST")
    assert code == status
    assert "error" in out


def test_http_get_on_post_route_is_405(base_url: str):
    assert _call(base_url + "/turn")[0] == 405


# ---- revise round 1: hostile inputs, methods, timeouts ----


def _raw(base_url: str, method: str, path: str, body: bytes | None = None) -> tuple[int, dict[str, str], bytes]:
    import http.client
    from urllib.parse import urlsplit

    u = urlsplit(base_url)
    conn = http.client.HTTPConnection(u.hostname or "127.0.0.1", u.port, timeout=5)
    conn.request(method, path, body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, dict(resp.getheaders()), data


@pytest.mark.parametrize("literal", [b"Infinity", b"-Infinity", b"NaN", b"1e309"])
def test_http_non_finite_numbers_are_422(base_url: str, literal: bytes):
    body = (
        b'{"schema_version":"1","conversation_id":"c","history":[],"user_utterance":"kal",'
        b'"scenario_context":{"amount_due":' + literal + b"}}"
    )
    code, _, data = _raw(base_url, "POST", "/turn", body)
    assert code == 422 and b"error" in data


def test_http_huge_integer_is_400(base_url: str):
    code, _, _ = _raw(base_url, "POST", "/turn", b'{"x": ' + b"9" * 5000 + b"}")
    assert code == 400


def test_record_promise_amount_never_non_finite():
    out = reply(parse_turn_request(_req("kal pay", [{"role": "agent", "text": "hi"}], {"amount_due": float("nan")})))
    assert out["tool_calls"][0]["args"]["amount"] is None
    json.dumps(out, allow_nan=False)  # must not raise


@pytest.mark.parametrize(
    ("method", "path", "allow"),
    [
        ("PUT", "/turn", "POST"),
        ("DELETE", "/reset", "POST"),
        ("OPTIONS", "/healthz", "GET"),
        ("POST", "/healthz", "GET"),
    ],
)
def test_http_wrong_method_is_405_with_allow(base_url: str, method: str, path: str, allow: str):
    code, headers, data = _raw(base_url, method, path, b"{}" if method != "OPTIONS" else None)
    assert code == 405 and headers.get("Allow") == allow
    assert json.loads(data) == {"error": "method not allowed"}


def test_http_head_is_405_without_body(base_url: str):
    code, headers, data = _raw(base_url, "HEAD", "/healthz")
    assert code == 405 and headers.get("Allow") == "GET" and data == b""


def test_http_unknown_path_any_method_is_404(base_url: str):
    assert _raw(base_url, "PUT", "/nope", b"{}")[0] == 404


def test_server_timeout_and_backlog():
    from vaa_reference_agent.server import SOCKET_TIMEOUT, _Handler

    server = make_server("127.0.0.1", 0)
    try:
        assert _Handler.timeout == SOCKET_TIMEOUT <= 30
        assert server.request_queue_size >= 64
    finally:
        server.server_close()


def test_stalled_client_is_dropped(monkeypatch: pytest.MonkeyPatch):
    import socket

    from vaa_reference_agent import server as srv

    monkeypatch.setattr(srv._Handler, "timeout", 0.5)
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        s = socket.create_connection(("127.0.0.1", int(server.server_address[1])), timeout=5)
        s.sendall(b"POST /turn HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\n{")  # promises 100 bytes, sends 1
        s.settimeout(5)
        assert s.recv(1024) == b""  # server closed the connection after its timeout, no reply
        s.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
