"""HTTP client for a bot that follows the adapter contract.

How the total deadline works: `requests` timeouts only limit each single wait on the socket, so a bot that drips one
byte at a time could hold us forever. Each request therefore runs in its own daemon thread. The caller waits for that
thread for at most `timeout` seconds; when the time is up it shuts the socket down and reports a timeout. The abandoned
thread ends then, or about 5 s later on Windows if the bot stays silent. This covers name lookup,
connecting, sending, headers and body alike. The socket's own timeout is set a little
later than the deadline: it is only a safety net for an abandoned thread and never decides the outcome.

How the size cap works: every byte read from the socket is counted (`_MeteredReader`), so no trick with chunk sizes,
missing lengths or endless headers gets past it.

Every request uses a fresh connection and a fresh session: no proxy or netrc settings from the environment, no
redirects, no cookies carried over, no retries.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import math
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import HTTPError
from urllib3.util.connection import create_connection

DEFAULT_TIMEOUT = 30.0
MAX_BODY = 1024 * 1024  # 1 MB
MAX_WIRE = 2 * MAX_BODY  # all bytes of a reply: body, chunk sizes and headers
MAX_DEPTH = 100  # levels of nested JSON; far below where Python's own parser gives up
_SOCKET_GRACE = 5.0  # seconds after the deadline at which an abandoned thread gives up by itself
_LOOPBACK_CONNECT = 0.25  # seconds; a listening loopback port answers at once


# ---------- address ----------


class AddressError(ValueError):
    """The bot address cannot be used. The message never repeats the address (it may hold a password)."""


@dataclass(frozen=True)
class Address:
    """`base` is what we call (may hold credentials and a query); `shown` is safe to print."""

    base: str
    shown: str

    def url(self, path: str) -> str:
        parts = urlsplit(self.base)
        return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") + path, parts.query, ""))


def parse_address(text: str) -> Address:
    """Check an http(s) address and split off what must not be shown. Raises AddressError."""
    if any(c.isspace() or not c.isprintable() for c in text):
        raise AddressError("the address must not contain spaces or control characters")
    try:
        parts = urlsplit(text)
        if parts.scheme not in ("http", "https"):
            raise AddressError("the address must start with http:// or https://")
        if not parts.hostname or parts.port == 0:
            raise AddressError("the address needs a host name and a valid port, like http://localhost:8080")
        # requests' own checks: host labels, encoding of the path and of any credentials
        prepared = requests.Request("GET", text).prepare().url or ""
        clean = urlsplit(prepared)
        host = clean.hostname or ""
        host = f"[{host}]" if ":" in host else host
        netloc = host if clean.port is None else f"{host}:{clean.port}"
    except AddressError:
        raise
    except ValueError as e:  # bad port, bad IPv6, InvalidURL, UnicodeError
        raise AddressError("the address is not valid; it should look like http://localhost:8080") from e
    return Address(base=text, shown=urlunsplit((clean.scheme, netloc, clean.path.rstrip("/"), "", "")))


# ---------- transport ----------


class FailureKind(StrEnum):
    NO_CONNECTION = "no_connection"
    TIMEOUT = "timeout"
    BROKEN = "broken"


class TransportError(Exception):
    """No complete HTTP reply. `connected` says whether we ever got through to the bot."""

    def __init__(self, kind: FailureKind, *, connected: bool) -> None:
        super().__init__(kind.value)
        self.kind = kind
        self.connected = connected


@dataclass(frozen=True)
class RawReply:
    """An HTTP reply. A body longer than MAX_BODY is given as MAX_BODY + 1 bytes, which is all `decode_body` needs."""

    status: int
    body: bytes


class Transport(Protocol):
    def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        """One request, one complete reply. Raises TransportError."""
        ...


class _Session(requests.Session):
    def __init__(self) -> None:
        super().__init__()
        self.trust_env = False
        self.mount("http://", _Adapter())
        self.mount("https://", _Adapter())

    def get_redirect_target(self, resp: requests.Response) -> str | None:
        """Never look at Location: even with allow_redirects=False requests would parse it and read the whole body."""
        return None


class _Worker(threading.Thread):
    """One request in its own thread, so that the caller can stop waiting at any moment."""

    def __init__(self, method: str, url: str, body: bytes | None, timeout: float) -> None:
        super().__init__(name="vaa-check-agent", daemon=True)
        self._request = (method, url, body, timeout)
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._aborted = False
        self.connected = False
        self.overflow = False  # the bot sent more than MAX_WIRE bytes
        self.reply: RawReply | None = None
        self.error: Exception | None = None

    def attach(self, sock: socket.socket) -> None:
        """Called by our connection classes once the bot (and TLS, if any) has answered the connect."""
        with self._lock:
            if self._aborted:
                raise OSError("request was abandoned")
            self._sock = sock
            self.connected = True

    def abort(self) -> None:
        with self._lock:
            self._aborted = True
            if self._sock is not None:
                # the plain socket call, also for TLS: it may wake the reading thread early
                with contextlib.suppress(OSError):  # already closed
                    socket.socket.shutdown(self._sock, socket.SHUT_RDWR)

    def run(self) -> None:
        try:
            self.reply = self._fetch()
        except Exception as e:  # noqa: BLE001 - handed to the caller, which re-raises anything unexpected
            self.error = e

    def _fetch(self) -> RawReply:
        method, url, body, timeout = self._request
        # identity: we count and read plain bytes, so a small compressed body cannot unpack into a huge one
        headers = {"Accept": "application/json", "Accept-Encoding": "identity", "Connection": "close"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        with (
            _Session() as session,
            session.request(
                method,
                url,
                data=body,
                headers=headers,
                timeout=timeout + _SOCKET_GRACE,
                allow_redirects=False,
                stream=True,
            ) as response,
        ):
            chunks: list[bytes] = []
            missing = MAX_BODY + 1
            try:
                while missing > 0:
                    chunk: bytes = response.raw.read(min(missing, 65536), decode_content=False)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    missing -= len(chunk)
            except (OSError, HTTPError, ValueError):
                if not self.overflow:
                    raise
                return RawReply(response.status_code, bytes(MAX_BODY + 1))
            return RawReply(response.status_code, b"".join(chunks))


class _MeteredReader(io.RawIOBase):
    """Passes on what a socket sends and fails once that is more than MAX_WIRE bytes."""

    def __init__(self, raw: io.RawIOBase) -> None:
        super().__init__()
        self._raw = raw
        self._left = MAX_WIRE

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int | None:
        count = self._raw.readinto(buffer)
        self._left -= count or 0
        if self._left < 0:
            worker = threading.current_thread()
            if isinstance(worker, _Worker):
                worker.overflow = True
            raise OSError("the reply is too large")
        return count

    def close(self) -> None:
        self._raw.close()
        super().close()


class _MeteredResponse(http.client.HTTPResponse):
    def __init__(self, sock: socket.socket, *args: Any, **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        self.fp.close()  # nothing has been read yet
        self.fp = io.BufferedReader(_MeteredReader(sock.makefile("rb", buffering=0)))


class _TrackedConnection(HTTPConnection):
    """Tells the worker thread which socket it uses, so that it can be shut down at the deadline, and meters replies."""

    response_class = _MeteredResponse

    def _new_conn(self) -> socket.socket:
        # On Windows `localhost` tries ::1 first and takes 2 s to give up when the bot only listens on 127.0.0.1.
        # That wait is ours, not the bot's, so probe both loopback addresses quickly before the normal path.
        if self.host.lower() == "localhost":
            for host in ("127.0.0.1", "::1"):
                try:
                    sock = create_connection((host, self.port), _LOOPBACK_CONNECT, socket_options=self.socket_options)
                except OSError:
                    continue
                sock.settimeout(self.timeout)
                return sock
        return super()._new_conn()

    def connect(self) -> None:
        super().connect()
        worker = threading.current_thread()
        if isinstance(worker, _Worker) and self.sock is not None:
            worker.attach(self.sock)


class _TrackedTLSConnection(_TrackedConnection, HTTPSConnection):
    pass


class _HTTPPool(HTTPConnectionPool):
    ConnectionCls = _TrackedConnection


class _HTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _TrackedTLSConnection


class _Adapter(HTTPAdapter):
    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any) -> None:
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}


class HttpTransport:
    """Real HTTP with a hard total deadline (see the module docstring)."""

    def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        worker = _Worker(method, url, body, timeout)
        worker.start()
        worker.join(timeout)
        if worker.is_alive():
            worker.abort()
            raise TransportError(FailureKind.TIMEOUT, connected=worker.connected)
        if worker.reply is not None:
            return worker.reply
        error = worker.error
        # RequestException is an OSError; ValueError covers what urllib3 and http.client raise on malformed replies
        if not isinstance(error, OSError | HTTPError | ValueError):
            raise error or RuntimeError("request thread ended without a result")
        kind = FailureKind.BROKEN if worker.connected else FailureKind.NO_CONNECTION
        raise TransportError(kind, connected=worker.connected) from error


# ---------- client ----------


@dataclass(frozen=True)
class Exchange:
    """What came of one request. `failure` is None when a complete reply arrived within the limit."""

    elapsed: float
    status: int | None = None
    body: bytes = b""
    failure: FailureKind | None = None
    connected: bool = True

    @property
    def is_2xx(self) -> bool:
        return self.failure is None and self.status is not None and 200 <= self.status < 300


class AgentClient:
    """Calls one bot. `transport` and `clock` can be replaced in tests."""

    def __init__(
        self,
        address: Address,
        timeout: float = DEFAULT_TIMEOUT,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.perf_counter,  # monotonic() only ticks every 16 ms on Windows
    ) -> None:
        self.address = address
        self.timeout = timeout
        self._transport: Transport = transport or HttpTransport()
        self._clock = clock

    def call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Exchange:
        body = None if payload is None else json.dumps(payload, allow_nan=False).encode("ascii")
        start = self._clock()
        try:
            reply = self._transport.send(method, self.address.url(path), body, self.timeout)
        except TransportError as e:
            elapsed = self._clock() - start
            # whatever went wrong after the limit, the limit came first
            kind = FailureKind.TIMEOUT if elapsed > self.timeout else e.kind
            return Exchange(elapsed, failure=kind, connected=e.connected)
        elapsed = self._clock() - start
        if elapsed > self.timeout:
            return Exchange(elapsed, failure=FailureKind.TIMEOUT)
        return Exchange(elapsed, status=reply.status, body=reply.body)


# ---------- reading a reply ----------


class BadBody(StrEnum):
    EMPTY = "empty"
    TOO_LARGE = "too_large"
    NOT_JSON = "not_json"
    BAD_NUMBER = "bad_number"
    TOO_DEEP = "too_deep"


class BadBodyError(ValueError):
    def __init__(self, reason: BadBody) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _reject_constant(name: str) -> float:
    raise BadBodyError(BadBody.BAD_NUMBER)


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise BadBodyError(BadBody.BAD_NUMBER)
    return value


def _too_deep(value: object) -> bool:
    level: list[Any] = [value]
    for _ in range(MAX_DEPTH + 1):  # one pass per level of dicts and lists
        level = [item for item in level if isinstance(item, dict | list)]
        if not level:
            return False
        level = [child for item in level for child in (item.values() if isinstance(item, dict) else item)]
    return True


def decode_body(raw: bytes) -> object:
    """Decode a JSON reply. Raises BadBodyError, and nothing else, for anything unusable."""
    if len(raw) > MAX_BODY:
        raise BadBodyError(BadBody.TOO_LARGE)
    if not raw.strip():
        raise BadBodyError(BadBody.EMPTY)
    try:
        value: object = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant, parse_float=_finite_float)
    except BadBodyError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BadBodyError(BadBody.NOT_JSON) from e
    except ValueError as e:  # an integer over Python's 4300-digit limit
        raise BadBodyError(BadBody.BAD_NUMBER) from e
    except RecursionError as e:
        raise BadBodyError(BadBody.TOO_DEEP) from e
    if _too_deep(value):
        raise BadBodyError(BadBody.TOO_DEEP)
    return value
