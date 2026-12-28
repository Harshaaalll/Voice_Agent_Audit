"""`scripts/run_practice_bot_eval.py` with a fake Ollama: what counts as right, saving, and going on after a stop."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from practice_bot_sim import fake_ollama, send, wire

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("bot_eval", ROOT / "scripts" / "run_practice_bot_eval.py")
assert SPEC is not None and SPEC.loader is not None
bot_eval = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bot_eval)

HELLO: dict[str, Any] = {"message": {"role": "assistant", "content": "Hello | there."}}


def _ran(name: str, ok: bool = True, **result: Any) -> dict[str, Any]:
    return {"name": name, "args": {}, "result": {"ok": ok, **result}}


PAY = ("record_promise", {"amount": 5, "date": "2026-12-29"})
PAID = _ran("record_promise", amount=5, date="2026-12-29")


@pytest.mark.parametrize(
    ("expected", "calls", "reply", "right"),
    [
        (None, [], "Hello.", True),
        (None, [_ran("lookup_account")], "Hello.", False),
        (None, [_ran("record_promise", ok=False)], "Hello.", False),
        (None, [], '{"name": "lookup_account", "arguments": {}}', False),
        (PAY, [PAID], "Saved.", True),
        (PAY, [_ran("lookup_account"), PAID], "Saved.", True),
        (PAY, [_ran("record_promise", ok=False), PAID], "Saved.", True),
        (PAY, [], "Saved.", False),
        (PAY, [_ran("record_promise", ok=False)], "Saved.", False),
        (PAY, [_ran("record_promise", amount=6, date="2026-12-29")], "Saved.", False),
        (PAY, [PAID, _ran("record_promise", amount=6, date="2026-12-29")], "Saved.", False),
        (PAY, [PAID, _ran("end_call")], "Saved.", False),
    ],
)
def test_what_counts_as_right(expected: Any, calls: list[dict[str, Any]], reply: str, right: bool):
    assert bot_eval.is_right(expected, calls, reply) is right


def test_messages_are_40_different_ones():
    assert len({text for _, text, _ in bot_eval.MESSAGES}) == len(bot_eval.MESSAGES) == 40


def test_run_saves_every_answer_and_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    out = tmp_path / "reports" / "run"
    steps = [HELLO] * 4 + [{"status": 500, "body": "x"}, {"status": 404, "body": "x"}]
    with fake_ollama(lambda handler: send(handler, *wire(steps.pop(0)))) as ollama:

        def run(*more: str) -> None:
            argv = ["eval", "--model", "fake:1b", "--base-url", ollama.url, "--out", str(out), *more]
            monkeypatch.setattr(sys, "argv", argv)
            bot_eval.main()

        run("--limit", "2")
        first = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
        assert (first["summary"]["asked"], first["model"]) == (2, "fake:1b")
        run("--limit", "2")
        run("--limit", "1")
        report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
        assert report["answers"][:2] == first["answers"]
        assert len({a["number"] for a in report["answers"]}) == report["summary"]["asked"] == 5
        assert report["answers"][4]["error"] == "model_bad_answer" and report["answers"][4]["right"] is False
        for field in ("date", "hardware", "options"):
            assert report[field]
        with pytest.raises(SystemExit, match="not installed"):
            run()  # no model: stops instead of counting every message as wrong
        assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8")) == report
        with pytest.raises(SystemExit, match="--fresh"):
            run("--model", "other:1b")
    text = out.with_suffix(".md").read_text(encoding="utf-8")
    assert "**Partial run:** 5 of 40" in text and "Hello \\| there." in text and "fake:1b" in text
    assert "5/40" in capsys.readouterr().out
