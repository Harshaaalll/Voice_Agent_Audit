"""vaa.cli delegates to the legacy CLI; the old import name is an alias of vaa_legacy."""

import importlib

import pytest

pytestmark = pytest.mark.unit


def test_vaa_cli_delegates_to_legacy(monkeypatch):
    from vaa import cli
    from vaa_legacy import cli as legacy_cli

    seen: list[object] = []

    def fake_main(argv: object = None) -> int:
        seen.append(argv)
        return 0

    monkeypatch.setattr(legacy_cli, "main", fake_main)
    assert cli.main(["gen", "--n", "1"]) == 0
    assert seen == [["gen", "--n", "1"]]


def test_old_import_name_is_same_module():
    old = importlib.import_module("voice_agent_audit.checks")
    new = importlib.import_module("vaa_legacy.checks")
    assert old is new


def test_legacy_reexports_ported_code():
    from vaa.judges import calibration
    from vaa.models import backends
    from vaa_legacy import llm, stats

    assert stats.cohen_kappa is calibration.cohen_kappa
    assert llm.GeminiBackend is backends.GeminiBackend
