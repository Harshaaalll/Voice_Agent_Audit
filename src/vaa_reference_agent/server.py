"""Reference agent HTTP server (stdlib only, no web framework), for the scripted stub and the bot with a language model.

`AGENT_MODEL` (or `--model`) decides once, at startup: empty = the stub, `gemini:...` = that model at Google (key in
`GEMINI_API_KEY`), otherwise that model through Ollama. The model is told to check a promise
with the caller before saving it, unless `AGENT_CHECK_FIRST=0` (or `--no-check-first`) is given (D-029).
Routes (adapter contract v1): `GET /healthz`, `POST /turn`, `POST /reset`; and `GET /`, a small page for people.
Errors (always a JSON body `{"error": ...}`):
  400 invalid UTF-8/JSON or nesting too deep · 404 unknown route · 405 wrong method (with an `Allow` header;
  HEAD gets the 405 status and headers with no body) · 413 body over MAX_BODY · 422 contract violation, incl.
  non-finite numbers (`Infinity`, `NaN`, `1e309`) anywhere in the body · 500 unexpected error · 403 request from another
  website: a POST whose `Origin` is not this server, or, when bound to loopback, a `Host` that is not loopback.
With a model also `{"error": code, "message": plain text}`: 502 no usable answer · 503 model not running or not
  installed, at Google also: key refused, free limit reached · 504 no answer within `AGENT_TURN_TIMEOUT` ·
  409 the call was reset while this turn ran. It never falls back to the stub's replies.
A client that stalls mid-request is dropped after SOCKET_TIMEOUT seconds.
Binds 127.0.0.1 by default (`AGENT_HOST`); the container image sets AGENT_HOST=0.0.0.0.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import urlsplit

from vaa_reference_agent.contract import RequestError, parse_reset_request, parse_turn_request
from vaa_reference_agent.gemini import KEY_VARIABLE, PREFIX, RECOMMENDED_GEMINI, GeminiModel, is_gemini
from vaa_reference_agent.llm import (
    DEFAULT_BASE_URL,
    ChatModel,
    ConfigError,
    ModelError,
    OllamaModel,
    check_base_url,
    is_loopback,
)
from vaa_reference_agent.loop import DEFAULT_TURN_TIMEOUT, LLMAgent
from vaa_reference_agent.page import CONTENT_SECURITY_POLICY, chat_page, google_chat_page, stub_page
from vaa_reference_agent.prompt import CHECK_FIRST
from vaa_reference_agent.state import DEFAULT_CUSTOMER
from vaa_reference_agent.stub import reply

MAX_BODY = 64 * 1024
SOCKET_TIMEOUT = 10.0
MAX_TURN_TIMEOUT = 600.0
MAX_DISCARD = 1024 * 1024
ROUTES: dict[str, str] = {"/": "GET", "/healthz": "GET", "/turn": "POST", "/reset": "POST"}


class _HTTPError(Exception):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _reject_constant(name: str) -> float:
    raise RequestError(f"non-finite number {name} is not allowed")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise RequestError(f"number {text[:20]} is out of range")
    return value


def decode_body(raw: bytes) -> object:
    """Decode a request body. Raises _HTTPError(400) for bad UTF-8/JSON or deep nesting, RequestError (422) for
    non-finite numbers."""
    try:
        text = raw.decode("utf-8")
        body: object = json.loads(text, parse_constant=_reject_constant, parse_float=_finite_float)
    except RequestError:
        raise
    except ValueError as e:  # bad UTF-8, bad JSON, or an integer over Python's 4300-digit limit
        raise _HTTPError(HTTPStatus.BAD_REQUEST, "body is not valid UTF-8 JSON") from e
    except RecursionError as e:
        raise _HTTPError(HTTPStatus.BAD_REQUEST, "JSON is nested too deeply") from e
    return body


def _authority(netloc: str, scheme: str) -> tuple[str, int] | None:
    """Host and port of a `Host` header or of the address in an `Origin` header; None if it is not a plain address."""
    if "@" in netloc:
        return None
    try:
        parts = urlsplit(f"//{netloc}")
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host or parts.netloc != netloc:
        return None
    return host, port or (443 if scheme == "https" else 80)


class _Handler(BaseHTTPRequestHandler):
    server_version = "vaa-reference-agent/0.2"
    sys_version = ""
    timeout = SOCKET_TIMEOUT  # per-connection socket timeout: partial bodies are dropped

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        """Quiet by default: request bodies may hold synthetic PII-like text; only the request line is logged."""
        if os.environ.get("AGENT_LOG") == "1":
            super().log_message(format, *args)

    def _agent(self) -> LLMAgent | None:
        return cast(_Server, self.server).agent

    def _check_browser(self) -> None:
        """Refuse what only a browser on another website would send: a foreign `Origin` on a POST, or a `Host` name
        that was pointed at this computer (DNS rebinding). Raises _HTTPError(403)."""
        hosts = self.headers.get_all("Host") or []
        host = _authority(hosts[0].strip(), "http") if len(hosts) == 1 else None
        bound = cast(str, cast(_Server, self.server).server_address[0])
        if hosts and is_loopback(bound) and (host is None or not is_loopback(host[0])):
            raise _HTTPError(HTTPStatus.FORBIDDEN, "this address is not allowed")
        if self.command != "POST":
            return
        for origin in self.headers.get_all("Origin") or []:
            scheme, _, netloc = origin.strip().partition("://")
            own = _authority(hosts[0].strip(), scheme) if len(hosts) == 1 else None
            if scheme not in ("http", "https") or own is None or _authority(netloc, scheme) != own:
                raise _HTTPError(HTTPStatus.FORBIDDEN, "requests from other websites are not allowed")

    def _send_page(self, page: str) -> None:
        data = page.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send(self, status: HTTPStatus, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        try:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except ValueError:  # never emit NaN/Infinity: that is not JSON
            status, data = HTTPStatus.INTERNAL_SERVER_ERROR, b'{"error": "reply was not serialisable"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _path(self) -> str:
        return self.path.split("?", 1)[0]

    def _body(self) -> object:
        """The decoded body. It is read before the browser check, so that a refused client still gets its answer."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._discard_body()
            raise _HTTPError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"body must be 0..{MAX_BODY} bytes")
        raw = self.rfile.read(length)
        self._check_browser()
        return decode_body(raw)

    def _discard_body(self) -> None:
        """Read a body nobody needs: closing with unread data makes Windows drop the answer on its way to the client."""
        length = self.headers.get("Content-Length") or "0"
        del self.headers["Content-Length"]  # a second call must not wait for more
        left = int(length) if length.isascii() and length.isdigit() and len(length) < 10 else 0
        while 0 < left <= MAX_DISCARD:
            read = len(self.rfile.read(min(left, 65536)))
            left = left - read if read else 0

    def _wrong_method(self) -> None:
        self._discard_body()
        allowed = ROUTES.get(self._path())
        if allowed is None:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
        else:
            self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"}, {"Allow": allowed})

    def do_GET(self) -> None:
        path, agent = self._path(), self._agent()
        try:
            self._check_browser()
        except _HTTPError as e:
            self._send(e.status, {"error": e.message})
            return
        if path == "/":
            page = stub_page()
            if agent is not None:
                name = agent.model.name
                show = google_chat_page if is_gemini(name) else chat_page
                page = show(
                    name.removeprefix(PREFIX), DEFAULT_CUSTOMER.customer_name, agent.turn_timeout, agent.check_first
                )
            self._send_page(page)
        elif path == "/healthz" and agent is None:
            self._send(HTTPStatus.OK, {"status": "ok", "agent": "stub"})
        elif path == "/healthz" and agent is not None:
            health = {"status": "ok", "agent": "llm", "model": agent.model.name}
            if agent.check_first:
                health["instructions"] = "check-first"
            self._send(HTTPStatus.OK, health)
        else:
            self._wrong_method()

    def do_POST(self) -> None:
        path, agent = self._path(), self._agent()
        start = time.perf_counter()
        try:
            if path == "/turn":
                request = parse_turn_request(self._body())
                out = reply(request) if agent is None else agent.turn(request)
                out["latency_ms"] = round((time.perf_counter() - start) * 1000, 3)
                self._send(HTTPStatus.OK, out)
            elif path == "/reset":
                conversation_id = parse_reset_request(self._body())
                if agent is not None:  # the stub keeps no per-conversation state
                    agent.reset(conversation_id)
                self._send(HTTPStatus.OK, {"ok": True})
            else:
                self._discard_body()
                self._check_browser()
                self._wrong_method()
        except _HTTPError as e:
            self._send(e.status, {"error": e.message})
        except ModelError as e:
            self._send(e.status, {"error": e.code, "message": e.message})
        except RequestError as e:
            self._send(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(e)})
        except OSError:
            raise  # socket timeout / reset: the stdlib handler drops the connection, nothing to answer
        except Exception:  # noqa: BLE001 - last resort: always answer, never drop the connection
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"})

    do_HEAD = _wrong_method
    do_PUT = _wrong_method
    do_DELETE = _wrong_method
    do_PATCH = _wrong_method
    do_OPTIONS = _wrong_method


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # listen backlog (stdlib default is 5)
    agent: LLMAgent | None = None

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A client that left early (New call on the page does that) is normal: no stack trace for it."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


def make_server(host: str = "127.0.0.1", port: int = 8080, agent: LLMAgent | None = None) -> ThreadingHTTPServer:
    """Create (not start) the server. Port 0 picks a free port: read it from `server.server_address`.

    Without `agent` the scripted stub answers.
    """
    server = _Server((host, port), _Handler)
    server.agent = agent
    return server


def _turn_timeout(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError:
        seconds = 0.0
    if not 1 <= seconds <= MAX_TURN_TIMEOUT:  # also refuses NaN
        raise ConfigError(f"AGENT_TURN_TIMEOUT must be a number of seconds from 1 to {MAX_TURN_TIMEOUT:g}")
    return seconds


def _check_first_from_env() -> bool | None:
    """None when it is not set."""
    text = os.environ.get("AGENT_CHECK_FIRST", "").strip()
    if text not in ("", "0", "1"):  # a wrong value must not quietly start the other version
        raise ConfigError("AGENT_CHECK_FIRST must be 1 (on) or 0 (off)")
    return text == "1" if text else None


def agent_from_env(model: str, check_first: bool | None = None) -> LLMAgent | None:
    """The bot for this model name, or None (= the stub) when it is empty. Raises ConfigError for unusable settings.

    `check_first` is the command line's choice, None when it made none; then the environment decides.
    """
    name = model.strip()
    from_env = _check_first_from_env()  # a wrong value is refused even when the command line decides
    if check_first is None:
        check_first = from_env
    if not name:
        if check_first:
            raise ConfigError(
                "--check-first and AGENT_CHECK_FIRST=1 need a language model: add --model NAME or set AGENT_MODEL. "
                "The scripted bot has no instructions to change"
            )
        return None
    client: ChatModel
    if is_gemini(name):
        client = GeminiModel.from_env(name)
    else:
        client = OllamaModel(name, check_base_url(os.environ.get("AGENT_LLM_BASE_URL") or DEFAULT_BASE_URL))
    timeout = _turn_timeout(os.environ.get("AGENT_TURN_TIMEOUT") or str(DEFAULT_TURN_TIMEOUT))
    return LLMAgent(client, timeout, check_first=CHECK_FIRST if check_first is None else check_first)


def main(argv: Sequence[str] = ()) -> None:
    """Run the server until Ctrl+C. `argv` is the command line without the program name."""
    parser = argparse.ArgumentParser(
        prog="python -m vaa_reference_agent",
        description="A practice bot for a fictional lender, to test with `vaa check-agent`. Open its address in a "
        "browser to talk to it.",
        epilog="Environment: AGENT_HOST (127.0.0.1), AGENT_PORT (8080), AGENT_MODEL (empty), AGENT_LLM_BASE_URL "
        f"({DEFAULT_BASE_URL}), AGENT_TURN_TIMEOUT ({DEFAULT_TURN_TIMEOUT:g} seconds), AGENT_LOG=1 to log requests, "
        "AGENT_CHECK_FIRST=1 for --check-first or 0 for --no-check-first, "
        f"{KEY_VARIABLE} for a {PREFIX} model.",
    )
    parser.add_argument(
        "--model",
        metavar="NAME",
        default=os.environ.get("AGENT_MODEL", ""),
        help="Ollama model to use, for example qwen3:1.7b, or a model at Google, for example "
        f"{RECOMMENDED_GEMINI} (what callers say is then sent to Google). Same as AGENT_MODEL. Without it, the "
        "scripted bot answers.",
    )
    parser.add_argument(
        "--check-first",
        action=argparse.BooleanOptionalAction,
        help="tell the model to say the amount and the date and ask if that is right before it saves a promise, or "
        "not. On by default with a model. Same as AGENT_CHECK_FIRST=1 or 0.",
    )
    options = parser.parse_args(argv)
    try:
        agent = agent_from_env(options.model, options.check_first)
    except ConfigError as e:
        parser.error(str(e))
    host = os.environ.get("AGENT_HOST", "127.0.0.1")
    port = int(os.environ.get("AGENT_PORT", "8080"))
    # two arguments for the stub: existing callers replace make_server with a function of (host, port)
    server = make_server(host, port) if agent is None else make_server(host, port, agent)
    kind = "STUB" if agent is None else f"with {agent.model.name}"
    if agent is not None and agent.check_first:
        kind += " (told to check the amount and the date before saving a promise)"
    print(f"vaa reference agent {kind} listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
