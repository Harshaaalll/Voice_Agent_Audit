"""QA probes (from the independent tester, revise round 1): ways a unit test could open a connection despite
the offline guard. The original probes documented gaps; they are inverted here to assert each gap is closed.
Loopback stays allowed (no external traffic): listeners are started inside the test.
"""

from __future__ import annotations

import _socket
import asyncio
import socket
import sys

import pytest

pytestmark = pytest.mark.unit

EXTERNAL = ("192.0.2.1", 80)  # TEST-NET-1 (RFC 5737): never routable, so a leak could not reach anyone


def _listener() -> tuple[_socket.socket, int]:
    srv = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port: int = srv.getsockname()[1]
    return srv, port


def test_raw__socket_module_is_guarded() -> None:
    c = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network access is blocked"):
            c.connect(EXTERNAL)
        with pytest.raises(RuntimeError, match="network access is blocked"):
            c.connect_ex(EXTERNAL)
    finally:
        c.close()


def test_raw__socket_loopback_still_allowed() -> None:
    srv, port = _listener()
    c = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    c.connect(("127.0.0.1", port))
    c.close()
    srv.close()


def test_udp_sendto_external_is_blocked() -> None:
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with pytest.raises(RuntimeError, match="network access is blocked"):
            tx.sendto(b"x", ("192.0.2.1", 53))  # e.g. a hand-rolled DNS query
    finally:
        tx.close()


def test_udp_sendto_loopback_allowed() -> None:
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    tx.sendto(b"x", rx.getsockname())
    assert rx.recv(1) == b"x"
    tx.close()
    rx.close()


@pytest.mark.parametrize(
    "lookup",
    [
        lambda: socket.gethostbyname("example.com"),
        lambda: socket.gethostbyname_ex("example.com"),
        lambda: socket.getaddrinfo("example.com", 443),
        lambda: socket.gethostbyaddr("192.0.2.1"),
    ],
    ids=["gethostbyname", "gethostbyname_ex", "getaddrinfo", "gethostbyaddr"],
)
def test_dns_lookups_are_blocked(lookup) -> None:
    with pytest.raises(RuntimeError, match="network access is blocked"):
        lookup()


def test_loopback_name_lookup_allowed() -> None:
    assert socket.gethostbyname("127.0.0.1") == "127.0.0.1"


def test_offline_asyncio_runs() -> None:
    """Regression for B1: on Windows the event loop's self-pipe is a loopback socketpair() (connect)."""
    asyncio.run(asyncio.sleep(0))


def test_in_process_fastapi_testclient_runs() -> None:
    """Regression for B1: an in-process TestClient (no network) works under the guard."""
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    app = fastapi.FastAPI()

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"ok": "yes"}

    assert TestClient(app).get("/ping").json() == {"ok": "yes"}


@pytest.mark.skipif(sys.platform != "win32", reason="socketpair() uses a loopback connect only on Windows")
def test_socketpair_works_on_windows() -> None:
    a, b = socket.socketpair()
    a.sendall(b"y")
    assert b.recv(1) == b"y"
    a.close()
    b.close()
