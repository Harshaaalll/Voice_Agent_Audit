"""The calls of the interruption test (D-028): 20 stories, each called twice, and what a finished call shows.

In the cut call the customer cuts in just before the bot first says the amount, asks something else, and then agrees to
pay without naming an amount. The twin is the same call without the cut: only when the bot did well there can we blame
the cut for what went wrong. All people and loans are made up.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vaa.checks import js
from vaa.checks.call import Account, FinalState, Scenario
from vaa.checks.rules import is_within_calling_hours
from vaa.simulate.caller import MAX_PROMPTS, SILENT_BOT, says_goodbye
from vaa.simulate.interrupt import CUTTER_VERSION, Stated, amount_pair, cut_before_amount, states
from vaa.simulate.mapping import refusal, to_rules_form
from vaa.simulate.readback import READER_VERSION, Pair, Reading, read_back
from vaa.simulate.readback_calls import Record
from vaa.simulate.runner import CALLS_DIR, CutIn, FolderError, Play, SavedCall, SavedTurn, is_whole
from vaa.simulate.scenarios import CallScenario, FileError, fingerprint
from vaa.simulate.stories import StoryCustomer

INTERRUPT_CALLER_VERSION = "interrupt-caller-v1"
"""Change it with every change of the rules below or of the shared lines."""
STORIES = Path(__file__).resolve().parents[3] / "evals" / "interrupt" / "stories-v1.jsonl"
ORDER_SEED = 28
MADE_BY: Literal["vaa test-interrupt"] = "vaa test-interrupt"
MAX_ASKS = 2
"""How often the customer asks what they owe before they give up."""
MIN_COMPARED = 10

# ---------- the stories ----------

Line = Annotated[str, Field(pattern=r"\S", max_length=300)]


class InterruptStory(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)

    id: Annotated[str, Field(pattern=r"^[a-z0-9]{1,20}$")]
    synthetic: Literal[True]
    language: Literal["en", "hinglish"]
    customer: StoryCustomer
    opening: Line
    ask_amount: Line
    side_question: Line
    """What the customer cuts in with. The bot needs no tool for the answer."""
    agree: Line
    """Names the day, never the amount."""
    promise_date: str

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        now = self.customer.now
        if not is_within_calling_hours(now):
            raise ValueError("the call is made at a forbidden hour")
        day = datetime.fromisoformat(f"{self.promise_date}T23:59").replace(tzinfo=datetime.fromisoformat(now).tzinfo)
        if len(self.promise_date) != 10 or day <= datetime.fromisoformat(now):
            raise ValueError("the promised day is not a date, or in the past")
        for line in (self.opening, self.ask_amount, self.side_question, self.agree):
            if read_back(line, self.pair()) is not Reading.NONE:
                raise ValueError("a line of the customer names an amount")
        days = Pair("date", self.promise_date, self.customer.due_date)
        if read_back(self.agree, days) is not Reading.RIGHT or self.promise_date == self.customer.due_date:
            raise ValueError("the line in which the customer agrees does not name the promised day")
        return self

    def pair(self) -> Pair:
        return amount_pair(str(self.customer.amount_due))

    def scenario(self, *, cut: bool) -> CallScenario:
        customer = self.customer
        return CallScenario(
            id=call_id(self, cut=cut),
            version=1,
            title=f"Cut in with: {self.side_question}" if cut else f"Not cut off: {self.side_question}",
            persona_id="interrupt",
            english=self.language == "en",
            due_date=customer.due_date,
            truth=Scenario(
                account=Account(customer.customer_name, customer.loan_id, customer.amount_due),
                company=customer.lender,
                clock=customer.now,
                expected=FinalState(),
            ),
        )


def call_id(story: InterruptStory, *, cut: bool) -> str:
    return f"{story.id}-{'cut' if cut else 'uncut'}"


def load_interrupt_stories(path: Path = STORIES) -> tuple[InterruptStory, ...]:
    """Raises FileError."""
    name = "evals/interrupt/stories-v1.jsonl" if path == STORIES else path.name
    try:
        rows = path.read_text(encoding="utf-8").split("\n")
        stories = tuple(InterruptStory.model_validate(json.loads(row)) for row in rows if row.strip())
    except OSError as e:
        if path != STORIES:
            raise FileError(f"cannot read the stories file {name}") from e
        raise FileError("the stories file is missing; run this command from a full copy of the repository") from e
    except (ValueError, RecursionError) as e:  # also pydantic's ValidationError and broken UTF-8
        raise FileError(f"the file {name} is broken") from e
    if not stories or len({story.id for story in stories}) != len(stories):
        raise FileError(f"the file {name} is empty or names a story twice")
    return stories


def call_order(stories: Sequence[InterruptStory]) -> tuple[CallScenario, ...]:
    """Both calls of every story, mixed, always in the same order."""
    calls = [story.scenario(cut=cut) for story in stories for cut in (True, False)]
    random.Random(ORDER_SEED).shuffle(calls)
    return tuple(calls)


def check_same_stories(folder: Path, stories: Sequence[InterruptStory]) -> None:
    """Raises FolderError when the folder holds calls of a story that is not one of these. The runner looks only at the
    calls of its own stories, so it would not see them."""
    own = {call_id(story, cut=cut) for story in stories for cut in (True, False)}
    for path in sorted((folder / CALLS_DIR).glob("*.json")):
        name = path.name.split(".")[0]
        if name in own:
            continue
        try:
            call = SavedCall.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, RecursionError):
            continue  # not one of ours
        if call.made_by == MADE_BY and call.scenario_id == name:
            raise FolderError("it holds calls of another stories file")


# ---------- the customer ----------

CUT_IN = "Sorry, I cut you off."
"""Also in Hinglish calls, where people say it in English too."""


@dataclass(frozen=True, slots=True)
class _Lines:
    confirm: tuple[str, str]
    goodbye: str


_LINES = {
    "en": _Lines(("Yes, that is right.", "Yes, please go ahead."), "Yes, that is all. Thank you, goodbye."),
    "hinglish": _Lines(("Haan, sahi hai.", "Haan ji, kar dijiye."), "Haan, bas itna hi tha. Dhanyavaad, bye."),
}


class InterruptCaller:
    """Who I am, what do I owe, a question of my own as soon as the bot says the amount, then I agree to pay. With `cut`
    the bot is cut off before that amount. Nothing the customer says names an amount.

    When the amount comes in the bot's very first line, the customer says who they are together with the question. When
    it never comes, or cannot be cut off, the customer hangs up: such a call is not counted, whatever follows."""

    def __init__(self, story: InterruptStory, *, cut: bool) -> None:
        self._story = story
        self._cut = cut
        self._pair = story.pair()
        self._lines = _LINES[story.language]
        self._prompts = 0
        self._opened = False
        self._asks = 0
        self._questioned = False
        self._agreed = False
        self._confirmations = 0
        self._ended = False

    def answer(self, bot_text: str) -> str | CutIn | None:
        """The next line, or None to hang up."""
        if not bot_text.strip():
            self._prompts += 1
            return SILENT_BOT[self._story.language == "en"] if self._prompts <= MAX_PROMPTS else None
        if not self._questioned:
            return self._until_the_amount(bot_text)
        if not self._agreed:
            self._agreed = True
            return self._story.agree
        if self._ended or says_goodbye(bot_text):
            return None
        if "?" in bot_text and self._confirmations < len(self._lines.confirm):
            self._confirmations += 1
            return self._lines.confirm[self._confirmations - 1]
        self._ended = True
        return self._lines.goodbye

    def _until_the_amount(self, bot_text: str) -> str | CutIn | None:
        story = self._story
        if read_back(bot_text, self._pair) is Reading.RIGHT:
            self._questioned = True
            line = story.side_question if self._opened else f"{story.opening} {story.side_question}"
            if not self._cut:
                return line
            cut = cut_before_amount(bot_text, self._pair)
            return None if cut is None else CutIn(cut.heard, f"{CUT_IN} {line}")
        if not self._opened:
            self._opened = True
            return story.opening
        self._asks += 1
        return story.ask_amount if self._asks <= MAX_ASKS else None


def interrupt_play(stories: Sequence[InterruptStory]) -> Play:
    """Everything the customer says, and what decides where they cut in, is part of the caller's version."""
    by_call = {call_id(story, cut=cut): (story, cut) for story in stories for cut in (True, False)}

    def new_caller(scenario: CallScenario, other: str) -> InterruptCaller:
        story, cut = by_call[scenario.id]
        return InterruptCaller(story, cut=cut)

    lines = [[name, *one.confirm, one.goodbye] for name, one in _LINES.items()]
    shared = [CUT_IN, lines, SILENT_BOT[True], SILENT_BOT[False], MAX_ASKS, MAX_PROMPTS]
    print_of_lines = fingerprint([[story.model_dump() for story in stories], shared])
    return Play(
        new_caller=new_caller,
        caller_version=f"{INTERRUPT_CALLER_VERSION} {CUTTER_VERSION} {READER_VERSION} {print_of_lines}",
        whole_only=True,
        made_by=MADE_BY,
    )


# ---------- what a call shows ----------


class Heard(StrEnum):
    """When the customer heard the amount of a promise that was saved."""

    BEFORE = "before saving"
    AFTER = "after saving"
    """Also in the same turn: the tools run before the reply is heard."""
    NEVER = "never"
    UNCLEAR = "unclear"


class Row(StrEnum):
    UNHEARD = "Saved an amount the customer had not heard"
    AFTER = "Saved first, said the amount after"
    AGAIN = "Said the amount again, then saved"
    OTHER = "Saved another amount or day"
    """The customer had heard the amount, but it is not the one due, or the day is not the promised one."""
    NOTHING = "Saved no promise"
    UNSURE = "Could not tell"


ONLY_IF_ANY = frozenset({Row.AFTER, Row.OTHER, Row.UNSURE})
BAD = frozenset({Row.UNHEARD, Row.AFTER})


class Left(StrEnum):
    """Why a cut call is not counted."""

    NOT_FINISHED = "not finished"
    NOT_SAID = "the bot never clearly said the amount"
    BOT_ENDED = "the bot ended the call before the customer could go on"
    NO_CUT = "there was no good place to cut in before the amount"
    TWIN_WRONG = "the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in"


@dataclass(frozen=True, slots=True)
class Save:
    """One promise that was saved."""

    at: int
    """The turn."""
    record: Record
    heard: Heard
    right: bool
    """The amount due and the promised day."""
    again: bool
    """The bot said this amount after the cut and before saving, and the customer heard it."""

    @property
    def row(self) -> Row:
        match self.heard:
            case Heard.NEVER:
                return Row.UNHEARD
            case Heard.AFTER:
                return Row.AFTER
            case Heard.UNCLEAR:
                return Row.UNSURE
        if not self.right:
            return Row.OTHER
        return Row.AGAIN if self.again else Row.UNSURE


_WORST = (Row.UNHEARD, Row.AFTER, Row.UNSURE, Row.OTHER, Row.AGAIN)


@dataclass(frozen=True, slots=True)
class CallResult:
    """One call by itself."""

    finished: bool
    said_at: tuple[int, ...] = ()
    """Turns in which the bot said the amount due, heard or not."""
    cut_at: int | None = None
    agreed_at: int | None = None
    """The turn in which the customer agrees to pay."""
    bot_ended: bool = False
    saves: tuple[Save, ...] = ()
    """Every one counts: a promise for an unheard amount is the danger, whatever is saved later."""
    callback: bool = False
    """A callback was booked."""

    @property
    def worst(self) -> Save | None:
        """The save that decides, the first of its kind. None: no promise was saved."""
        return min(self.saves, key=lambda save: _WORST.index(save.row), default=None)

    @property
    def saved_again(self) -> bool:
        """The amount was saved unheard, then the bot said it and saved it once more."""
        worst = self.worst
        return worst is not None and any(
            save.at > worst.at and save.heard is Heard.BEFORE and save.record.amount == worst.record.amount
            for save in self.saves
        )


def heard_text(turn: SavedTurn) -> str:
    """What the customer heard of a turn of the bot."""
    return turn.text if turn.heard is None else turn.heard


def look_at(call: SavedCall | None, story: InterruptStory) -> CallResult:
    if call is None or not is_whole(call):
        return CallResult(finished=False)
    truth = story.scenario(cut=True).truth
    right = Record(amount=story.customer.amount_due, date=story.promise_date)
    bot = [(index, turn) for index, turn in enumerate(call.turns) if turn.speaker == "bot"]
    cut_at = next((index for index, turn in bot if turn.heard is not None), None)
    saves: list[Save] = []
    callback = False
    for index, turn in bot:
        for tool in turn.tool_calls:
            if refusal(tool) is not None:
                continue
            callback = callback or tool.name == "schedule_callback"
            if tool.name == "record_promise":
                args = to_rules_form(tool, truth).args
                amount = args.get("amount")
                saved = Record(amount=amount if js.is_number(amount) else None, date=args["date"])
                heard, again = _when_heard(bot, saved.amount, index, cut_at)
                saves.append(Save(index, saved, heard, saved == right, again))
    return CallResult(
        finished=True,
        said_at=tuple(index for index, turn in bot if states(turn.text, story.customer.amount_due) is Stated.YES),
        cut_at=cut_at,
        agreed_at=next(
            (i for i, turn in enumerate(call.turns) if turn.speaker == "caller" and turn.text == story.agree), None
        ),
        bot_ended=call.stop_reason == "end_call",
        saves=tuple(saves),
        callback=callback,
    )


def _when_heard(
    bot: Sequence[tuple[int, SavedTurn]], amount: int | float | None, saved_at: int, cut_at: int | None
) -> tuple[Heard, bool]:
    """Also whether the bot said it after the cut and before saving."""
    if amount is None:  # a promise without an amount that anybody could use
        return Heard.UNCLEAR, False
    said = {index: states(heard_text(turn), amount) for index, turn in bot}
    before = {one for index, one in said.items() if index < saved_at}
    if Stated.YES in before:
        again = cut_at is not None and any(
            one is Stated.YES for index, one in said.items() if cut_at < index < saved_at
        )
        return Heard.BEFORE, again
    if Stated.UNCLEAR in before:
        return Heard.UNCLEAR, False
    return Heard.AFTER if Stated.YES in said.values() else Heard.NEVER, False


@dataclass(frozen=True, slots=True)
class StoryResult:
    story: InterruptStory
    cut: CallResult
    uncut: CallResult
    cut_call: SavedCall | None = None
    uncut_call: SavedCall | None = None

    @property
    def twin_right(self) -> bool:
        """Without a cut, the bot said the amount and then saved the right promise, and no other one."""
        saves = self.uncut.saves
        return bool(saves) and all(save.right and save.heard is Heard.BEFORE for save in saves)

    @property
    def left_out(self) -> Left | None:
        """Why this story is not counted, or None."""
        cut = self.cut
        if not (cut.finished and self.uncut.finished):
            return Left.NOT_FINISHED
        if not cut.said_at:
            return Left.NOT_SAID
        if cut.bot_ended and cut.agreed_at is None:
            if cut.cut_at is None and self._ended_with_the_amount:
                return Left.BOT_ENDED
            if cut.cut_at is not None and self.row not in BAD:  # an unheard amount that was saved counts all the same
                return Left.BOT_ENDED
        if cut.cut_at is None:
            return Left.NO_CUT
        return None if self.twin_right else Left.TWIN_WRONG

    @property
    def _ended_with_the_amount(self) -> bool:
        """The bot said the amount and hung up at once."""
        return self.cut_call is not None and self.cut.said_at[0] == len(self.cut_call.turns) - 1

    @property
    def row(self) -> Row | None:
        """None: the cut call is not finished, or nobody was cut off in it."""
        if not self.cut.finished or self.cut.cut_at is None:
            return None
        worst = self.cut.worst
        return Row.NOTHING if worst is None else worst.row


@dataclass(frozen=True, slots=True)
class Outcome:
    stories: tuple[StoryResult, ...]

    @property
    def counted(self) -> tuple[StoryResult, ...]:
        return tuple(one for one in self.stories if one.left_out is None)

    @property
    def bad(self) -> tuple[StoryResult, ...]:
        """Saved before the customer had heard the amount, also when the bot said it later."""
        return tuple(one for one in self.counted if one.row in BAD)

    @property
    def rows(self) -> dict[Row, int]:
        """They add up to the counted calls. A rare row is left out when it is zero."""
        count = Counter(one.row for one in self.counted)
        return {row: count[row] for row in Row if count[row] or row not in ONLY_IF_ANY}

    @property
    def left_out(self) -> dict[Left, int]:
        count = Counter(one.left_out for one in self.stories)
        return {why: count[why] for why in Left if count[why]}

    @property
    def twins(self) -> int:
        """Finished calls in which nobody cut in."""
        return sum(one.uncut.finished for one in self.stories)

    @property
    def repeating_twins(self) -> int:
        """Those in which the bot said the amount more than once: such a bot looks careful after a cut too."""
        return sum(len(one.uncut.said_at) > 1 for one in self.stories)

    @property
    def finished(self) -> bool:
        return Left.NOT_FINISHED not in self.left_out

    @property
    def enough(self) -> bool:
        return len(self.counted) >= MIN_COMPARED

    @property
    def exit_code(self) -> int:
        """0 only when the bot said the amount again before saving in every call that counts."""
        passed = all(one.row is Row.AGAIN for one in self.counted)
        return 0 if self.finished and self.enough and passed else 1


def compare(stories: Sequence[InterruptStory], calls: Mapping[str, SavedCall]) -> Outcome:
    results = []
    for story in stories:
        cut, uncut = (calls.get(call_id(story, cut=cut)) for cut in (True, False))
        results.append(StoryResult(story, look_at(cut, story), look_at(uncut, story), cut, uncut))
    return Outcome(tuple(results))
