"""`python -m vaa_reference_agent` as a real process, its AGENT_HOST/AGENT_PORT env vars, and runtime isolation."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.request
from typing import Any

import pytest

from vaa_reference_agent import server as srv

pytestmark = pytest.mark.unit


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_run_as_module_listens_on_env_host_and_port():
    port = _free_port()
    env = {**os.environ, "AGENT_HOST": "127.0.0.1", "AGENT_PORT": str(port)}
    proc = subprocess.Popen([sys.executable, "-m", "vaa_reference_agent"], env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout is not None
        # printed after bind + listen, so no polling is needed; EOF ("") if the process died
        assert f"http://127.0.0.1:{port}" in proc.stdout.readline()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert json.load(r) == {"status": "ok", "agent": "stub"}
    finally:
        proc.kill()
        proc.communicate()


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, ("127.0.0.1", 8080)),
        ({"AGENT_HOST": "0.0.0.0"}, ("0.0.0.0", 8080)),
        ({"AGENT_PORT": "9123"}, ("127.0.0.1", 9123)),
    ],
)
def test_main_env_defaults(monkeypatch: pytest.MonkeyPatch, env: dict[str, str], expected: tuple[str, int]):
    class FakeServer:
        closed = False

        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            self.closed = True

    fake = FakeServer()
    bound: list[tuple[str, int]] = []

    def fake_make_server(host: str, port: int) -> Any:
        bound.append((host, port))
        return fake

    for name in ("AGENT_HOST", "AGENT_PORT"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(srv, "make_server", fake_make_server)
    srv.main()  # Ctrl+C ends it cleanly
    assert bound == [expected]
    assert fake.closed


@pytest.mark.parametrize("bad", ["", "abc"])
def test_main_rejects_non_numeric_port(monkeypatch: pytest.MonkeyPatch, bad: str):
    def must_not_bind(host: str, port: int) -> Any:
        raise AssertionError("bound despite a bad port")

    monkeypatch.setattr(srv, "make_server", must_not_bind)
    monkeypatch.setenv("AGENT_PORT", bad)
    with pytest.raises(ValueError, match="invalid literal"):
        srv.main()


@pytest.mark.parametrize(
    ("load", "forbidden"),
    [("vaa_reference_agent.server", "vaa"), ("vaa.cli", "vaa_reference_agent")],
)
def test_importing_one_package_does_not_load_the_other(load: str, forbidden: str):
    """Runtime side of the boundary: also sees transitive and dynamic imports, which the source scan cannot."""
    code = f"import sys, {load}; print([m for m in sys.modules if m.split('.')[0] == {forbidden!r}])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert (out.returncode, out.stdout.strip()) == (0, "[]"), out.stderr
