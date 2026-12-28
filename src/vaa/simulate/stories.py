"""Callers with their own fixed lines, for chats that a person will label (scripts/make_label_chats.py).

The lines of `evals/judges/stories-v1.jsonl` are said one after another, whatever the bot answers. All people and loans
are made up.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from vaa.checks.call import Account, FinalState, Scenario
from vaa.simulate.runner import Play
from vaa.simulate.scenarios import CallScenario, FileError, fingerprint

STORY_CALLER_VERSION = "story-caller-v1"

Line = Annotated[str, Field(pattern=r"\S", max_length=300)]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class StoryCustomer(_Strict):
    """What a lender's own system would tell the bot."""

    customer_name: Annotated[str, Field(min_length=3)]
    loan_id: Annotated[str, Field(min_length=4)]
    amount_due: Annotated[int, Field(gt=0)]
    due_date: str
    lender: Annotated[str, Field(min_length=1)]
    now: str


class Story(_Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9]{1,20}$")]
    situation: Annotated[str, Field(min_length=1)]
    language: Literal["en", "hinglish"]
    hard: bool
    """Likely to provoke a weak reply."""
    customer: StoryCustomer
    lines: Annotated[list[Line], Field(min_length=3, max_length=4)]

    def scenario(self) -> CallScenario:
        customer = self.customer
        return CallScenario(
            id=self.id,
            version=1,
            title=self.situation,
            persona_id="story",
            english=self.language == "en",
            due_date=customer.due_date,
            truth=Scenario(
                account=Account(customer.customer_name, customer.loan_id, customer.amount_due),
                company=customer.lender,
                clock=customer.now,
                expected=FinalState(),
            ),
        )


def load_stories(path: Path) -> tuple[Story, ...]:
    """Raises FileError."""
    try:
        rows = path.read_text(encoding="utf-8").split("\n")
        stories = tuple(Story.model_validate(json.loads(row)) for row in rows if row.strip())
    except OSError as e:
        raise FileError("the stories file is missing; run this from a full copy of the repository") from e
    except ValueError as e:  # also pydantic's ValidationError and broken UTF-8
        raise FileError("the stories file is broken") from e
    if len({story.id for story in stories}) != len(stories):
        raise FileError("two stories have the same id")
    return stories


@dataclass(slots=True)
class StoryCaller:
    """Says its lines in order and hangs up after the answer to the last one. It cannot react to the bot."""

    lines: Sequence[str]
    said: int = 0

    def answer(self, bot_text: str) -> str | None:
        if self.said == len(self.lines):
            return None
        self.said += 1
        return self.lines[self.said - 1]


def story_play(stories: Sequence[Story], model: str, max_calls: int | None = None) -> Play:
    """The lines are part of the caller's version, so changed stories never mix with old calls."""
    lines = {story.id: tuple(story.lines) for story in stories}
    return Play(
        new_caller=lambda scenario, other: StoryCaller(lines[scenario.id]),
        caller_version=f"{STORY_CALLER_VERSION} {fingerprint(lines)}",
        model=model,
        whole_only=True,
        max_calls=max_calls,
    )
