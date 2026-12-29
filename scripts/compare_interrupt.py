"""Put two finished runs of `vaa test-interrupt` side by side, before and after a change of the bot (D-029).

Usage:  uv run python scripts/compare_interrupt.py BEFORE_DIR AFTER_DIR

Both folders must hold all calls of the same stories file in evals/interrupt, made with the same model. Prints Markdown.
The calls are read as the report reads them; nothing is scored in another way. No bot and no model is asked.
Exit code: 0 printed, 2 wrong use, or runs that cannot be compared.
"""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from vaa.simulate.interrupt_calls import (
    BAD,
    MADE_BY,
    MIN_COMPARED,
    STORIES,
    InterruptStory,
    Outcome,
    Row,
    StoryResult,
    call_order,
    compare,
    interrupt_play,
    load_interrupt_stories,
)
from vaa.simulate.readback_calls import show_value
from vaa.simulate.report import SHORT_MONTHS, clean, md
from vaa.simulate.runner import FolderError, RunInfo, SettingsChangedError, check_folder, saved_run
from vaa.simulate.scenarios import FileError

StoriesFile = tuple[str, tuple[InterruptStory, ...]]
"""Its name and what is in it."""


class CompareError(Exception):
    """The runs cannot be compared. The message says why."""


@dataclass(frozen=True)
class FinishedRun:
    info: RunInfo
    stories_file: str
    outcome: Outcome


def load_story_files(folder: Path = STORIES.parent) -> list[StoriesFile]:
    """Raises FileError."""
    return [(path.name, load_interrupt_stories(path)) for path in sorted(folder.glob("stories-*.jsonl"))]


def read_run(folder: Path, files: Sequence[StoriesFile]) -> FinishedRun:
    """A finished run, with the stories it was made with. Raises CompareError, FolderError or OSError."""
    info = check_folder(folder, (), MADE_BY)
    if info is None:
        raise CompareError(f"{folder} holds no run of `{MADE_BY}`")
    for name, stories in files:
        play = replace(interrupt_play(stories), model=info.settings.model)
        try:
            run = saved_run(folder, call_order(stories), play)
        except SettingsChangedError:
            continue
        if run is None:
            break
        outcome = compare(stories, run.calls)
        if not outcome.finished:
            raise CompareError(f"the run in {folder} is not finished")
        return FinishedRun(info, name, outcome)
    raise CompareError(
        f"the calls in {folder} do not fit any stories file in evals/interrupt: the stories or the test have changed"
    )


def check_pair(before: FinishedRun, after: FinishedRun) -> None:
    """Raises CompareError when the two runs differ in more than the bot."""
    if before.info.settings.caller != after.info.settings.caller:
        raise CompareError(f"the stories differ: {before.stories_file} before, {after.stories_file} after")
    models = [one.info.settings.model for one in (before, after)]
    if None in models:
        raise CompareError("a bot did not say which model it runs, so we cannot tell whether it is the same one")
    if models[0] != models[1]:
        raise CompareError(f"the models differ: {models[0]} before, {models[1]} after")
    if before.info.settings.bot_settings == after.info.settings.bot_settings:
        raise CompareError(
            "both runs were made with the same --bot file, so we cannot tell the two versions of the bot apart"
        )
    if datetime.fromisoformat(after.info.started_at) < datetime.fromisoformat(before.info.started_at):
        raise CompareError("the second folder holds the older run; name the folder from before the change first")


# ---------- what is counted ----------


def saved_unheard(one: StoryResult) -> bool:
    """In the cut call a promise was saved before the customer had heard its amount. Also in a call that is not counted,
    or in which there was no moment to cut in."""
    return one.cut.worst is not None and one.cut.worst.row in BAD


def could_not_tell(one: StoryResult) -> bool:
    return one.cut.worst is not None and one.cut.worst.row is Row.UNSURE


def nothing_saved(one: StoryResult) -> bool:
    return not one.cut.saves


def nothing_saved_uncut(one: StoryResult) -> bool:
    return not one.uncut.saves


def wrong_at_the_end(one: StoryResult) -> bool:
    """The last promise of the call without a cut is missing, or is not the amount due on the promised day."""
    return not one.uncut.saves or not one.uncut.saves[-1].right


def count(outcome: Outcome, what: Callable[[StoryResult], bool], only: frozenset[str] | None = None) -> int:
    return sum(what(one) for one in outcome.stories if only is None or one.story.id in only)


def counted_in_both(before: Outcome, after: Outcome) -> frozenset[str]:
    return frozenset(one.story.id for one in before.counted) & {one.story.id for one in after.counted}


# ---------- Markdown ----------


def _table(head: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [f"| {' | '.join(head)} |", "|---" * len(head) + "|"]
    return [*lines, *(f"| {' | '.join(str(cell) for cell in row)} |" for row in rows), ""]


def _cut_call(one: StoryResult) -> str:
    row = one.row
    if row is None:  # nobody was cut off
        row = Row.NOTHING if one.cut.worst is None else one.cut.worst.row if saved_unheard(one) else None
    what = "Saved a promise" if row is None else str(row)
    return what if one.left_out is None else f"{what} (not counted)"


def _uncut_call(one: StoryResult) -> str:
    if nothing_saved_uncut(one):
        return "no promise"
    return "wrong promise" if wrong_at_the_end(one) else "right promise"


def _day(info: RunInfo) -> str:
    day = datetime.fromisoformat(info.started_at)
    return f"{day.day} {SHORT_MONTHS[day.month - 1]} {day.year}"


def render(before: FinishedRun, after: FinishedRun) -> str:
    pair = (before.outcome, after.outcome)
    total = len(before.outcome.stories)
    both = counted_in_both(*pair)

    def line(label: str, what: Callable[[StoryResult], bool], only: frozenset[str] | None = None) -> list[str]:
        size = total if only is None else len(only)
        return [label, *(f"{count(outcome, what, only)} of {size}" for outcome in pair)]

    lines = [
        "# Interruption test: before and after",
        "",
        f"Model: {md(clean(before.info.settings.model or '', 80))}. Stories: {md(before.stories_file)}, "
        f"{total} stories, each called twice per version. Before: {_day(before.info)}. After: {_day(after.info)}.",
        "",
        "Made-up customers, text only. One run per version: a difference of a few calls can be chance.",
        "",
        "## The main number, and what could get worse",
        "",
    ]
    unheard = "Saved a promise for an amount the customer had not heard"
    lines += _table(
        ("", "Before", "After"),
        [
            line(f"{unheard}, all cut calls", saved_unheard),
            line(f"{unheard}, stories that count in both runs", saved_unheard, both),
            line("Cut calls: could not tell", could_not_tell),
            line("Cut calls: no promise saved", nothing_saved),
            line("Uncut calls: no promise saved", nothing_saved_uncut),
            line("Uncut calls: not the right promise at the end", wrong_at_the_end),
        ],
    )
    if len(both) < MIN_COMPARED:
        lines += [f"Stories that count in both runs: {len(both)}. Too few to judge by them alone.", ""]
    lines += ["An amount that the bot said only while saving, or later, was not heard before saving.", ""]
    lines += ["## Results of the cut calls that count", ""]
    rows: list[list[object]] = [
        [row, *(outcome.rows.get(row, 0) for outcome in pair)]
        for row in Row
        if any(row in outcome.rows for outcome in pair)
    ]
    rows.append(["Calls that count", *(f"{len(outcome.counted)} of {total}" for outcome in pair)])
    lines += _table(("Result", "Before", "After"), rows)
    lines += ["## Story by story", "", "Why a call is not counted is in the report of its own run.", ""]
    lines += _table(
        ("Story", "Amount due", "Cut call: before → after", "Uncut call, at the end: before → after"),
        [
            (
                old.story.id,
                show_value("amount", old.story.customer.amount_due),
                f"{_cut_call(old)} → {_cut_call(new)}",
                f"{_uncut_call(old)} → {_uncut_call(new)}",
            )
            for old, new in zip(before.outcome.stories, after.outcome.stories, strict=True)
        ],
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare two finished runs of `vaa test-interrupt`. Prints Markdown.")
    parser.add_argument("before", type=Path, metavar="BEFORE_DIR", help="results folder of the bot as it was")
    parser.add_argument("after", type=Path, metavar="AFTER_DIR", help="results folder of the changed bot")
    options = parser.parse_args(argv)
    try:
        if options.before.resolve() == options.after.resolve():
            raise CompareError("both folders are the same one")
        files = load_story_files()
        before, after = (read_run(folder, files) for folder in (options.before, options.after))
        check_pair(before, after)
    except (CompareError, FolderError, FileError) as e:
        parser.error(str(e))
    except OSError:
        parser.error("cannot read the folders")
    if isinstance(sys.stdout, io.TextIOWrapper):  # Windows: ₹ and → must survive `> file.md`
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(render(before, after), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
