"""The unit suite must be offline, and committed cassettes must carry no secrets."""

import re
import socket
from pathlib import Path

import pytest
import requests

pytestmark = pytest.mark.unit

CASSETTES = Path(__file__).resolve().parents[1] / "cassettes"

SECRETISH = re.compile(r"(x-goog-api-key|authorization|x-api-key|[?&]key=|AIza[0-9A-Za-z_\-]{20,})", re.I)


def test_raw_socket_is_blocked():
    with pytest.raises(RuntimeError, match="network access is blocked"):
        socket.create_connection(("example.com", 80), timeout=1)


def test_http_client_is_blocked():
    with pytest.raises(RuntimeError, match="network access is blocked"):
        requests.get("http://example.com", timeout=1)


def test_cassettes_have_no_secrets():
    files = list(CASSETTES.glob("*.yaml"))
    assert files, "expected at least one cassette"
    for p in files:
        text = p.read_text(encoding="utf-8")
        assert not SECRETISH.search(text), f"possible secret in {p.name}"


def _blocked_at_import() -> bool:
    try:
        socket.gethostbyname("example.com")
    except RuntimeError:
        return True
    return False


BLOCKED_AT_IMPORT = _blocked_at_import()


def test_guard_active_at_import_time():
    assert BLOCKED_AT_IMPORT


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("127.0.0.1", True),
        ("127.5.6.7", True),
        ("::1", True),
        ("[::1]", True),
        ("localhost", True),
        (b"localhost", True),
        (None, True),
        ("192.0.2.1", False),
        ("example.com", False),
        ("::ffff:8.8.8.8", False),
        (12345, False),
    ],
)
def test_is_loopback(host, ok):
    from conftest import is_loopback

    assert is_loopback(host) is ok
