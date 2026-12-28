"""`scripts/run_practice_bot_eval.py` with a fake Ollama: what counts as right, saving, and going on after a stop."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from practice_bot_sim import fake_ollama, gemini_wire, send, wire

from vaa_reference_agent import gemini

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


def test_the_saved_qwen_report_is_still_ours():
    out = ROOT / "reports" / "practice_bot_eval"
    report = bot_eval.load(out, "qwen3:1.7b", False)  # exits if the prompt, tools, messages or options changed
    assert bot_eval.markdown(report) == out.with_suffix(".md").read_text(encoding="utf-8")


KEY = "test-key-hunter2-not-real"


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """Runs the script against a fake Google, with its reports in tmp_path. Returns (run, steps, pauses)."""
    steps: list[dict[str, Any]] = []
    pauses: list[float] = []
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setattr(bot_eval, "ROOT", tmp_path)

    def run(*more: str) -> None:
        monkeypatch.setattr(sys, "argv", ["eval", "--model", "gemini:gemini-3.5-flash-lite", *more])
        with monkeypatch.context() as patch:
            patch.setattr(bot_eval.time, "sleep", pauses.append)
            bot_eval.main()

    with fake_ollama(lambda handler: send(handler, *gemini_wire(steps.pop(0)))) as server:
        monkeypatch.setattr(gemini, "API_URL", server.url)
        yield run, steps, pauses


def test_gemini_stops_at_the_free_limit_and_goes_on_later(
    google: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    run, steps, pauses = google
    quota = {"status": 429, "body": KEY}
    out = tmp_path / "reports" / "practice_bot_eval_gemini"

    steps[:] = [quota]
    with pytest.raises(SystemExit, match="free limit is reached"):
        run()
    assert not out.with_suffix(".json").exists() and pauses == []

    steps[:] = [HELLO, HELLO, quota, HELLO]
    with pytest.raises(SystemExit, match=r"(?s)free limit is reached.*2 of 40 answers are saved.*same command") as why:
        run()
    assert len(steps) == 1  # it stopped at once
    assert pauses == [6, 6]
    saved = out.with_suffix(".json").read_text(encoding="utf-8")
    first = json.loads(saved)
    assert first["summary"]["asked"] == 2 and first["summary"]["no_reply"] == 0

    pauses.clear()
    steps[:] = [HELLO] * 38
    run("--pause", "0.5")
    report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert report["answers"][:2] == first["answers"] and report["summary"]["asked"] == 40
    assert pauses == [0.5] * 37
    assert report["options"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    assert "hardware" not in report and "system" not in report

    text = out.with_suffix(".md").read_text(encoding="utf-8")
    assert "Runs at Google." in text and "gemini:gemini-3.5-flash-lite" in text
    assert "local" not in text + report["what"] and "GB RAM" not in text
    assert [p.name for p in sorted(out.parent.iterdir())] == [out.name + ".json", out.name + ".md"]
    shown = "".join(capsys.readouterr()) + str(why.value) + saved + json.dumps(report) + text
    assert "hunter2" not in shown and "llama" not in shown.lower()


@pytest.mark.parametrize("more", [["--pause", "-1"], ["--pause", "nan"], ["--base-url", "http://127.0.0.1:1"]])
def test_gemini_refuses_wrong_options(google: Any, more: list[str]):
    with pytest.raises(SystemExit) as caught:
        google[0](*more)
    assert caught.value.code == 2


def test_gemini_needs_a_key(google: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(SystemExit) as caught:
        google[0]()
    assert caught.value.code == 2 and "GEMINI_API_KEY is missing" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("status", "body", "advice"),
    [
        (500, "x", "same command again later"),
        (502, "x", "same command again later"),
        (503, "x", "same command again later"),
        (504, "x", "same command again later"),
        (400, "API_KEY_INVALID", "Put a key that works in GEMINI_API_KEY"),
        (401, "x", "Put a key that works in GEMINI_API_KEY"),
        (403, "x", "Put a key that works in GEMINI_API_KEY"),
        (404, "x", "Check the name after --model"),
    ],
)
def test_gemini_stops_when_google_is_the_problem(google: Any, tmp_path: Path, status: int, body: str, advice: str):
    run, steps, _ = google
    steps[:] = [HELLO, {"status": status, "body": body}, HELLO]
    with pytest.raises(SystemExit) as caught:
        run()
    said = str(caught.value)
    assert advice in said and "1 of 40 answers are saved" in said and len(steps) == 1
    assert ("later" in said) == (status >= 500)
    run("--limit", "1")
    report = json.loads((tmp_path / "reports" / "practice_bot_eval_gemini.json").read_text(encoding="utf-8"))
    assert report["summary"]["asked"] == 2 and report["summary"]["no_reply"] == 0


def test_gemini_goes_on_after_an_unusable_answer(google: Any):
    run, steps, _ = google
    steps[:] = [{"status": 200, "body": "{}"}, {"status": 400, "body": "x"}, HELLO]
    run("--limit", "3")
    assert steps == []


@pytest.mark.parametrize("name", ["gemini-3.5-lite", "v1.2.run", "plain", "plain.json", "plain.md"])
def test_the_whole_name_of_out_is_kept(google: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str):
    run, steps, _ = google
    steps[:] = [HELLO, HELLO]
    out = tmp_path / "x" / name
    run("--limit", "1", "--out", str(out))
    run("--limit", "1", "--out", str(out))
    kept = name.removesuffix(".json").removesuffix(".md")
    assert [p.name for p in sorted(out.parent.iterdir())] == [kept + ".json", kept + ".md"]
    assert f"{kept}.json" in capsys.readouterr().out


@pytest.mark.parametrize(
    "text",
    [
        '{"model": "gemini:gem',
        "",
        "[]",
        "null",
        "{}",
        '{"model": "gemini:gemini-3.5-flash-lite", "fingerprint": "b9225e9f81a51861"}',
        '{"model": "gemini:gemini-3.5-flash-lite", "fingerprint": "b9225e9f81a51861", "date": "", "answers": [{}]}',
        "[" * 100_000,
        "\udcff",
    ],
    ids=["cut", "empty", "list", "null", "no_model", "no_answers", "bad_answer", "deep", "not_utf8"],
)
@pytest.mark.parametrize("more", [[], ["--fresh"]], ids=["", "fresh"])
def test_a_damaged_report_is_left_alone(google: Any, tmp_path: Path, text: str, more: list[str]):
    path = tmp_path / "run.json"
    path.write_bytes(data := text.encode("utf-8", "surrogateescape"))
    with pytest.raises(SystemExit) as caught:
        google[0]("--out", str(tmp_path / "run"), *more)
    said = str(caught.value)
    assert "run.json" in said and "damaged" in said and "another --out" in said and "\n" not in said
    assert path.read_bytes() == data and [p.name for p in tmp_path.iterdir()] == ["run.json"]


def test_fresh_replaces_only_a_report_of_the_same_model(google: Any, tmp_path: Path):
    run, steps, _ = google
    out = tmp_path / "run"
    for suffix in (".json", ".md"):
        saved = (ROOT / "reports" / "practice_bot_eval").with_suffix(suffix).read_bytes()
        out.with_suffix(suffix).write_bytes(saved)
    for more in ([], ["--fresh"]):
        with pytest.raises(SystemExit, match=r"another model \(qwen3:1\.7b\).*another --out"):
            run("--out", str(out), *more)
    assert out.with_suffix(".md").read_bytes() == saved

    own = tmp_path / "own"
    steps[:] = [HELLO] * 3
    run("--out", str(own), "--limit", "2")
    run("--out", str(own), "--limit", "1", "--fresh", "--model", "Gemini:gemini-3.5-flash-lite")
    report = json.loads(own.with_suffix(".json").read_text(encoding="utf-8"))
    assert report["summary"]["asked"] == 1 and report["model"] == "gemini:gemini-3.5-flash-lite"


def test_the_saved_gemini_report_can_be_loaded():
    out = ROOT / "reports" / "practice_bot_eval_gemini"
    name = "gemini:gemini-3.5-flash-lite"
    report = bot_eval.load(out, name, False, gemini.GeminiModel(name, KEY).options)
    assert bot_eval.markdown(report) == out.with_suffix(".md").read_text(encoding="utf-8")
