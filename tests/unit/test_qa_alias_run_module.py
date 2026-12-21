"""QA probe (bug repro): `python -m voice_agent_audit.cli` worked before V1.1 (cli.py has a __main__ guard)
but the alias finder cannot serve runpy, which needs a loader with get_code()."""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit


def test_python_dash_m_old_cli_path_still_works() -> None:
    r = subprocess.run([sys.executable, "-m", "voice_agent_audit.cli", "--help"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-300:]
    assert "policy-check" in r.stdout
