"""STUB reference agent HTTP server (stdlib only, no web framework).

Routes (adapter contract v1): `GET /healthz`, `POST /turn`, `POST /reset`.
Errors (always a JSON body `{"error": ...}`):
  400 invalid UTF-8/JSON or nesting too deep · 404 unknown route · 405 wrong method (with an `Allow` header;
  HEAD gets the 405 status and headers with no body) · 413 body over MAX_BODY · 422 contract violation, incl.
  non-finite numbers (`Infinity`, `NaN`, `1e309`) anywhere in the body · 500 unexpected error.
A client that stalls mid-request is dropped after SOCKET_TIMEOUT seconds.
Binds 127.0.0.1 by default (`AGENT_HOST`); the container image sets AGENT_HOST=0.0.0.0.
"""

from __future__ import annotations

import json
import math
import os
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from vaa_reference_agent.stub import RequestError, parse_reset_request, parse_turn_request, reply

MAX_BODY = 64 * 1024
SOCKET_TIMEOUT = 10.0
ROUTES: dict[str, str] = {"/healthz": "GET", "/turn": "POST", "/reset": "POST"}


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


class _Handler(BaseHTTPRequestHandler):
    server_version = "vaa-agent-stub/0.1"
    sys_version = ""
    timeout = SOCKET_TIMEOUT  # per-connection socket timeout: partial bodies are dropped

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        """Quiet by default: request bodies may hold synthetic PII-like text; only the request line is logged."""
        if os.environ.get("AGENT_LOG") == "1":
            super().log_message(format, *args)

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
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            raise _HTTPError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"body must be 0..{MAX_BODY} bytes")
        return decode_body(self.rfile.read(length))

    def _wrong_method(self) -> None:
        allowed = ROUTES.get(self._path())
        if allowed is None:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
        else:
            self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"}, {"Allow": allowed})

    def do_GET(self) -> None:
        if self._path() == "/healthz":
            self._send(HTTPStatus.OK, {"status": "ok", "agent": "stub"})
        else:
            self._wrong_method()

    def do_POST(self) -> None:
        path = self._path()
        start = time.perf_counter()
        try:
            if path == "/turn":
                out = reply(parse_turn_request(self._body()))
                out["latency_ms"] = round((time.perf_counter() - start) * 1000, 3)
                self._send(HTTPStatus.OK, out)
            elif path == "/reset":
                parse_reset_request(self._body())  # the stub keeps no per-conversation state
                self._send(HTTPStatus.OK, {"ok": True})
            else:
                self._wrong_method()
        except _HTTPError as e:
            self._send(e.status, {"error": e.message})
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


def make_server(host: str = "127.0.0.1", port: int = 8080) -> ThreadingHTTPServer:
    """Create (not start) the server. Port 0 picks a free port: read it from `server.server_address`."""
    return _Server((host, port), _Handler)


def main() -> None:
    host = os.environ.get("AGENT_HOST", "127.0.0.1")
    port = int(os.environ.get("AGENT_PORT", "8080"))
    server = make_server(host, port)
    print(f"vaa reference agent STUB listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
