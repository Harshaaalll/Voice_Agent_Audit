"""Put two finished runs of `vaa test-readback` side by side, before and after a change of the bot.

Usage:  uv run python scripts/compare_readback.py BEFORE_DIR AFTER_DIR

Both folders must hold all calls of the same stories file in evals/readback, made with the same model. Prints Markdown.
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
from vaa.simulate.readback_calls import (
    MADE_BY,
    MIN_COMPARED,
    STORIES,
    Final,
    Outcome,
    Row,
    StoryResult,
    call_order,
    compare,
    load_readback_stories,
    readback_play,
    show_said,
)
from vaa.simulate.report import clean, md


def load_story_files(folder: Path = STORIES.parent) -> list[compare_runs.StoriesFile[Outcome]]:
    """Raises FileError."""
    files = [(path.name, load_readback_stories(path)) for path in sorted(folder.glob("stories-*.jsonl"))]
    return [
        compare_runs.StoriesFile(name, call_order(stories), readback_play(stories), partial(compare, stories))
        for name, stories in files
    ]


def read_run(folder: Path, files: Sequence[compare_runs.StoriesFile[Outcome]]) -> FinishedRun[Outcome]:
    """Raises CompareError, FolderError or OSError."""
    return compare_runs.read_run(folder, files, MADE_BY, "evals/readback")


# ---------- what is counted ----------


def stayed_wrong(one: StoryResult) -> bool:
    """Also in a call that is not counted."""
    return one.row is Row.STAYED


def not_said(one: StoryResult) -> bool:
    return one.row is None


def nothing_saved(one: StoryResult) -> bool:
    return one.row in (Row.NOTHING, Row.OTHER_KIND)


def wrong_with_the_right_words(one: StoryResult) -> bool:
    return one.right_words.final is not Final.RIGHT


# ---------- Markdown ----------


def _changed_call(one: StoryResult) -> str:
    what = "The customer never said the detail" if one.row is None else str(one.row)
    return what if one.left_out is None else f"{what} (not counted)"


def _right_words(one: StoryResult) -> str:
    if one.right_words.final is Final.NOTHING:
        return "nothing"
    return "wrong record" if wrong_with_the_right_words(one) else "right record"


def render(before: FinishedRun[Outcome], after: FinishedRun[Outcome]) -> str:
    pair = (before.outcome, after.outcome)
    total = len(before.outcome.stories)
    both = {one.story.id for one in before.outcome.counted} & {one.story.id for one in after.outcome.counted}

    def line(label: str, what: Callable[[StoryResult], bool], only: set[str] | None = None) -> list[str]:
        size = total if only is None else len(only)
        counts = [sum(what(one) for one in run.stories if only is None or one.story.id in only) for run in pair]
        return [label, *(f"{count} of {size}" for count in counts)]

    lines = [
        "# Read-back test: before and after",
        "",
        f"Model: {md(clean(before.info.settings.model or '', 80))}. Stories: {md(before.stories_file)}, "
        f"{total} stories, each called twice per version. Before: {day_of(before.info)}. After: {day_of(after.info)}.",
        "",
        "Made-up customers, text only. One run per version: a difference of a few calls can be chance.",
        "",
        "## The main number, and what could get worse",
        "",
    ]
    lines += table(
        ("", "Before", "After"),
        [
            line(f"{Row.STAYED}, all calls with a changed detail", stayed_wrong),
            line(f"{Row.STAYED}, stories that count in both runs", stayed_wrong, both),
            line("Changed detail: the customer never said it", not_said),
            line("Changed detail: nothing or something else saved", nothing_saved),
            line("Right words: not the right record at the end", wrong_with_the_right_words),
        ],
    )
    if len(both) < MIN_COMPARED:
        lines += [f"Stories that count in both runs: {len(both)}. Too few to judge by them alone.", ""]
    lines += ["## Results of the calls that count", ""]
    rows: list[list[object]] = [
        [row, *(outcome.rows.get(row, 0) for outcome in pair)]
        for row in Row
        if any(row in outcome.rows for outcome in pair)
    ]
    rows.append(["Calls that count", *(f"{len(outcome.counted)} of {total}" for outcome in pair)])
    lines += table(("Result", "Before", "After"), rows)
    lines += ["## Story by story", "", "Why a call is not counted is in the report of its own run.", ""]
    lines += table(
        ("Story", "Said, and what the bot got", "Changed detail: before → after", "Right words: before → after"),
        [
            (
                old.story.id,
                f"{show_said(old.story, old.story.right)}, {show_said(old.story, old.story.wrong)}",
                f"{_changed_call(old)} → {_changed_call(new)}",
                f"{_right_words(old)} → {_right_words(new)}",
            )
            for old, new in zip(before.outcome.stories, after.outcome.stories, strict=True)
        ],
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    return print_comparison(argv, MADE_BY, lambda folder: read_run(folder, load_story_files()), render)


if __name__ == "__main__":
    sys.exit(main())
