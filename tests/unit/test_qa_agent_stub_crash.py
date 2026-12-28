"""QA probes (V1.3/V1.4 tester): inputs that are valid JSON within MAX_BODY but make the stub drop the
connection with no HTTP response (an unhandled exception in the handler) instead of answering 4xx/200."""

from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Iterator

import pytest

from vaa_reference_agent import make_server, parse_turn_request, reply

pytestmark = pytest.mark.unit

BASE = {"schema_version": "1", "conversation_id": "c1", "history": [], "user_utterance": "kal pay kar dunga"}


@pytest.fixture()
def port() -> Iterator[int]:
    server = make_server("127.0.0.1", 0)
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    t.start()
    yield int(server.server_address[1])
    server.shutdown()
    server.server_close()


def _post(port: int, raw: bytes) -> int:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/turn", body=raw, headers={"Content-Type": "application/json"})
    status = c.getresponse().status
    c.close()
    return status


@pytest.mark.parametrize("amount", [float("inf"), float("-inf"), float("nan"), 1e309])
def test_reply_survives_non_finite_amount(amount: float) -> None:
    # json.loads accepts Infinity/NaN; int(inf) raises OverflowError, int(nan) raises ValueError
    req = parse_turn_request({**BASE, "scenario_context": {"amount_due": amount}})
    out = reply(req)
    assert "pending amount" in out["agent_utterance"]


def test_http_infinity_amount_gets_a_response(port: int) -> None:
    raw = json.dumps({**BASE, "scenario_context": {"amount_due": float("inf")}}).encode()
    assert _post(port, raw) in (200, 422)


def test_http_deeply_nested_json_gets_400(port: int) -> None:
    # 60 KB, under MAX_BODY: json.loads raises RecursionError, which _body() does not catch
    raw = b'{"x":' + b"[" * 30000 + b"]" * 30000 + b"}"
    assert _post(port, raw) == 400
