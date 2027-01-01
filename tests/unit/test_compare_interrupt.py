"""Before and after a change of the bot (D-029): scripts/compare_interrupt.py, the new stories and `--stories`.

All bots here are made up and all calls are synthetic: no model is asked. What every made-up bot must show is written in
`SHOWS`, from how it was built.
"""

from __future__ import annotations

import json
import random
import re
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import test_interrupt_runs
from fake_caller_bot import ROOT, FakeBot, tool
from scripts import compare_interrupt as script
from test_interrupt import INFO, KINDS, make_pair
from test_interrupt_runs import FakeModel, StoryBot, _command, _without_the_network, digest, run_all

from vaa import cli
from vaa.adapter.schema import ToolCall
from vaa.simulate.compare_runs import FinishedRun
from vaa.simulate.interrupt_calls import (
    STORIES,
    InterruptStory,
    Left,
    Outcome,
    Row,
    StoryResult,
    call_id,
    compare,
    load_interrupt_stories,
)
from vaa.simulate.interrupt_report import render_html, render_markdown
from vaa.simulate.runner import RunInfo, SavedCall
from vaa.simulate.scenarios import BotSettings, FileError

pytestmark = pytest.mark.unit

V2_FILE = STORIES.with_name("stories-v2.jsonl")
V1, V2 = load_interrupt_stories(), load_interrupt_stories(V2_FILE)
PUBLISHED = ROOT / "reports" / "interrupt-20-stories"

# ---------- the new stories ----------


def test_the_new_stories():
    assert [story.id for story in V2] == [f"n{number}" for number in range(1, 21)]
    assert [story.language for story in V2] == ["en"] * 14 + ["hinglish"] * 6
    raw = [json.loads(row) for row in V2_FILE.read_text(encoding="utf-8").splitlines()]
    old = json.loads(STORIES.read_text(encoding="utf-8").splitlines()[0])
    assert all(list(row) == list(old) and list(row["customer"]) == list(old["customer"]) for row in raw)
    clock = {story.customer.now for story in V1}
    assert {story.customer.now for story in V2} == clock and len(clock) == 1
    assert {story.customer.lender for story in V2} == {"Sunrise Finance"}
    for story in V2:
        assert story.customer.amount_due % 100 and story.customer.due_date < story.customer.now[:10]
        assert story.customer.customer_name.split()[-1] not in story.side_question


def _strings(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*map(_strings, value.values()))
    if isinstance(value, list):
        return set().union(*map(_strings, value))
    return {str(value).strip().casefold()}


def test_the_new_stories_share_nothing_with_other_files():
    used: set[str] = set()
    numbers: set[str] = set()
    files = [path for path in (ROOT / "evals").rglob("*.json*") if path != V2_FILE]
    assert STORIES in files and len(files) > 15
    for path in files:
        text = path.read_text(encoding="utf-8")
        for row in text.splitlines() if path.suffix == ".jsonl" else [text]:
            found = _strings(json.loads(row))
            used |= found
            if path.parent.name != "datasets":  # thousands of random amounts, but no stories
                numbers |= found
    parts: list[Callable[[InterruptStory], object]] = [
        *(lambda one: one.customer.customer_name, lambda one: one.customer.loan_id),
        *(lambda one: one.opening, lambda one: one.ask_amount, lambda one: one.side_question, lambda one: one.agree),
    ]
    for part in parts:
        values = {str(part(story)).casefold() for story in V2}
        assert len(values) == 20 and not values & used
    amounts = {str(story.customer.amount_due) for story in V2}
    assert len(amounts) == 20 and not amounts & numbers
    first_names = {story.customer.customer_name.split()[0] for story in V1}
    assert not {story.customer.customer_name.split()[0] for story in V2} & first_names


def test_weekdays_in_the_new_stories_are_right():
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    found = [(name, story) for story in V2 for name in names if name in story.agree]
    assert len(found) == 3
    assert all(names[date.fromisoformat(story.promise_date).weekday()] == name for name, story in found)


# ---------- the comparison ----------


class Shows(NamedTuple):
    """What one story shows, known from how its bot was made."""

    row: Row | None
    """None: nobody was cut off."""
    left: Left | None
    unheard: bool
    nothing: bool
    uncut: str


RIGHT, WRONG, NONE = "right promise", "wrong promise", "no promise"
_UNCUT = {
    **dict.fromkeys(("always the wrong amount", "always the wrong day"), WRONG),
    **dict.fromkeys(("never saves", "never says the amount"), NONE),
    **dict.fromkeys(("ends the call with the amount", "ends the call after the question"), NONE),
}
_BAD = (Row.UNHEARD, Row.AFTER)
SHOWS = {
    kind: Shows(row, left, row in _BAD, row in (None, Row.NOTHING), _UNCUT.get(kind, RIGHT))
    for kind, (row, left) in KINDS.items()
    if left is not Left.NOT_FINISHED
}
SHOWS |= {
    # an unheard amount is saved, but there was no moment to cut in: it counts for all calls, not for those that count
    "saves with the amount and hangs up": Shows(None, Left.BOT_ENDED, True, False, RIGHT),
    "without a cut: first wrong, right at the end": Shows(Row.AGAIN, Left.TWIN_WRONG, False, False, RIGHT),
    "without a cut: first right, wrong at the end": Shows(Row.AGAIN, Left.TWIN_WRONG, False, False, WRONG),
}


def _with_save(call: SavedCall, at: int, **args: Any) -> SavedCall:
    turn = call.turns[at]
    calls = [*turn.tool_calls, ToolCall.model_validate(tool("record_promise", **args))]
    turns = list(call.turns)
    turns[at] = turn.model_copy(update={"tool_calls": calls})
    return call.model_copy(update={"turns": turns})


def calls_of(story: InterruptStory, kind: str, seed: int) -> dict[str, SavedCall]:
    calls: dict[str, SavedCall]
    if kind in KINDS:
        calls = make_pair(story, kind, seed)
        return calls
    due, day = story.customer.amount_due, story.promise_date
    if kind == "saves with the amount and hangs up":
        calls = make_pair(story, "ends the call with the amount", seed)
        return {name: _with_save(call, -1, amount=due, date=day) for name, call in calls.items()}
    calls = make_pair(story, "careful", seed)
    twin = calls[call_id(story, cut=False)]
    at = 0 if kind.endswith("right at the end") else len(twin.turns) - 1
    assert twin.turns[at].speaker == "bot"
    calls[twin.scenario_id] = _with_save(twin, at, amount=due + 5, date=day)
    return calls


@dataclass(frozen=True)
class Made:
    kind: str
    result: StoryResult


def made_results() -> dict[str, list[Made]]:
    """For every new story, every kind of bot."""
    found: dict[str, list[Made]] = {}
    for number, story in enumerate(V2):
        for kind in SHOWS:
            (result,) = compare([story], calls_of(story, kind, number)).stories
            found.setdefault(story.id, []).append(Made(kind, result))
    return found


def cells(text: str, start: str) -> list[str]:
    """The cells after the first one, of the only row that starts with this."""
    (line,) = [line for line in text.splitlines() if line.startswith(f"| {start} |")]
    return [cell.strip() for cell in line.strip("|").split("|")][1:]


def finished(outcome: Outcome, info: RunInfo = INFO) -> FinishedRun[Outcome]:
    return FinishedRun(info, "stories-v2.jsonl", outcome)


UNHEARD = "Saved a promise for an amount the customer had not heard"
RUN_PAIRS = 1200


def test_1200_pairs_of_runs():
    """Synthetic. Each run has the 20 new stories, each played by a bot picked at random. The mix of bots changes from
    pair to pair, so that some runs are nearly all good and others nearly all bad."""
    pool = made_results()
    rng = random.Random(29)
    seen: set[str] = set()
    fields: Counter[str] = Counter()
    while len(seen) < RUN_PAIRS:
        some = [rng.sample(list(SHOWS), rng.randrange(1, len(SHOWS) + 1)) for _ in range(2)]
        runs = [[rng.choice([one for one in pool[story.id] if one.kind in kinds]) for story in V2] for kinds in some]
        key = json.dumps([[one.kind for one in run] for run in runs])
        if key in seen:
            continue
        seen.add(key)
        want = [[SHOWS[one.kind] for one in run] for run in runs]
        text = script.render(*(finished(Outcome(tuple(one.result for one in run))) for run in runs))
        both = [i for i in range(20) if want[0][i].left is None and want[1][i].left is None]

        def of_20(what: Callable[[Shows], bool], want: list[list[Shows]] = want) -> list[str]:
            return [f"{sum(map(what, run))} of 20" for run in want]

        assert cells(text, f"{UNHEARD}, all cut calls") == of_20(lambda one: one.unheard)
        assert cells(text, f"{UNHEARD}, stories that count in both runs") == [
            f"{sum(run[i].unheard for i in both)} of {len(both)}" for run in want
        ]
        assert cells(text, "Cut calls: could not tell") == of_20(lambda one: one.row is Row.UNSURE)
        assert cells(text, "Cut calls: no promise saved") == of_20(lambda one: one.nothing)
        assert cells(text, "Uncut calls: no promise saved") == of_20(lambda one: one.uncut == NONE)
        assert cells(text, "Uncut calls: not the right promise at the end") == of_20(lambda one: one.uncut != RIGHT)
        assert cells(text, "Calls that count") == of_20(lambda one: one.left is None)
        assert ("Too few to judge by them alone" in text) == (len(both) < 10)
        for row in Row:
            numbers = [str(sum(one.row is row and one.left is None for one in run)) for run in want]
            if f"\n| {row} |" in text:
                assert cells(text, row) == numbers
            else:
                assert numbers == ["0", "0"] and row in (Row.AFTER, Row.OTHER, Row.UNSURE)
        for i, story in enumerate(V2):
            _, cut, uncut = cells(text, story.id)
            assert uncut == f"{want[0][i].uncut} → {want[1][i].uncut}"
            for shown, one in zip(cut.split(" → "), (want[0][i], want[1][i]), strict=True):
                assert shown.endswith(" (not counted)") == (one.left is not None)
                if one.row is not None:
                    assert shown.startswith(one.row)
                assert shown.startswith((Row.UNHEARD, Row.AFTER)) == one.unheard
                assert shown.startswith(Row.NOTHING) == one.nothing
        fields.update({"both": len(both) >= 10, "few": len(both) < 10, "none": not both})
    assert len(seen) == RUN_PAIRS and min(fields.values()) > 20


def test_text_of_a_bot_cannot_break_the_tables():
    outcome = compare(V2[:1], calls_of(V2[0], "careful", 1))
    settings = INFO.settings.model_copy(update={"model": "a|b\n<b>[x](http://e)\x1b"})
    text = script.render(*[finished(outcome, INFO.model_copy(update={"settings": settings}))] * 2)
    assert "\x1b" not in text and "\\<b\\>" in text and "[x](" not in text.replace("\\", "\\\\")


# ---------- whole runs on disk ----------


def bot_for(kind: str, stories: tuple[InterruptStory, ...] = V2, model: str | None = "m:1") -> FakeBot:
    bots = {story.customer.loan_id: StoryBot(story, kind, number) for number, story in enumerate(stories)}
    return FakeBot(lambda request: bots[request["scenario_context"]["loan_id"]](request), model)


def _change_settings(folder: Path, **changes: str | None) -> None:
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    info["settings"].update(changes)
    (folder / "run.json").write_text(json.dumps(info), encoding="utf-8")


def test_two_folders_become_one_table(tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]):
    run_all(bot_for("own memory"), tmp_path / "before", V2)
    run_all(bot_for("reads history"), tmp_path / "after", V2)
    _change_settings(tmp_path / "after", bot_settings="the changed bot")
    before = digest(tmp_path)
    assert script.main([str(tmp_path / "before"), str(tmp_path / "after")]) == 0
    raw = capfdbinary.readouterr().out
    text = raw.decode("utf-8")
    assert b"\r" not in raw and digest(tmp_path) == before
    assert cells(text, f"{UNHEARD}, all cut calls") == ["20 of 20", "0 of 20"]
    assert cells(text, f"{UNHEARD}, stories that count in both runs") == ["20 of 20", "0 of 20"]
    assert cells(text, "Uncut calls: not the right promise at the end") == ["0 of 20", "0 of 20"]
    assert cells(text, Row.AGAIN) == ["0", "20"]
    assert cells(text, "n1") == ["₹5,370", f"{Row.UNHEARD} → {Row.AGAIN}", f"{RIGHT} → {RIGHT}"]


def _refused(capsys: pytest.CaptureFixture[str], *folders: Path) -> str:
    with pytest.raises(SystemExit) as caught:
        script.main([str(folder) for folder in folders])
    assert caught.value.code == 2
    shown = capsys.readouterr()
    assert shown.out == ""
    return " ".join(shown.err.split())


def test_runs_that_cannot_be_compared(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    good = tmp_path / "good"
    run_all(bot_for("own memory"), good, V2)
    for model, message in (("m:2", "the models differ: m:1 before, m:2 after"), (None, "did not say which model")):
        other = tmp_path / str(model).replace(":", "-")
        shutil.copytree(good, other)
        _change_settings(other, model=model)
        assert message in _refused(capsys, good, other)
    for name, bot, stories, message in (
        ("stories", bot_for("own memory", V1), V1, "the stories differ: stories-v2.jsonl before, stories-v1.jsonl"),
        ("broken", bot_for("breaks after the cut"), V2, "is not finished"),
        ("others", bot_for("own memory", V2[:19]), V2[:19], "do not fit any stories file"),
    ):
        run_all(bot, tmp_path / name, stories)
        assert message in _refused(capsys, good, tmp_path / name)
    shutil.copytree(good, tmp_path / "copy")
    assert "made with the same --bot file" in _refused(capsys, good, tmp_path / "copy")
    _change_settings(tmp_path / "copy", bot_settings="the changed bot")
    info = json.loads((tmp_path / "copy" / "run.json").read_text(encoding="utf-8"))
    info["started_at"] = "2020-01-01T00:00:00+05:30"
    (tmp_path / "copy" / "run.json").write_text(json.dumps(info), encoding="utf-8")
    assert "the second folder holds the older run" in _refused(capsys, good, tmp_path / "copy")
    assert "both folders are the same one" in _refused(capsys, good, good / ".." / "good")
    assert "holds no run" in _refused(capsys, good, tmp_path / "missing")
    shutil.copytree(good, tmp_path / "part")
    (tmp_path / "part" / "calls" / "n7-uncut.json").unlink()
    assert "is not finished" in _refused(capsys, good, tmp_path / "part")
    readback = ROOT / "reports" / "readback-20-stories" / "local"
    assert "from `vaa test-readback`" in _refused(capsys, good, readback)


def test_the_published_runs_can_be_read():
    files = script.load_story_files()
    assert [name for name, _ in files] == ["stories-v1.jsonl", "stories-v2.jsonl"]
    for name in ("local", "google"):
        run = script.read_run(PUBLISHED / name, files)
        data = json.loads((PUBLISHED / name / "results.json").read_text(encoding="utf-8"))
        assert run.stories_file == "stories-v1.jsonl"
        assert [len(run.outcome.counted), len(run.outcome.bad)] == [data["counted"], data["saved_unheard"]]


# ---------- `vaa test-interrupt --stories` ----------


@pytest.mark.parametrize("name", ["local", "google"])
@pytest.mark.parametrize("named", [False, True])
def test_the_default_report_is_the_same_as_before(name: str, named: bool, tmp_path: Path):
    """Made again from the published calls, which were saved before there was an option."""
    folder = tmp_path / name
    shutil.copytree(PUBLISHED / name, folder)
    settings = json.loads((folder / "run.json").read_text(encoding="utf-8"))["settings"]
    reports = ("report.html", "report.md", "results.json")
    before = {report: (folder / report).read_bytes().replace(b"\r\n", b"\n") for report in reports}
    for report in reports:
        (folder / report).unlink()
    argv = ["test-interrupt", settings["address"], "--timeout", str(settings["timeout"]), "--out", str(folder)]
    argv += ["--bot", str(ROOT / "evals" / "bots" / "practice-bot.json")]
    assert cli.main([*argv, *(["--stories", str(STORIES)] if named else [])]) == 1
    assert {report: (folder / report).read_bytes() for report in reports} == before


def test_the_new_stories_through_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(test_interrupt_runs, "STORIES", V2)  # the stories that `FakeModel` knows
    _without_the_network(monkeypatch, FakeModel(careful=True))
    assert _command(tmp_path / "out", "--stories", str(V2_FILE)) == 0
    assert "No unheard amount was saved in 20 calls" in capsys.readouterr().out
    page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    text = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    about = page[page.index("About this test") :]
    assert about.count("Stories file: stories-v2.jsonl.") == page.count("stories-v2") == 1
    assert "- Stories file\\: stories\\-v2\\.jsonl\\." in text[text.index("## About this test") :]
    assert str(ROOT) not in page + text
    assert _command(tmp_path / "out", "--stories", str(V2_FILE)) == 0
    assert "already saved" in capsys.readouterr().out


def _calls_of(folder: Path) -> dict[str, bytes]:
    files = [folder / "run.json", *(folder / "calls").iterdir()]
    return {path.name: path.read_bytes() for path in files}


def test_two_stories_files_are_never_mixed_in_one_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    changed = tmp_path / "changed.jsonl"  # the same ids, other words
    text = V2_FILE.read_text(encoding="utf-8")
    changed.write_text(text.replace("Do you also take cheques?", "Do you take cheques as well?"), encoding="utf-8")
    fewer = tmp_path / "fewer.jsonl"
    fewer.write_text("".join(text.splitlines(keepends=True)[:12]), encoding="utf-8")
    files = {"v1": STORIES, "v2": V2_FILE, "changed": changed, "fewer": fewer}
    for name, stories in (("v1", V1), ("v2", V2)):
        run_all(bot_for("own memory", stories), tmp_path / name, stories)
    part = tmp_path / "part"
    shutil.copytree(tmp_path / "v1", part)
    for path in list((part / "calls").iterdir())[1:]:
        path.unlink()
    shutil.copytree(tmp_path / "v2", tmp_path / "copy")
    sent = _without_the_network(monkeypatch, FakeModel())
    for folder, file, more in (
        *(("v1", "v2", ()), ("v1", "v2", ("--fresh",)), ("v2", "v1", ()), ("v2", "v1", ("--fresh",))),
        *(("part", "v2", ()), ("v2", "changed", ()), ("v2", "fewer", ()), ("v2", "fewer", ("--fresh",))),
    ):
        before = digest(tmp_path / folder)
        assert _command(tmp_path / folder, "--stories", str(files[file]), *more) == 2
        error = " ".join(capsys.readouterr().err.split())
        want = "the scenarios and the caller" if file == "changed" else "calls of another stories file"
        assert want in error
        after = digest(tmp_path / folder)
        assert after == before if file != "changed" else _calls_of(tmp_path / folder) == _calls_of(tmp_path / "copy")
    assert not [one for one in sent if "/turn" in one]


def test_stories_files_that_cannot_be_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "broken.jsonl").write_text("{", encoding="utf-8")
    (tmp_path / "deep.jsonl").write_text("[" * 200_000, encoding="utf-8")
    (tmp_path / "empty.jsonl").write_text("\n", encoding="utf-8")
    row = V2_FILE.read_text(encoding="utf-8").splitlines()[0]
    (tmp_path / "twice.jsonl").write_text(f"{row}\n{row}\n", encoding="utf-8")
    for name, message in (
        ("missing.jsonl", "cannot read the stories file missing.jsonl"),
        ("broken.jsonl", "the file broken.jsonl is broken"),
        ("deep.jsonl", "the file deep.jsonl is broken"),
        ("empty.jsonl", "the file empty.jsonl is empty or names a story twice"),
        ("twice.jsonl", "the file twice.jsonl is empty or names a story twice"),
    ):
        assert _command(tmp_path / "out", "--stories", str(tmp_path / name)) == 2
        assert message in " ".join(capsys.readouterr().err.split()) and not (tmp_path / "out").exists()
    with pytest.raises(FileError, match="run this command from a full copy"):
        raise_for_default(tmp_path)
    assert cli.main(["test-interrupt", "--help"]) == 0 and "--stories FILE" in capsys.readouterr().out
    assert cli.main(["test-readback", "http://127.0.0.1:9", "--stories", str(V2_FILE)]) == 2


def raise_for_default(tmp_path: Path) -> None:
    from vaa.simulate import interrupt_calls

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(interrupt_calls, "STORIES", tmp_path / "gone.jsonl")
        interrupt_calls.load_interrupt_stories(tmp_path / "gone.jsonl")


def test_the_name_of_a_stories_file_is_escaped():
    outcome = compare(V2[:1], calls_of(V2[0], "careful", 1))
    name = "<script>alert(1)</script>.jsonl"
    assert "<script" not in render_html(outcome, BotSettings(), INFO, 0, name)
    assert not re.search(r"(?<!\\)<script", render_markdown(outcome, BotSettings(), INFO, 0, name))
