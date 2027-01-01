"""Talks to a language model on this computer through Ollama's own `POST /api/chat`.

`ChatModel` is all the rest of the bot knows about a model, so tests use a fake one. `gemini.py` holds the other client;
both send their requests with `post_json`.

The time limit covers the whole answer. A `requests` timeout only limits each single wait on the socket, so before every
read the socket gets only the time that is left (`_LimitedReader`); the same reader counts bytes. When time runs out the
connection closes, and Ollama then stops working on the answer. The same happens when the call is reset meanwhile.
Looking up the name, connecting and the TLS handshake happen in a helper thread, because nothing can interrupt them
(`_connect_in_time`).
"""

from __future__ import annotations

import http.client
import io
import ipaddress
import json
import math
import re
import socket
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Protocol
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import HTTPError

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
MAX_ANSWER = 256 * 1024  # bytes, headers included
CONNECT_TIMEOUT = 5.0
_STOP_CHECK = 0.1  # seconds between two looks at `stop_signal` while waiting for the model
# small on purpose: the model runs on a laptop without a graphics card
OPTIONS = {"num_ctx": 4096, "num_predict": 200, "temperature": 0}
KEEP_ALIVE = "5m"  # the model leaves memory after this long without a call

_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", re.ASCII)

Message = dict[str, Any]


class ConfigError(ValueError):
    """A setting that cannot be used. The message never repeats a web address (it may hold a password)."""


class ModelError(Exception):
    """No usable answer. `message` is plain text for the caller of the bot and holds nothing the model sent."""

    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.server_fault = False  # the model's server failed; the question was not the reason
        self.status = status
        self.code = code
        self.message = message


def model_unreachable() -> ModelError:
    return ModelError(HTTPStatus.SERVICE_UNAVAILABLE, "model_unreachable", "The AI model is not running.")


def model_not_installed() -> ModelError:
    return ModelError(HTTPStatus.SERVICE_UNAVAILABLE, "model_not_installed", "The AI model is not installed.")


def model_timeout() -> ModelError:
    return ModelError(HTTPStatus.GATEWAY_TIMEOUT, "model_timeout", "The AI model did not reply in time.")


def bad_answer() -> ModelError:
    return ModelError(HTTPStatus.BAD_GATEWAY, "model_bad_answer", "The AI model gave no usable reply.")


def call_reset() -> ModelError:
    return ModelError(HTTPStatus.CONFLICT, "call_reset", "This call was reset, so its reply was dropped.")


# Set once nobody wants the answer any more. The loop sets this variable for the length of a model call.
stop_signal: ContextVar[threading.Event | None] = ContextVar("stop_signal", default=None)


def _stopped() -> bool:
    signal = stop_signal.get()
    return signal is not None and signal.is_set()


@dataclass(frozen=True)
class ToolRequest:
    name: str
    args: dict[str, Any] | None  # None: the model sent something that is not an object


@dataclass(frozen=True)
class Answer:
    text: str
    calls: tuple[ToolRequest, ...] = ()
    raw: Any = None  # the calls as the model sent them, if it wants exactly that back later in the turn


class ChatModel(Protocol):
    @property
    def name(self) -> str: ...

    def chat(self, messages: list[Message], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        """One answer within `timeout` seconds. Raises ModelError. May give up early when `stop_signal` is set."""
        ...


# ---------- settings ----------


def is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_base_url(text: str) -> str:
    """The address of the model server without a slash at the end. Raises ConfigError."""
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
    except ValueError as e:
        raise ConfigError("AGENT_LLM_BASE_URL is not a valid address") from e
    if any(c.isspace() or not c.isprintable() or c in "\\?#" for c in text) or not host or port == 0:
        raise ConfigError("AGENT_LLM_BASE_URL is not a valid address")
    if parts.scheme not in ("http", "https"):
        raise ConfigError("AGENT_LLM_BASE_URL must start with http:// or https://")
    if "@" in text:
        raise ConfigError("AGENT_LLM_BASE_URL must not hold a user name or password")
    if parts.scheme == "http" and not is_loopback(host):
        raise ConfigError("AGENT_LLM_BASE_URL must use https:// unless the model runs on this computer")
    return text.rstrip("/")


def check_model_name(text: str) -> str:
    if not _MODEL_NAME.fullmatch(text):
        raise ConfigError("the model name is not valid; it should look like qwen3:1.7b")
    return text


# ---------- reading an answer ----------


def _reject_constant(name: str) -> float:
    raise ValueError(name)


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("number out of range")
    return value


def decode_answer(body: bytes) -> object:
    value = json.loads(body.decode("utf-8"), parse_constant=_reject_constant, parse_float=_finite_float)
    # half a character (a lone surrogate) cannot be sent on as UTF-8: it becomes "?"
    clean: object = json.loads(json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))
    return clean


def _tool_request(call: object) -> ToolRequest:
    function = call.get("function") if isinstance(call, dict) else None
    name = function.get("name") if isinstance(function, dict) else None
    if not isinstance(function, dict) or not isinstance(name, str) or not name.strip():
        raise bad_answer()
    args = function.get("arguments")
    return ToolRequest(name, args if isinstance(args, dict) else None)


def read_answer(status: int, body: bytes) -> Answer:
    """Turn an HTTP reply of `/api/chat` into an Answer. Raises ModelError for anything unusable."""
    if status == HTTPStatus.NOT_FOUND:
        raise model_not_installed()
    if status != HTTPStatus.OK:
        raise bad_answer()
    try:
        reply = decode_answer(body)
    except (ValueError, RecursionError):
        raise bad_answer() from None
    message = reply.get("message") if isinstance(reply, dict) else None
    if not isinstance(message, dict):
        raise bad_answer()
    text = message.get("content")
    calls = message.get("tool_calls")
    if not isinstance(text, str | None) or not isinstance(calls, list | None):
        raise bad_answer()
    return Answer((text or "").strip(), tuple(_tool_request(call) for call in calls or ()))


# ---------- HTTP ----------


class _Limit:
    """What one request may still use: time and bytes."""

    def __init__(self, timeout: float) -> None:
        self.deadline = time.monotonic() + timeout
        self.bytes_read = 0

    def time_left(self) -> float:
        return self.deadline - time.monotonic()

    def time_is_up(self) -> bool:
        return self.time_left() < 0.05  # the clock ticks every 16 ms on Windows


_limit: ContextVar[_Limit] = ContextVar("_limit")


class _LimitedReader(io.RawIOBase):
    def __init__(self, sock: socket.socket) -> None:
        super().__init__()
        self._sock = sock
        self._raw = sock.makefile("rb", buffering=0)  # never read: it keeps the socket open until we close
        self._limit = _limit.get()

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int | None:
        room = memoryview(buffer)[: MAX_ANSWER + 1 - self._limit.bytes_read]
        while True:
            left = self._limit.time_left()
            if left <= 0:
                raise TimeoutError("time is up")
            if _stopped():
                raise OSError("the call was reset")
            self._sock.settimeout(min(left, _STOP_CHECK))
            try:
                count = self._sock.recv_into(room)
                break
            except TimeoutError:
                continue
        self._limit.bytes_read += count
        if self._limit.bytes_read > MAX_ANSWER:
            raise OSError("the answer is too large")
        return count

    def close(self) -> None:
        self._raw.close()
        super().close()


class _LimitedResponse(http.client.HTTPResponse):
    def __init__(self, sock: socket.socket, *args: Any, **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        self.fp.close()  # nothing has been read yet
        self.fp = io.BufferedReader(_LimitedReader(sock))


def _connect_in_time(connection: HTTPConnection, connect: Callable[[], None]) -> None:
    """Run `connect` (name lookup, every address in turn, TLS handshake) but wait only until time is up or the call is
    reset. The helper thread may then live on until the system gives up, at most CONNECT_TIMEOUT per address after the
    name lookup. A connection it still gets is closed; nothing is ever sent on it, because this thread does the sending.
    """
    limit = _limit.get()
    done = threading.Event()
    lock = threading.Lock()
    given_up = False
    errors: list[BaseException] = []

    def work() -> None:
        try:
            connect()
        except BaseException as e:  # noqa: BLE001 - raised again in the waiting thread
            errors.append(e)
        with lock:
            done.set()
            if given_up:
                connection.close()

    threading.Thread(target=work, name="connect", daemon=True).start()
    try:
        while not done.wait(max(0.0, min(limit.time_left(), _STOP_CHECK))):
            if limit.time_left() <= 0:
                raise TimeoutError("time is up")
            if _stopped():
                raise OSError("the call was reset")
    finally:
        with lock:
            given_up = not done.is_set()
    if errors:
        raise errors[0]
    if connection.sock is not None:
        connection.sock.settimeout(max(0.05, limit.time_left()))  # for sending the question


class _Connection(HTTPConnection):
    response_class = _LimitedResponse

    def connect(self) -> None:
        _connect_in_time(self, super().connect)


class _TLSConnection(HTTPSConnection):
    response_class = _LimitedResponse

    def connect(self) -> None:
        _connect_in_time(self, super().connect)


class _Pool(HTTPConnectionPool):
    ConnectionCls = _Connection


class _TLSPool(HTTPSConnectionPool):
    ConnectionCls = _TLSConnection


class _Adapter(HTTPAdapter):
    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any) -> None:
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _Pool, "https": _TLSPool}


class _Session(requests.Session):
    def __init__(self) -> None:
        super().__init__()
        self.trust_env = False  # no proxy, no netrc
        self.mount("http://", _Adapter())
        self.mount("https://", _Adapter())

    def get_redirect_target(self, resp: requests.Response) -> str | None:
        return None  # even with allow_redirects=False requests would read the target


def _check_length(values: list[str]) -> None:
    """Raises ValueError unless Content-Length is absent or one plain number (maybe repeated) within MAX_ANSWER."""
    for value in values:
        plain = value.isascii() and value.isdigit() and len(value) < 10
        if not plain or int(value) > MAX_ANSWER or value != values[0]:
            raise ValueError("unusable Content-Length")


def _post(url: str, body: bytes, timeout: float, headers: dict[str, str]) -> tuple[int, bytes]:
    plain = {"Content-Type": "application/json", "Accept-Encoding": "identity", "Connection": "close"}
    with (
        _Session() as session,
        session.post(
            url,
            data=body,
            headers={**plain, **headers},
            timeout=(min(CONNECT_TIMEOUT, timeout), timeout),
            allow_redirects=False,
            stream=True,
        ) as response,
    ):
        _check_length(response.raw.headers.getlist("Content-Length"))
        # In pieces: asked for everything at once, Python would reserve as much memory as the server announces.
        # `_LimitedReader` stops the loop at MAX_ANSWER.
        pieces = iter(lambda: response.raw.read(16384, decode_content=False), b"")
        return response.status_code, b"".join(pieces)


def post_json(
    url: str, payload: dict[str, Any], timeout: float, headers: dict[str, str] | None = None
) -> tuple[int, bytes]:
    """HTTP status and body of one POST, within `timeout` seconds and MAX_ANSWER bytes. Raises ModelError."""
    limit = _Limit(timeout)
    token = _limit.set(limit)
    try:
        return _post(url, json.dumps(payload, allow_nan=False).encode("ascii"), timeout, headers or {})
    except (OSError, HTTPError, ValueError):  # RequestException is an OSError; ValueError: malformed HTTP
        if _stopped():
            raise call_reset() from None
        if limit.time_is_up():
            raise model_timeout() from None
        raise (bad_answer() if limit.bytes_read else model_unreachable()) from None
    finally:
        _limit.reset(token)


class OllamaModel:
    """A model served by Ollama. A new connection for every call; no retries."""

    def __init__(self, name: str, base_url: str = DEFAULT_BASE_URL) -> None:
        self._name = check_model_name(name)
        self._url = check_base_url(base_url) + "/api/chat"
        host = urlsplit(self._url).hostname or ""
        self.other_host = None if is_loopback(host) else host
        """The other computer that the model runs on; None when it is this one."""

    @property
    def name(self) -> str:
        return self._name

    def chat(self, messages: list[Message], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        payload: dict[str, Any] = {
            "model": self._name,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": KEEP_ALIVE,
            "options": OPTIONS,
        }
        if tools is not None:
            payload["tools"] = tools
        return read_answer(*post_json(self._url, payload, timeout))
