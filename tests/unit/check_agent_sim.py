"""Made-up bots for the check-agent tests: the same behaviour played by a fake transport or by a real loopback server.

Behaviours are the ones described in scripts/make_check_agent_cases.py. This file knows how a bot misbehaves, not what
the checker should say about it.
"""

from __future__ import annotations

import base64
import contextlib
import json
import socket
import struct
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from vaa.adapter.client import MAX_BODY, AgentClient, Exchange, FailureKind, RawReply, TransportError, parse_address

CASES = Path(__file__).resolve().parents[2] / "evals" / "datasets" / "check_agent_cases.jsonl"
STEPS = ("health", "reset", "turn1", "turn2", "turn3")
HEALTHY: dict[str, dict[str, Any]] = {
    "health": {"status": "ok"},
    "reset": {"ok": True},
    **{
        f"turn{n}": {"agent_utterance": f"Sample answer {n}.", "tool_calls": [], "end_call": False, "latency_ms": 12}
        for n in (1, 2, 3)
    },
}
Behaviour = dict[str, dict[str, Any]]

# how each way of (mis)using the connection ends for a client that follows the HTTP rules and our limits
BROKEN_MODES = {"rst", "close", "truncated", "garbage", "chunk_cut", "chunk_bad_size", "chunk_negative_cut"} | {
    *("chunk_huge_cut", "header_line_huge", "headers_many", "headers_flood")
}
STALLS = {
    "hang": b"",
    "stall_in_headers": b"HTTP/1.1 200 OK\r\nX-Slow: ",
    "stall_length": b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n",
    "stall_no_length": b"HTTP/1.1 200 OK\r\n\r\n",
    "stall_mid_body": b'HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n{"ok": ',
    "stall_chunked": b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n",
    "stall_mid_chunk": b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n32\r\n{"ok": ',
}
DRIPS = {
    "drip_headers": b"HTTP/1.1 200 OK\r\nX-Slow: ",
    "drip_body": b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n",
}
FLOODS = {
    "flood_no_length": b"\r\n",
    "flood_chunked": b"Transfer-Encoding: chunked\r\n\r\n",
    "flood_chunk_huge": b"Transfer-Encoding: chunked\r\n\r\n7fffffffffff\r\n",
    "flood_negative": b"Transfer-Encoding: chunked\r\n\r\n-1\r\n",
}
FLOOD_BYTES = 64 * 1024 * 1024  # what a flooding bot sends if nobody stops it
TIMEOUT_MODES = {*STALLS, *DRIPS, "connect_timeout"}


def takes_too_long(step: dict[str, Any]) -> bool:
    return step.get("mode") in TIMEOUT_MODES or step.get("delay", 0) > 1


def load_cases() -> list[dict[str, Any]]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]


@dataclass(frozen=True)
class Wire:
    """What the bot really does for one step."""

    mode: str
    status: int
    body: bytes
    delay: float  # share of the time limit


def wire(name: str, step: dict[str, Any]) -> Wire:
    if "raw" in step:
        body = step["raw"].encode("utf-8")
    elif "b64" in step:
        body = base64.b64decode(step["b64"])
    elif "repeat" in step:
        prefix, unit, count, suffix = step["repeat"]
        body = (prefix + unit * count + suffix).encode("utf-8")
    else:
        reply = {**HEALTHY[name], **step.get("set", {})}
        for key in step.get("remove", []):
            del reply[key]
        body = json.dumps(reply, ensure_ascii=False).encode("utf-8")
    return Wire(step.get("mode", "reply"), step.get("status", 200), body, step.get("delay", 0.0))


def step_name(path: str, turns_so_far: int) -> str:
    return {"/healthz": "health", "/reset": "reset", "/turn": f"turn{turns_so_far + 1}"}[path]


class FakeBot:
    """A `Transport` and a clock in one: no sockets, no waiting. Keeps every request it saw."""

    def __init__(self, behaviour: Behaviour) -> None:
        self.behaviour = behaviour
        self.now = 1000.0
        self.requests: list[tuple[str, str, Any]] = []

    def clock(self) -> float:
        return self.now

    def turns(self) -> list[dict[str, Any]]:
        return [body for _, path, body in self.requests if path == "/turn"]

    def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        path = urlsplit(url).path
        name = step_name(path, len(self.turns()))
        self.requests.append((method, path, None if body is None else json.loads(body)))
        w = wire(name, self.behaviour.get(name, {}))
        if w.mode == "refused":
            raise TransportError(FailureKind.NO_CONNECTION, connected=False)
        if w.mode in TIMEOUT_MODES:
            self.now += timeout
            raise TransportError(FailureKind.TIMEOUT, connected=w.mode != "connect_timeout")
        if w.mode in BROKEN_MODES:
            raise TransportError(FailureKind.BROKEN, connected=True)
        self.now += w.delay * timeout
        if w.mode in FLOODS:
            return RawReply(w.status, bytes(MAX_BODY + 1))
        return RawReply(w.status, w.body)

    def client(self, timeout: float = 32.0) -> AgentClient:  # a power of two: shares of it are exact
        return AgentClient(parse_address("http://bot.test"), timeout, transport=self, clock=self.clock)


class LoopbackBot:
    """The same behaviours over real sockets on 127.0.0.1. Raw sockets, so that it can break the HTTP rules."""

    def __init__(self, behaviour: Behaviour, limit: float = 0.2) -> None:
        self.behaviour = behaviour
        self.limit = limit
        self.requests: list[tuple[str, bytes]] = []  # request line, whole request
        self.stop = threading.Event()
        self.flooded = 0  # bytes a flood got rid of
        self.turns = 0
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._threads: list[threading.Thread] = []
        self._accepting = threading.Thread(target=self._accept, daemon=True)
        self._accepting.start()

    def _accept(self) -> None:
        while not self.stop.is_set():
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            thread = threading.Thread(target=self._serve, args=(conn,), daemon=True)
            self._threads.append(thread)
            thread.start()

    def close(self) -> None:
        self.stop.set()
        with contextlib.suppress(OSError):  # wakes up accept()
            socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
        self._listener.close()
        for thread in [self._accepting, *self._threads]:
            thread.join(5)

    def _serve(self, conn: socket.socket) -> None:
        with conn, contextlib.suppress(OSError):
            conn.settimeout(5)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                data += chunk
                if data[0] == 0x16:  # a TLS hello: a plain HTTP server cannot answer that
                    return
            head, _, body = data.partition(b"\r\n\r\n")
            length = next(
                (int(h.split(b":")[1]) for h in head.split(b"\r\n") if h.lower().startswith(b"content-length:")), 0
            )
            while len(body) < length:
                body += conn.recv(65536)
            line = head.split(b"\r\n")[0].decode("ascii")
            path = "/" + urlsplit(line.split(" ")[1]).path.rsplit("/", 1)[1]  # any base path
            name = step_name(path, self.turns)
            self.turns += path == "/turn"
            self.requests.append((line, head + b"\r\n\r\n" + body))
            self._answer(conn, wire(name, self.behaviour.get(name, {})))

    def _drip(self, conn: socket.socket, start: bytes) -> None:
        conn.sendall(start)
        while not self.stop.wait(0.02):
            conn.sendall(b"x")

    def _answer(self, conn: socket.socket, w: Wire) -> None:
        # a redirect points back at this server, so following it would show up in `requests`
        head = (
            f"HTTP/1.1 {w.status} Status\r\nContent-Type: application/json\r\nLocation: {self.url}/healthz\r\n"
            f"Content-Length: {len(w.body)}\r\n\r\n"
        ).encode("ascii")
        ok = b"HTTP/1.1 200 OK\r\n"
        chunked = ok + b"Transfer-Encoding: chunked\r\n\r\n"
        if w.mode in STALLS:
            conn.sendall(STALLS[w.mode])
            self.stop.wait(60)
        elif w.mode in DRIPS:
            self._drip(conn, DRIPS[w.mode])
        elif w.mode in FLOODS:
            conn.sendall(ok + FLOODS[w.mode])
            block = b"x" * 65536
            if w.mode == "flood_chunked":
                block = b"10000\r\n" + block + b"\r\n"
            while self.flooded < FLOOD_BYTES:
                conn.sendall(block)
                self.flooded += len(block)
        elif w.mode == "headers_flood":
            line = b"X-Pad: " + b"x" * 60000 + b"\r\n"
            conn.sendall(ok + line * 90 + b"Content-Length: 0\r\n\r\n")
        elif w.mode == "headers_many":
            conn.sendall(ok + b"X-Pad: x\r\n" * 150 + head.partition(b"\r\n")[2] + w.body)
        elif w.mode == "header_line_huge":
            conn.sendall(ok + b"X-Pad: " + b"x" * 70000 + b"\r\n" + head.partition(b"\r\n")[2] + w.body)
        elif w.mode == "chunk_cut":
            conn.sendall(chunked + _chunk(w.body))
        elif w.mode == "chunk_bad_size":
            conn.sendall(chunked + b"size\r\n" + w.body + b"\r\n0\r\n\r\n")
        elif w.mode == "chunk_negative_cut":
            conn.sendall(chunked + b"-1\r\n" + w.body)
        elif w.mode == "chunk_huge_cut":
            conn.sendall(chunked + b"7fffffffffff\r\n" + w.body)
        elif w.mode == "chunked":
            conn.sendall(chunked + _chunk(w.body) + b"0\r\n\r\n")
        elif w.mode == "chunked_small":
            parts = [_chunk(w.body[i : i + 7]) for i in range(0, len(w.body), 7)]
            conn.sendall(chunked + b"".join(parts) + b"0\r\n\r\n")
        elif w.mode == "chunked_trailer":
            conn.sendall(chunked + _chunk(w.body, b";name=value") + b"0\r\nX-Trailer: yes\r\n\r\n")
        elif w.mode == "until_close":
            conn.sendall(ok + b"\r\n" + w.body)
        elif w.mode == "http10":
            conn.sendall(b"HTTP/1.0 200 OK\r\n\r\n" + w.body)
        elif w.mode == "continue_first":
            conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n" + head + w.body)
        elif w.mode == "rst":
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if _WINDOWS else "ii", 1, 0))
        elif w.mode == "close":
            pass
        elif w.mode == "truncated":
            conn.sendall(head + w.body[:-3])
        elif w.mode == "garbage":
            conn.sendall(b"\x00\x01 this is not HTTP\r\n\r\n")
        elif w.mode != "reply":
            raise AssertionError(f"unknown mode {w.mode}")
        else:
            self.stop.wait(w.delay * self.limit)
            conn.sendall(head + (b"" if w.status == 204 else w.body))


def _chunk(data: bytes, extension: bytes = b"") -> bytes:
    return f"{len(data):x}".encode("ascii") + extension + b"\r\n" + data + b"\r\n"


class PatientClient(AgentClient):
    """Gives a loopback bot plenty of time, except for the steps that are meant to run into the limit.

    So a busy machine cannot turn a healthy step into a slow one. The first call gets a longer short limit, because
    there it matters that the connection itself was made in time.
    """

    def __init__(self, bot: LoopbackBot) -> None:
        super().__init__(parse_address(bot.url), 60.0)
        self._bot = bot
        self._turns = 0

    def call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Exchange:
        name = step_name(path, self._turns)
        self._turns += path == "/turn"
        slow = takes_too_long(self._bot.behaviour.get(name, {}))
        self.timeout = (1.0 if name == "health" else self._bot.limit) if slow else 60.0
        return super().call(method, path, payload)


_WINDOWS = hasattr(socket, "SIO_RCVALL")


@contextlib.contextmanager
def loopback_bot(behaviour: Behaviour, limit: float = 0.2) -> Iterator[LoopbackBot]:
    bot = LoopbackBot(behaviour, limit)
    try:
        yield bot
    finally:
        bot.close()
