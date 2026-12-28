"""Independent checks of `vaa check-agent`: every combination of the row rules, and replies that dodge the limits."""

from __future__ import annotations

import contextlib
import itertools
import random
import socket
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from check_agent_sim import FakeBot

from vaa.adapter import client as client_module
from vaa.adapter.client import AgentClient, FailureKind, parse_address
from vaa.adapter.conformance import check_agent

pytestmark = pytest.mark.unit

GOOD = '{"agent_utterance": "ji", "tool_calls": [], "end_call": false, "latency_ms": 0}'
HEALTH: dict[str, list[dict[str, Any]]] = {
    "ok": [{}, {"raw": "down"}],
    "bad": [{"status": 404}, {"status": 204}, {"mode": "hang"}, {"mode": "close"}],
    "down": [{"mode": "refused"}, {"mode": "connect_timeout"}],
}
RESET: dict[str, list[dict[str, Any]]] = {
    "ok": [{}, {"raw": '{"ok": true, "n": 1}'}],
    "bad": [
        {"raw": '{"ok": 1}'},
        {"raw": "[]"},
        {"status": 500},
        {"mode": "hang"},
        {"mode": "rst"},
        {"mode": "refused"},
    ],
}
TURN: dict[str, list[dict[str, Any]]] = {
    "valid": [{}, {"raw": GOOD}, {"raw": GOOD.replace("false", "true")}, {"status": 299}, {"delay": 1.0}],
    "invalid": [
        {"raw": GOOD.replace("false", '"false"')},
        {"raw": GOOD.replace("0}", "true}")},
        {"raw": GOOD.replace("0}", "-0.001}")},
        {"raw": GOOD[:-1]},
        {"raw": ""},
    ],
    "none": [{"status": 500}, {"status": 300}, {"mode": "rst"}, {"mode": "truncated"}, {"mode": "refused"}],
    "late": [{"mode": "hang"}, {"mode": "connect_timeout"}, {"delay": 1.001}],
}


def _oracle(health: str, reset: str, turns: tuple[str, ...]) -> list[str]:
    if health == "down":
        return ["fix"] + ["not_checked"] * 4
    late = "late" in turns
    seen = turns[: turns.index("late")] if late else turns
    all_three = sum(t in ("valid", "invalid") for t in seen) == 3
    return [
        "pass" if health == "ok" else "fix",
        "pass" if reset == "ok" else "fix",
        "pass" if all_three else "fix",
        "fix" if "invalid" in seen else "pass" if all_three else "not_checked",
        "fix" if late else "pass" if all_three else "not_checked",
    ]


def test_row_states_for_every_combination():
    """All 3 x 2 x 4^3 kinds of bot, three seeded bots of each kind."""
    rng = random.Random(4711)
    for health, reset, *kinds in itertools.product(HEALTH, RESET, TURN, TURN, TURN):
        turns = tuple(kinds)
        want = _oracle(health, reset, turns)
        for _ in range(3):
            behaviour = {"health": rng.choice(HEALTH[health]), "reset": rng.choice(RESET[reset])}
            behaviour |= {f"turn{n}": rng.choice(TURN[kind]) for n, kind in enumerate(turns, 1)}
            result = check_agent(FakeBot(behaviour).client())
            assert [row.state.value for row in result.rows] == want, behaviour
            assert result.ready == (want == ["pass"] * 5)


@contextlib.contextmanager
def _raw_server(answer: Callable[[socket.socket], None]) -> Iterator[str]:
    """One request, answered by `answer` with raw bytes."""
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def serve() -> None:
            with contextlib.suppress(OSError):
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(5)
                    conn.recv(65536)
                    answer(conn)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread.join(5)


@pytest.mark.parametrize("start", [b"Content-Length: 50\r\n\r\n", b"Content-Length: 50\r\n\r\n{", b"\r\n"])
def test_silence_after_the_headers_is_a_timeout(start: bytes, monkeypatch: pytest.MonkeyPatch):
    """The socket's own timeout can fire just before the caller wakes up; that is still "no reply in time"."""
    join = threading.Thread.join

    def wake_up_late(self: threading.Thread, timeout: float | None = None) -> None:
        join(self, timeout)
        time.sleep(0.15)

    monkeypatch.setattr(client_module._Worker, "join", wake_up_late)
    done = threading.Event()

    def answer(conn: socket.socket) -> None:
        conn.sendall(b"HTTP/1.1 200 OK\r\n" + start)
        done.wait(5)

    with _raw_server(answer) as url:
        exchange = AgentClient(parse_address(url), 0.15).call("POST", "/turn", {})
        done.set()
    assert exchange.failure is FailureKind.TIMEOUT


def test_a_negative_chunk_size_does_not_lift_the_size_cap():
    """http.client reads "-1" as "everything until the connection closes"."""
    sent = 0

    def answer(conn: socket.socket) -> None:
        nonlocal sent
        conn.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-1\r\n")
        for _ in range(48):
            conn.sendall(b"x" * 1024 * 1024)
            sent += 1

    with _raw_server(answer) as url:
        AgentClient(parse_address(url), 10).call("GET", "/healthz")
    assert sent < 24, f"the client took {sent} MB of a reply that is capped at 1 MB"
