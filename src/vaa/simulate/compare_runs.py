"""Two finished runs of the same stories, before and after a change of the bot: shared by scripts/compare_interrupt.py
and scripts/compare_readback.py. Which calls count and what is counted is up to them.
"""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Protocol

from vaa.simulate.report import SHORT_MONTHS
from vaa.simulate.runner import (
    FolderError,
    MadeBy,
    Play,
    RunInfo,
    SavedCall,
    SettingsChangedError,
    check_folder,
    saved_run,
)
from vaa.simulate.scenarios import CallScenario, FileError


class CompareError(Exception):
    """The runs cannot be compared. The message says why."""


class Outcome(Protocol):
    @property
    def finished(self) -> bool: ...


@dataclass(frozen=True)
class FinishedRun[O: Outcome]:
    info: RunInfo
    stories_file: str
    outcome: O


@dataclass(frozen=True)
class StoriesFile[O: Outcome]:
    """How the calls of one stories file are made and read."""

    name: str
    scenarios: tuple[CallScenario, ...]
    play: Play
    results: Callable[[Mapping[str, SavedCall]], O]


def read_run[O: Outcome](folder: Path, files: Sequence[StoriesFile[O]], made_by: MadeBy, where: str) -> FinishedRun[O]:
    """A finished run, with the stories it was made with. `where` the stories files are. Raises CompareError,
    FolderError or OSError."""
    info = check_folder(folder, (), made_by)
    if info is None:
        raise CompareError(f"{folder} holds no run of `{made_by}`")
    for file in files:
        try:
            run = saved_run(folder, file.scenarios, replace(file.play, model=info.settings.model))
        except SettingsChangedError:
            continue
        if run is None:
            break
        outcome = file.results(run.calls)
        if not outcome.finished:
            raise CompareError(f"the run in {folder} is not finished")
        return FinishedRun(info, file.name, outcome)
    raise CompareError(
        f"the calls in {folder} do not fit any stories file in {where}: the stories or the test have changed"
    )


def check_pair[O: Outcome](before: FinishedRun[O], after: FinishedRun[O]) -> None:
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


def table(head: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [f"| {' | '.join(head)} |", "|---" * len(head) + "|"]
    return [*lines, *(f"| {' | '.join(str(cell) for cell in row)} |" for row in rows), ""]


def day_of(info: RunInfo) -> str:
    day = datetime.fromisoformat(info.started_at)
    return f"{day.day} {SHORT_MONTHS[day.month - 1]} {day.year}"


def print_comparison[O: Outcome](
    argv: Sequence[str] | None,
    made_by: MadeBy,
    read: Callable[[Path], FinishedRun[O]],
    render: Callable[[FinishedRun[O], FinishedRun[O]], str],
) -> int:
    """The command of both scripts. `read` may raise CompareError, FolderError, FileError or OSError."""
    parser = argparse.ArgumentParser(description=f"Compare two finished runs of `{made_by}`. Prints Markdown.")
    parser.add_argument("before", type=Path, metavar="BEFORE_DIR", help="results folder of the bot as it was")
    parser.add_argument("after", type=Path, metavar="AFTER_DIR", help="results folder of the changed bot")
    options = parser.parse_args(argv)
    try:
        if options.before.resolve() == options.after.resolve():
            raise CompareError("both folders are the same one")
        before, after = (read(folder) for folder in (options.before, options.after))
        check_pair(before, after)
    except (CompareError, FolderError, FileError) as e:
        parser.error(str(e))
    except OSError:
        parser.error("cannot read the folders")
    if isinstance(sys.stdout, io.TextIOWrapper):  # Windows: ₹ and → must survive `> file.md`
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(render(before, after), end="")
    return 0
