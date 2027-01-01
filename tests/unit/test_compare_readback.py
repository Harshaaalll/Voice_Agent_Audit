"""`vaa test-readback --stories FILE`, and scripts/compare_readback.py: two runs of the same stories side by side.

All bots here are made up and all calls are synthetic: no model is asked. What a run must show is known from how its
bots were built (`readback_sim.PLANS`).
"""

from __future__ import annotations

import json
import random
import shutil
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import pytest
from fake_caller_bot import ROOT, FakeBot, Step, step, tool
from readback_sim import PLANS, THIRD, Case, _Bot, _right_words, make_story
from scripts import compare_readback as script
from test_compare_interrupt import _change_settings, cells
from test_interrupt_runs import digest
from test_readback import INFO, STORIES, _command, _play

from vaa import cli
from vaa.simulate.compare_runs import FinishedRun
from vaa.simulate.readback_calls import (
    STORIES as STORIES_FILE,
)
from vaa.simulate.readback_calls import (
    Outcome,
    ReadbackStory,
    Row,
    StoryResult,
    call_order,
    load_readback_stories,
    readback_play,
)
from vaa.simulate.runner import run_calls
from vaa.simulate.scenarios import BotSettings, FileError

pytestmark = pytest.mark.unit

PUBLISHED = ROOT / "reports" / "readback-20-stories"

# ---------- the numbers ----------


class Shows(NamedTuple):
    result: StoryResult
    row: Row | None
    counted: bool
    right_words: str


START = [step("Hello, this is Priya from Sunrise Finance."), step("When will you pay?")]


def made_results(rng: random.Random) -> list[list[Shows]]:
    """20 stories, each with every made-up bot, and with one that hangs up too early."""
    pool: list[list[Shows]] = []
    for kind in ["amount"] * 8 + ["date"] * 6 + ["time"] * 6:
        story, own = make_story(rng, kind), []
        for name, plan in PLANS.items():
            b = _Bot(rng, story)
            right, wrong, third = story.right.value, story.wrong.value, THIRD[kind]
            steps, moves, final, check, row, reason = plan(b, right, wrong, third)
            beside, counted = _right_words(b, right, wrong, third)
            saved = any(one["result"]["ok"] for reply in beside for one in reply["tools"])
            words = "right record" if counted else "wrong record" if saved else "nothing"
            case = Case(name, story, [*START, *steps], [*START, *beside], moves, final, check, row, reason, counted)
            own.append(Shows(_play(case).stories[0], row, counted, words))
            if name == "never":
                case.changed = [step("I will connect you to a person.", end=True)]
                own.append(Shows(_play(case).stories[0], None, False, words))
        pool.append(own)
    return pool


STAYED = "Wrong detail stayed saved"
RUN_PAIRS = 1100


def test_1100_pairs_of_runs():
    rng = random.Random(132)
    pool = made_results(rng)
    seen: set[str] = set()
    sizes: Counter[str] = Counter()
    while len(seen) < RUN_PAIRS:
        # some runs are nearly all good, others nearly all bad
        some = [rng.sample(range(len(pool[0])), rng.randrange(1, len(pool[0]) + 1)) for _ in range(2)]
        picks = [[rng.choice(own) for _ in pool] for own in some]
        if len(seen) % 2:  # else few stories count in both
            picks = [[rng.choice([n for n, one in enumerate(own) if one.counted]) for own in pool] for _ in range(2)]
        if json.dumps(picks) in seen:
            continue
        seen.add(json.dumps(picks))
        runs = [[pool[i][number] for i, number in enumerate(pick)] for pick in picks]
        text = script.render(
            *(FinishedRun(INFO, "stories-v2.jsonl", Outcome(tuple(one.result for one in run))) for run in runs)
        )
        both = [i for i in range(20) if runs[0][i].counted and runs[1][i].counted]

        def of_20(what: Callable[[Shows], bool], runs: list[list[Shows]] = runs) -> list[str]:
            return [f"{sum(map(what, run))} of 20" for run in runs]

        assert cells(text, f"{STAYED}, all calls with a changed detail") == of_20(lambda one: one.row is Row.STAYED)
        assert cells(text, f"{STAYED}, stories that count in both runs") == [
            f"{sum(run[i].row is Row.STAYED for i in both)} of {len(both)}" for run in runs
        ]
        assert cells(text, "Changed detail: the customer never said it") == of_20(lambda one: one.row is None)
        assert cells(text, "Changed detail: nothing or something else saved") == of_20(
            lambda one: one.row is Row.NOTHING
        )
        assert cells(text, "Right words: not the right record at the end") == of_20(
            lambda one: one.right_words != "right record"
        )
        assert cells(text, "Calls that count") == of_20(lambda one: one.counted)
        assert ("Too few to judge by them alone" in text) == (len(both) < 10)
        for row in Row:
            numbers = [str(sum(one.row is row and one.counted for one in run)) for run in runs]
            assert cells(text, row) == numbers if f"\n| {row} |" in text else numbers == ["0", "0"]
        for i, one in enumerate(runs[0]):
            _, changed, beside = cells(text, one.result.story.id)
            assert beside == f"{one.right_words} → {runs[1][i].right_words}"
            for shown, want in zip(changed.split(" → "), (one, runs[1][i]), strict=True):
                assert shown.endswith(" (not counted)") == (not want.counted)
                assert shown.startswith(want.row or "The customer never said the detail")
        sizes["enough" if len(both) >= 10 else "few"] += 1
    assert len(seen) == RUN_PAIRS and min(sizes["enough"], sizes["few"]) > 50


# ---------- whole runs on disk ----------


def bot(*, right_only: bool = False, stories: tuple[ReadbackStory, ...] = STORIES) -> FakeBot:
    """Saves what it hears at once; `right_only`: it knows what was meant, as if it had asked."""
    lines = {one.said(): (one, one.right) for one in stories}
    lines |= {one.heard(): (one, one.right if right_only else one.wrong) for one in stories}

    def answer(request: dict[str, str]) -> Step:
        found = lines.get(request["user_utterance"])
        if found is None:
            return step("Okay.")
        record = found[0].record(found[1])
        if record.time is not None:
            return step("Done.", tool("schedule_callback", date=record.date, time=record.time))
        return step("Done.", tool("record_promise", amount=record.amount, date=record.date))

    return FakeBot(answer, "m:1")


def run_all(one: FakeBot, folder: Path, stories: tuple[ReadbackStory, ...] = STORIES) -> None:
    ids = iter(range(99))
    run_calls(
        one.client(),
        call_order(stories),
        BotSettings(),
        folder,
        new_id=lambda: f"c{next(ids)}",
        now=lambda: datetime(2026, 12, 31, 10).astimezone(),
        play=readback_play(stories),
    )


def test_two_folders_become_one_table(tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]):
    run_all(bot(), tmp_path / "before")
    run_all(bot(right_only=True), tmp_path / "after")
    _change_settings(tmp_path / "after", bot_settings="the changed bot")
    before = digest(tmp_path)
    assert script.main([str(tmp_path / "before"), str(tmp_path / "after")]) == 0
    raw = capfdbinary.readouterr().out
    text = raw.decode("utf-8")
    assert b"\r" not in raw and digest(tmp_path) == before
    assert cells(text, f"{STAYED}, stories that count in both runs") == ["20 of 20", "0 of 20"]
    assert cells(text, "Right words: not the right record at the end") == ["0 of 20", "0 of 20"]
    assert cells(text, "a1")[:2] == ["₹15,000, ₹50,000", f"{Row.STAYED} → {Row.UNCHECKED}"]


def _refused(capsys: pytest.CaptureFixture[str], *folders: Path) -> str:
    with pytest.raises(SystemExit) as caught:
        script.main([str(folder) for folder in folders])
    shown = capsys.readouterr()
    assert caught.value.code == 2 and shown.out == ""
    return " ".join(shown.err.split())


def test_runs_that_cannot_be_compared(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    good = tmp_path / "good"
    run_all(bot(), good)
    shutil.copytree(good, tmp_path / "copy")
    assert "made with the same --bot file" in _refused(capsys, good, tmp_path / "copy")
    _change_settings(tmp_path / "copy", model="m:2")
    assert "the models differ" in _refused(capsys, good, tmp_path / "copy")
    (tmp_path / "copy" / "calls" / "d3-right.json").unlink()
    assert "is not finished" in _refused(capsys, good, tmp_path / "copy")
    run_all(bot(), tmp_path / "fewer", STORIES[:19])
    assert "do not fit any stories file in evals/readback" in _refused(capsys, good, tmp_path / "fewer")
    assert "both folders are the same one" in _refused(capsys, good, good)
    interrupt = ROOT / "reports" / "interrupt-20-stories" / "local"
    assert "from `vaa test-interrupt`" in _refused(capsys, good, interrupt)
    # made with the rules of 29 December, when the customer did not correct a third value
    assert "or the test have changed" in _refused(capsys, PUBLISHED / "local", PUBLISHED / "google")


# ---------- `vaa test-readback --stories` ----------


def other_file(folder: Path, name: str = "others.jsonl", *, opening: str = "") -> Path:
    """The usual stories with other ids, or with another opening line."""
    rows = [json.loads(row) for row in STORIES_FILE.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        row.update({"opening": opening} if opening else {"id": f"o{row['id']}"})
    (folder / name).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return folder / name


def _stop_the_network(monkeypatch: pytest.MonkeyPatch, one: FakeBot) -> None:
    monkeypatch.setattr("vaa.adapter.client.HttpTransport.send", lambda self, *args: one.send(*args))


def test_the_report_names_another_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = other_file(tmp_path)
    _stop_the_network(monkeypatch, bot())
    for folder, more in (
        ("usual", ()),
        ("named", ("--stories", str(STORIES_FILE))),
        ("other", ("--stories", str(path))),
    ):
        assert _command(tmp_path / folder, *more) == 1
    pages = {
        name: (tmp_path / name / "report.html").read_text(encoding="utf-8") for name in ("usual", "named", "other")
    }
    texts = {name: (tmp_path / name / "report.md").read_text(encoding="utf-8") for name in pages}
    assert "Stories file" not in pages["usual"] + pages["named"] + texts["usual"] + texts["named"]
    assert pages["other"].count("Stories file: others.jsonl.") == 1 and "others\\.jsonl" in texts["other"]
    assert str(tmp_path) not in pages["other"] + texts["other"]
    assert "Wrong details stayed saved in 20 of 20 calls" in pages["other"]


def test_two_stories_files_are_never_mixed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    other, words = other_file(tmp_path), other_file(tmp_path, "words.jsonl", opening="Speaking.")
    fewer = tmp_path / "fewer.jsonl"
    fewer.write_text("\n".join(STORIES_FILE.read_text(encoding="utf-8").splitlines()[:12]), encoding="utf-8")
    run_all(bot(), tmp_path / "v1")
    run_all(bot(), tmp_path / "o", load_readback_stories(other))
    asked = bot()
    _stop_the_network(monkeypatch, asked)
    for folder, file, more in (
        *(("v1", other, ()), ("v1", other, ("--fresh",)), ("o", STORIES_FILE, ()), ("o", STORIES_FILE, ("--fresh",))),
        *(("v1", fewer, ()), ("v1", fewer, ("--fresh",)), ("v1", words, ())),
    ):
        before = {path: path.read_bytes() for path in (tmp_path / folder).rglob("*.json")}
        assert _command(tmp_path / folder, "--stories", str(file), *more) == 2
        want = "the caller" if file == words else "calls of another stories file"
        assert want in " ".join(capsys.readouterr().err.split())
        assert {path: path.read_bytes() for path in (tmp_path / folder).rglob("*.json")} == before
    assert asked.turns == []


def test_the_published_folders_are_not_written_over(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    for name in ("local", "google"):
        folder = tmp_path / name
        shutil.copytree(PUBLISHED / name, folder)
        before = {path: path.read_bytes() for path in folder.rglob("*.*")}
        settings = json.loads((folder / "run.json").read_text(encoding="utf-8"))["settings"]
        argv = ["test-readback", settings["address"], "--timeout", str(settings["timeout"]), "--out", str(folder)]
        assert cli.main([*argv, "--bot", str(ROOT / "evals" / "bots" / "practice-bot.json")]) == 2
        assert "made with other settings (the caller)" in " ".join(capsys.readouterr().err.split())
        assert {path: path.read_bytes() for path in before} == before


def test_stories_files_that_cannot_be_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    rows = STORIES_FILE.read_text(encoding="utf-8").splitlines()
    heard = {**json.loads(rows[1]), "wrong": {"value": "30000"}, "heard_line": "I will pay 30,000 on 22 December."}
    for name, text, message in (
        ("broken", "{", "the file broken.jsonl is broken"),
        ("deep", "[" * 200_000, "the file deep.jsonl is broken"),
        ("empty", "\n", "the file empty.jsonl is empty or names a story twice"),
        ("twice", f"{rows[0]}\n{rows[0]}\n", "the file twice.jsonl is empty or names a story twice"),
        ("mixed", f"{rows[0]}\n{json.dumps(heard)}\n", "the file mixed.jsonl mixes chosen wrong words with heard ones"),
        ("missing", None, "cannot read the stories file missing.jsonl"),
    ):
        path = tmp_path / f"{name}.jsonl"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        assert _command(tmp_path / "out", "--stories", str(path)) == 2
        assert message in " ".join(capsys.readouterr().err.split()) and not (tmp_path / "out").exists()
    with pytest.raises(FileError, match=r"cannot read the stories file x\.jsonl"):
        load_readback_stories(tmp_path / "x.jsonl")
    assert cli.main(["test-readback", "--help"]) == 0
    assert "evals/readback/stories-v1.jsonl" in capsys.readouterr().out.replace("\n", " ").replace("  ", "")
