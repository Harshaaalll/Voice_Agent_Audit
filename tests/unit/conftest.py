"""Unit-suite fixtures: every test here runs offline.

Network guard (a `sys.addaudithook` hook, so it sees C-level socket calls too, including raw `_socket`):
- blocked: TCP/UDP `connect`/`connect_ex`, `sendto`/`sendmsg`, and name lookups (`getaddrinfo`,
  `gethostbyname[_ex]`, `gethostbyaddr`, `getnameinfo`) for any host that is not loopback;
- allowed: loopback (127.0.0.0/8, ::1, localhost) and AF_UNIX paths, so asyncio's self-pipe on Windows and
  in-process servers (FastAPI TestClient) still work;
- NOT covered: child processes (curl, git, another python) - audit hooks are per process.
The guard switches on when this conftest is imported (so test-module import time is covered) and stays on
for each unit test; it is switched off after collection for tests outside tests/unit.
Set UNIT_ALLOW_NETWORK=1 to disable it (only for re-recording cassettes: `python scripts/dev.py rerecord`).

`vcr_cassette(name)` replays a cassette from tests/cassettes/. Default record mode is "none" (replay only);
VCR_RECORD_MODE overrides it. Secrets are filtered from headers and query strings before anything is written.
"""

from __future__ import annotations

import gc
import ipaddress
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import vcr

CASSETTES = Path(__file__).resolve().parents[1] / "cassettes"
SECRET_HEADERS = ["authorization", "x-goog-api-key", "x-api-key", "api-key", "cookie", "set-cookie"]
SECRET_PARAMS = ["key", "api_key", "apikey", "token", "access_token"]
ALLOW_ENV = "UNIT_ALLOW_NETWORK"


class NetworkBlocked(RuntimeError):
    """Raised when a unit test tries to reach a non-loopback host."""


_state = {"active": os.environ.get(ALLOW_ENV) != "1"}
_ADDR_EVENTS = {"socket.connect": 1, "socket.sendto": 1, "socket.sendmsg": 1}  # event -> index of address arg
_NAME_EVENTS = {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}


def is_loopback(host: object) -> bool:
    if host is None:
        return True  # getaddrinfo(None, port) = local wildcard
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    h = host.strip("[]").split("%")[0].lower()
    if h in {"localhost", "localhost.localdomain", ""}:
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _target(event: str, args: tuple[Any, ...]) -> object:
    if event in _ADDR_EVENTS:
        addr = args[_ADDR_EVENTS[event]] if len(args) > _ADDR_EVENTS[event] else None
        if event == "socket.sendmsg" and addr is None:
            return "127.0.0.1"  # sendmsg on a connected socket: the connect was already checked
        if isinstance(addr, (str, bytes)):  # AF_UNIX path
            return "localhost"
        return addr[0] if isinstance(addr, tuple) and addr else addr
    if event == "socket.getnameinfo":
        sockaddr = args[0] if args else None
        return sockaddr[0] if isinstance(sockaddr, tuple) and sockaddr else sockaddr
    return args[0] if args else None


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if not _state["active"] or not event.startswith("socket."):
        return
    if event in _ADDR_EVENTS or event in _NAME_EVENTS or event == "socket.getnameinfo":
        host = _target(event, args)
        if event == "socket.sendto" and host is None:
            return
        if not is_loopback(host):
            raise NetworkBlocked(f"network access is blocked in tests/unit ({event} to {host!r}); use a vcrpy cassette")


sys.addaudithook(_audit)  # audit hooks cannot be removed; `_state` turns this one on and off


def pytest_collection_finish(session: pytest.Session) -> None:
    _state["active"] = False  # other test folders (legacy) run unguarded
    gc.freeze()  # datasets and modules stay until the end: no garbage collection has to walk through them again


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    _state["active"] = os.environ.get(ALLOW_ENV) != "1"


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item: pytest.Item) -> None:
    _state["active"] = False


def _scrub_response(response: dict[str, Any]) -> dict[str, Any]:
    headers = response.get("headers", {})
    for h in list(headers):
        if h.lower() in SECRET_HEADERS:
            del headers[h]
    return response


@pytest.fixture
def vcr_cassette() -> Callable[..., Any]:
    my_vcr = vcr.VCR(
        cassette_library_dir=str(CASSETTES),
        record_mode=os.environ.get("VCR_RECORD_MODE", "none"),
        filter_headers=SECRET_HEADERS,
        filter_query_parameters=SECRET_PARAMS,
        filter_post_data_parameters=SECRET_PARAMS,
        before_record_response=_scrub_response,
        match_on=["method", "scheme", "host", "path"],
        decode_compressed_response=True,
    )
    use: Callable[..., Any] = my_vcr.use_cassette
    return use
