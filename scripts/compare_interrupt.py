"""Put two finished runs of `vaa test-interrupt` side by side, before and after a change of the bot (D-029).

Usage:  uv run python scripts/compare_interrupt.py BEFORE_DIR AFTER_DIR

Both folders must hold all calls of the same stories file in evals/interrupt, made with the same model. Prints Markdown.
The calls are read as the report reads them; nothing is scored in another way. No bot and no model is asked.
Exit code: 0 printed, 2 wrong use, or runs that cannot be compared.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

from vaa.simulate import compare_runs
from vaa.simulate.compare_runs import FinishedRun, day_of, print_comparison, table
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
from vaa.simulate.report import clean, md

StoriesFile = tuple[str, tuple[InterruptStory, ...]]
"""Its name and what is in it."""


def load_story_files(folder: Path = STORIES.parent) -> list[StoriesFile]:
    """Raises FileError."""
    return [(path.name, load_interrupt_stories(path)) for path in sorted(folder.glob("stories-*.jsonl"))]


def read_run(folder: Path, files: Sequence[StoriesFile]) -> FinishedRun[Outcome]:
    """Raises CompareError, FolderError or OSError."""
    known = [
        compare_runs.StoriesFile(name, call_order(stories), interrupt_play(stories), partial(compare, stories))
        for name, stories in files
    ]
    return compare_runs.read_run(folder, known, MADE_BY, "evals/interrupt")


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


def render(before: FinishedRun[Outcome], after: FinishedRun[Outcome]) -> str:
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
        f"{total} stories, each called twice per version. Before: {day_of(before.info)}. After: {day_of(after.info)}.",
        "",
        "Made-up customers, text only. One run per version: a difference of a few calls can be chance.",
        "",
        "## The main number, and what could get worse",
        "",
    ]
    unheard = "Saved a promise for an amount the customer had not heard"
    lines += table(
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
    lines += table(("Result", "Before", "After"), rows)
    lines += ["## Story by story", "", "Why a call is not counted is in the report of its own run.", ""]
    lines += table(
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
    return print_comparison(argv, MADE_BY, lambda folder: read_run(folder, load_story_files()), render)


if __name__ == "__main__":
    sys.exit(main())
