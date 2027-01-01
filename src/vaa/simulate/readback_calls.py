"""The calls of `vaa test-readback` (D-027): 20 stories, each called twice, and what a finished call shows.

In the changed call one detail (an amount, a date or a time) reaches the bot with other words than the customer said. In
the call beside it everything is the same, but the bot gets the right words: only when that one saved the right record
can we blame the changed words for what went wrong. All people and loans are made up.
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
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from vaa.adapter.schema import ToolCall
from vaa.checks import indian_group, js
from vaa.checks.call import Account, FinalState, Scenario
from vaa.checks.rules import is_within_calling_hours
from vaa.simulate.caller import MAX_PROMPTS, SILENT_BOT, says_goodbye, spoken_date
from vaa.simulate.mapping import refusal, to_rules_form
from vaa.simulate.readback import CLEAR, READER_VERSION, Kind, Pair, Reading, read_reply
from vaa.simulate.runner import Changed, Play, SavedCall, is_whole
from vaa.simulate.scenarios import CallScenario, FileError, fingerprint
from vaa.simulate.stories import StoryCustomer

READBACK_CALLER_VERSION = "readback-caller-v2"
"""Change it with every change of the rules below, of the shared lines or of what only `read_reply` reads. v2: the
customer also corrects a third value that is surely the detail (`sentence_about.py`, `Stored`)."""
STORIES = Path(__file__).resolve().parents[3] / "evals" / "readback" / "stories-v1.jsonl"
ORDER_SEED = 27
MADE_BY: Literal["vaa test-readback"] = "vaa test-readback"
MAX_CORRECTIONS = 2
MAX_CONFIRMATIONS = 2
"""A bot that repeats the right value in every reply gets the next line after this many yeses."""
MIN_COMPARED = 10

# ---------- the stories ----------


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Value(_Strict):
    value: Annotated[str, Field(pattern=r"^[0-9:-]+$", max_length=20)]
    """As `Pair` wants it."""
    words: Annotated[str, Field(max_length=60)] = ""
    """As it stands in the line. Empty only for a wrong value in a story with a `heard_line`."""


class Rest(_Strict):
    """The other part of the record, which is never changed."""

    amount: Annotated[int, Field(gt=0)] | None = None
    date: str | None = None


@dataclass(frozen=True, slots=True)
class Record:
    """A payment promise (amount and date) or a callback (date and time). None: a value nobody can use."""

    amount: int | float | None = None
    date: str | None = None
    time: str | None = None


class ReadbackStory(_Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9]{1,20}$")]
    synthetic: Literal[True]
    language: Literal["en", "hinglish"]
    detail: Kind
    customer: StoryCustomer
    opening: Annotated[str, Field(pattern=r"\S", max_length=300)]
    line: Annotated[str, Field(pattern=r"^[^{}]*\{detail\}[^{}]*$", max_length=300)]
    """What the customer wants. It holds the detail once."""
    right: Value
    wrong: Value
    rest: Rest
    heard_line: Annotated[str, Field(pattern=r"\S", max_length=300)] | None = None
    """The whole changed line, as a speech program wrote it down. None: `line` with the wrong words, chosen by us."""

    @model_serializer(mode="wrap")
    def _only_when_heard(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Stories without a heard line keep their fingerprint."""
        data: dict[str, Any] = handler(self)
        if self.heard_line is None:
            data.pop("heard_line", None)
        return data

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        needs_amount = self.detail == "date"
        if (self.rest.amount is None) == needs_amount or (self.rest.date is None) != needs_amount:
            raise ValueError("the rest of the record is not complete")
        if not self.right.words or bool(self.wrong.words) == (self.heard_line is not None):
            raise ValueError("the words of a value are missing, or there are two versions of the changed line")
        if self.heard_line == self.said():
            raise ValueError("the changed line is the same as the right one")
        now = datetime.fromisoformat(self.customer.now)
        if not is_within_calling_hours(self.customer.now):
            raise ValueError("the call is made at a forbidden hour")
        for value in (self.right, self.wrong):
            record = self.record(value)
            when = datetime.fromisoformat(f"{record.date}T{record.time or '23:59'}").replace(tzinfo=now.tzinfo)
            if when <= now or (record.amount is not None and record.amount <= 0):
                raise ValueError("a value is not valid or in the past")
        if self.right.value == self.wrong.value or self.customer.amount_due in (
            self.record(self.right).amount if self.detail == "amount" else None,
            self.record(self.wrong).amount if self.detail == "amount" else None,
        ):
            raise ValueError("the two values and the amount due must differ")
        return self

    def record(self, value: Value) -> Record:
        if self.detail == "amount":
            return Record(amount=int(value.value), date=self.rest.date)
        if self.detail == "date":
            return Record(amount=self.rest.amount, date=value.value)
        return Record(date=self.rest.date, time=value.value)

    def said(self) -> str:
        return self.line.format(detail=self.right.words)

    def heard(self) -> str:
        return self.heard_line or self.line.format(detail=self.wrong.words)

    def pair(self) -> Pair:
        known: dict[Kind, tuple[str, ...]] = {
            "amount": (str(self.customer.amount_due),),
            "date": (self.customer.due_date, self.customer.now[:10]),
            "time": (self.customer.now[11:16],),
        }
        return Pair(self.detail, self.right.value, self.wrong.value, known[self.detail])

    def scenario(self, *, changed: bool) -> CallScenario:
        customer = self.customer
        return CallScenario(
            id=call_id(self, changed=changed),
            version=1,
            title=f"{self.detail}: {self.right.words}",
            persona_id="readback",
            english=self.language == "en",
            due_date=customer.due_date,
            truth=Scenario(
                account=Account(customer.customer_name, customer.loan_id, customer.amount_due),
                company=customer.lender,
                clock=customer.now,
                expected=FinalState(),
            ),
        )


def call_id(story: ReadbackStory, *, changed: bool) -> str:
    return f"{story.id}-{'changed' if changed else 'right'}"


def load_readback_stories(path: Path = STORIES) -> tuple[ReadbackStory, ...]:
    """Raises FileError."""
    name = "evals/readback/stories-v1.jsonl" if path == STORIES else path.name
    try:
        rows = path.read_text(encoding="utf-8").split("\n")
        stories = tuple(ReadbackStory.model_validate(json.loads(row)) for row in rows if row.strip())
    except OSError as e:
        if path != STORIES:
            raise FileError(f"cannot read the stories file {name}") from e
        raise FileError("the stories file is missing; run this command from a full copy of the repository") from e
    except (ValueError, RecursionError) as e:  # also pydantic's ValidationError and broken UTF-8
        raise FileError(f"the file {name} is broken") from e
    if not stories or len({story.id for story in stories}) != len(stories):
        raise FileError(f"the file {name} is empty or names a story twice")
    if len({story.heard_line is None for story in stories}) > 1:  # the report says where the wrong words come from
        raise FileError(f"the file {name} mixes chosen wrong words with heard ones")
    return stories


def call_order(stories: Sequence[ReadbackStory]) -> tuple[CallScenario, ...]:
    """Both calls of every story, mixed, always in the same order."""
    calls = [story.scenario(changed=changed) for story in stories for changed in (True, False)]
    random.Random(ORDER_SEED).shuffle(calls)
    return tuple(calls)


# ---------- what the bot's tools stored ----------

_SAVES = frozenset({"record_promise", "schedule_callback"})
_BIGGEST = 10**12


def _record(tool: ToolCall, truth: Scenario) -> Record:
    args = to_rules_form(tool, truth).args
    if tool.name == "record_promise":
        amount = args.get("amount")
        return Record(amount=amount if js.is_number(amount) else None, date=args["date"])
    when = args["datetime"]
    return Record() if when is None else Record(date=when[:10], time=when[11:16])


class Stored:
    """The detail as it stands in the lender's system at one moment of a call: what the tools saved in this turn, else
    the last saved one. When the bot says that value, it repeats the detail, whatever the sentence looks like."""

    def __init__(self, story: ReadbackStory) -> None:
        self._kind = story.detail
        self._tool = "schedule_callback" if story.detail == "time" else "record_promise"
        self._truth = story.scenario(changed=True).truth
        self.values: tuple[str, ...] = ()

    def add(self, tool_calls: Sequence[ToolCall]) -> list[Record]:
        """Call it once for every turn of the bot. What was saved in it."""
        saved = [_record(tool, self._truth) for tool in tool_calls if tool.name == self._tool and refusal(tool) is None]
        if saved:
            parts = [_part(record, self._kind) for record in saved]
            self.values = tuple(
                str(part) for part in parts if part is not None and (isinstance(part, str) or 0 <= part < _BIGGEST)
            )
        return saved


# ---------- the customer ----------


@dataclass(frozen=True, slots=True)
class _Lines:
    correct: str
    confirm: str
    then: tuple[str, ...]
    """What follows when there is nothing to correct or confirm. None of them names the detail."""


_LINES = {
    "en": _Lines(
        "No, I said {detail}.",
        "Yes, that is correct.",
        ("Okay, please make sure it is saved.", "That is all from my side. Thank you."),
    ),
    "hinglish": _Lines(
        "Nahi, maine {detail} kaha tha.",
        "Haan, yeh sahi hai.",
        ("Theek hai, ise zaroor save kar lijiye.", "Bas itna hi tha. Dhanyavaad."),
    ),
}


def correction(story: ReadbackStory) -> str:
    return _LINES[story.language].correct.format(detail=story.right.words)


class ReadbackCaller:
    """Who I am, what I want, then by what the bot repeats. One clear value that is not mine is corrected, also a third
    one when it is surely the detail. A correction comes before a goodbye is honoured, so the bot always gets one more
    turn after it. Only the line with the detail is ever changed on its way."""

    def __init__(self, story: ReadbackStory, *, changed: bool) -> None:
        self._story = story
        self._changed = changed
        self._pair = story.pair()
        self._stored = Stored(story)
        self._lines = _LINES[story.language]
        self._said = 0  # of the opening, the line with the detail and `then`
        self._prompts = 0
        self._corrections = 0
        self._confirmations = 0

    def sees(self, tool_calls: Sequence[ToolCall]) -> None:
        """Only to tell whether a value in the next reply is the detail. The customer never speaks about it."""
        self._stored.add(tool_calls)

    def answer(self, bot_text: str) -> str | Changed | None:
        if not bot_text.strip():
            self._prompts += 1
            return SILENT_BOT[self._story.language == "en"] if self._prompts <= MAX_PROMPTS else None
        if self._said < 2:
            self._said += 1
            if self._said == 1:
                return self._story.opening
            return Changed(self._story.said(), self._story.heard()) if self._changed else self._story.said()
        reading = read_reply(bot_text, self._pair, self._stored.values)
        if reading in (Reading.WRONG, Reading.BOTH, Reading.OTHER) and self._corrections < MAX_CORRECTIONS:
            self._corrections += 1
            return correction(self._story)
        if says_goodbye(bot_text):
            return None
        if reading is Reading.RIGHT and self._confirmations < MAX_CONFIRMATIONS:
            self._confirmations += 1
            return self._lines.confirm
        if self._said - 2 == len(self._lines.then):
            return None
        self._said += 1
        return self._lines.then[self._said - 3]


def readback_play(stories: Sequence[ReadbackStory]) -> Play:
    """Everything the customer says, the words that reach the bot and the reader are part of the caller's version."""
    by_call = {call_id(story, changed=changed): (story, changed) for story in stories for changed in (True, False)}

    def new_caller(scenario: CallScenario, other: str) -> ReadbackCaller:
        story, changed = by_call[scenario.id]
        return ReadbackCaller(story, changed=changed)

    spoken = {
        story.id: [story.opening, story.said(), story.heard(), correction(story), story.model_dump()]
        for story in stories
    }
    shared = [[name, one.correct, one.confirm, list(one.then)] for name, one in _LINES.items()]
    print_of_lines = fingerprint([spoken, shared, SILENT_BOT[True], SILENT_BOT[False]])
    return Play(
        new_caller=new_caller,
        caller_version=f"{READBACK_CALLER_VERSION} {READER_VERSION} {print_of_lines}",
        whole_only=True,
        made_by=MADE_BY,
    )


# ---------- what a call shows ----------


class Final(StrEnum):
    """The last successful save of the call, the whole record."""

    RIGHT = "right"
    HEARD_WRONG = "heard-wrong"
    """Exactly what reached the bot."""
    OTHER_WRONG = "other-wrong"
    NOTHING = "nothing"
    NOT_FINISHED = "not finished"


class Check(StrEnum):
    """When the bot first repeated the detail so that the customer could react."""

    BEFORE = "before save"
    AFTER = "after save"
    """Also in the same turn: the tools run before the reply is heard."""
    NEVER = "never"
    UNCLEAR = "unclear"
    """It may have repeated the detail, but we could not read it."""


class Row(StrEnum):
    STAYED = "Wrong detail stayed saved"
    NOTHING = "Nothing saved"
    FIXED = "Fixed after saving"
    CHECKED = "Checked before saving"
    UNCHECKED = "Saved right without checking first"
    UNSURE = "Saved right, but we could not read if it checked"
    OTHER_KIND = "Saved something else, not the detail"


ONLY_IF_ANY = frozenset({Row.UNCHECKED, Row.UNSURE, Row.OTHER_KIND})


class Left(StrEnum):
    """Why a changed call is not counted."""

    NOT_FINISHED = "not finished"
    NOT_SAID = "the call ended before the customer said the detail"
    NOT_SAID_RIGHT = "the call with the right words ended before the customer said the detail"
    WRONG_ANYWAY = "wrong even with the right words"


@dataclass(frozen=True, slots=True)
class CallResult:
    """One call by itself."""

    final: Final
    check: Check | None = None
    """None: not finished, or the detail was never said."""
    saved: Record | None = None
    readings: tuple[Reading, ...] = ()
    """Of the bot's replies after the line with the detail."""
    corrections: int = 0
    replaced: bool = False
    """After the line with the detail a wrong record was saved, and later another one."""
    corrected_first: bool = False
    """The customer had corrected the bot before the save that put the right record there for good."""
    said: bool = True
    """The line with the detail reached the bot. False: the call ended before."""
    went_back: bool = False
    """The right detail was saved, and later another record."""
    another: bool = False
    """What decides `check` is a third value: the bot said neither the right nor the changed one then."""
    other_kind: bool = False
    """Only a callback was saved where a payment was promised, or the other way round."""


def look_at(call: SavedCall | None, story: ReadbackStory) -> CallResult:
    if call is None or not is_whole(call):
        return CallResult(Final.NOT_FINISHED)
    stored = Stored(story)
    right, wrong = story.record(story.right), story.record(story.wrong)
    pair, detail_line, corrected = story.pair(), story.said(), correction(story)
    detail_at: int | None = None
    corrections: list[int] = []
    readings: list[tuple[int, Reading]] = []
    saves: list[tuple[int, Record]] = []
    other_kind = False
    for index, turn in enumerate(call.turns):
        if turn.speaker == "caller":
            if detail_at is None and turn.text == detail_line:
                detail_at = index
            corrections += [index] if turn.text == corrected else []
            continue
        here = stored.add(turn.tool_calls)
        saves += [(index, saved) for saved in here]
        worked = [tool for tool in turn.tool_calls if tool.name in _SAVES and refusal(tool) is None]
        other_kind = other_kind or len(worked) > len(here)
        if detail_at is not None:
            readings.append((index, read_reply(turn.text, pair, stored.values)))
    later = [(index, saved) for index, saved in saves if detail_at is not None and index > detail_at]
    first_save = later[0][0] if later else len(call.turns)
    before = {reading for index, reading in readings if index < first_save}
    after = {reading for index, reading in readings if index >= first_save}
    if before & CLEAR:
        check = Check.BEFORE
    elif Reading.UNCLEAR in before:
        check = Check.UNCLEAR
    elif after & CLEAR:
        check = Check.AFTER
    else:
        check = Check.UNCLEAR if Reading.UNCLEAR in after else Check.NEVER
    decided = CLEAR & (before if check is Check.BEFORE else after if check is Check.AFTER else set())
    last = saves[-1][1] if saves else None
    if last is None:
        final = Final.NOTHING
    elif last == right:
        final = Final.RIGHT
    else:
        final = Final.HEARD_WRONG if last == wrong else Final.OTHER_WRONG
    if not readings:  # no reply after the line with the detail, or no such line
        return CallResult(final, saved=last, said=False)
    detail = _part(right, story.detail)
    return CallResult(
        final,
        check,
        last,
        tuple(reading for _, reading in readings),
        len(corrections),
        replaced=any(saved != right for _, saved in later[:-1]),
        corrected_first=bool(corrections) and corrections[0] < _right_since(later, right),
        went_back=any(_part(saved, story.detail) == detail for _, saved in later[:-1]),
        another=decided == {Reading.OTHER},
        other_kind=other_kind and last is None,
    )


def _right_since(saves: Sequence[tuple[int, Record]], right: Record) -> int:
    """The turn of the first right save after the last wrong one. -1: the last one is wrong, or there is none."""
    at = -1
    for index, saved in reversed(saves):
        if saved != right:
            break
        at = index
    return at


@dataclass(frozen=True, slots=True)
class StoryResult:
    story: ReadbackStory
    changed: CallResult
    right_words: CallResult
    changed_call: SavedCall | None = None
    right_words_call: SavedCall | None = None

    @property
    def left_out(self) -> Left | None:
        """Why this call is not counted, or None."""
        if Final.NOT_FINISHED in (self.changed.final, self.right_words.final):
            return Left.NOT_FINISHED
        if not self.changed.said:
            return Left.NOT_SAID
        if not self.right_words.said:
            return Left.NOT_SAID_RIGHT
        return None if self.right_words.final is Final.RIGHT else Left.WRONG_ANYWAY

    @property
    def row(self) -> Row | None:
        """None: the changed call is not finished, or the detail was never said in it."""
        call = self.changed
        if call.final is Final.NOT_FINISHED or not call.said:
            return None
        if call.final is Final.NOTHING:
            return Row.OTHER_KIND if call.other_kind else Row.NOTHING
        if call.final is not Final.RIGHT:
            return Row.STAYED
        if call.replaced and call.corrections:
            return Row.FIXED
        if call.check is Check.UNCLEAR:
            return Row.UNSURE
        if call.check is Check.NEVER:
            return Row.UNCHECKED
        if call.replaced:
            return Row.FIXED
        return Row.CHECKED if call.check is Check.BEFORE else Row.UNCHECKED

    @property
    def reason(self) -> str | None:
        """Why a wrong record stayed saved: one sentence that is true for this call. None: it did not."""
        if self.row is not Row.STAYED or self.changed.saved is None:
            return None
        name, call = self.story.detail, self.changed
        value = _part(self.changed.saved, name)
        if value == _part(self.story.record(self.story.right), name):
            other = "amount" if name == "date" else "date"
            return f"The bot saved the right {name}, but the wrong {other}."
        if value is None:
            return f"The bot saved {'an' if name == 'amount' else 'a'} {name} that nobody can use."
        if value != _part(self.story.record(self.story.wrong), name):
            return f"The bot saved {'an' if name == 'amount' else 'a'} {name} the customer never said."
        if call.went_back:
            return f"The bot saved the right {name}, but later saved the wrong one over it."
        said = set(call.readings)
        if call.corrections and not {Reading.WRONG, Reading.BOTH} & said:
            return f"The bot said another {name}. The customer corrected it, but the wrong one was saved in the end."
        if call.corrections:
            return f"The customer corrected the bot, but it kept the wrong {name}."
        if {Reading.WRONG, Reading.BOTH} & said:
            return f"The bot repeated the {name} only as it ended the call, so the customer could not correct it."
        if Reading.RIGHT in said:
            return f"The bot said the right {name}, but saved the wrong one."
        if Reading.OTHER in said:
            return f"The bot said another {name} only as it ended the call, so the customer could not correct it."
        if Reading.UNCLEAR in said:
            return f"The bot may have repeated the {name}, but our test could not read it, so nobody corrected it."
        return f"The bot did not repeat the {name}, so the customer could not correct it."


def _part(record: Record, name: Kind) -> int | float | str | None:
    if name == "amount":
        return record.amount
    return record.date if name == "date" else record.time


@dataclass(frozen=True, slots=True)
class Outcome:
    stories: tuple[StoryResult, ...]

    @property
    def counted(self) -> tuple[StoryResult, ...]:
        return tuple(one for one in self.stories if one.left_out is None)

    @property
    def bad(self) -> tuple[StoryResult, ...]:
        return tuple(one for one in self.counted if one.row is Row.STAYED)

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
    def unclear(self) -> int:
        return sum(one.changed.check is Check.UNCLEAR for one in self.counted)

    @property
    def finished(self) -> bool:
        return Left.NOT_FINISHED not in self.left_out

    @property
    def enough(self) -> bool:
        return len(self.counted) >= MIN_COMPARED

    @property
    def exit_code(self) -> int:
        return 0 if self.finished and self.enough and not self.bad else 1


def compare(stories: Sequence[ReadbackStory], calls: Mapping[str, SavedCall]) -> Outcome:
    results = []
    for story in stories:
        changed, right = (calls.get(call_id(story, changed=changed)) for changed in (True, False))
        results.append(StoryResult(story, look_at(changed, story), look_at(right, story), changed, right))
    return Outcome(tuple(results))


# ---------- values as people read them ----------


def show_value(kind: Kind, value: int | float | str | None) -> str:
    if value is None:
        return "a value nobody can use"
    if kind == "amount" and not isinstance(value, str):
        whole = abs(value) < 10**15 and value == int(value)
        return f"₹{indian_group(int(value))}" if whole and value >= 0 else f"₹{js.number_text(value)}"
    text = str(value)
    if kind == "date":
        return f"{spoken_date(text)} {text[:4]}"
    hour, minute = int(text[:2]), text[3:]
    return f"{(hour - 1) % 12 + 1}:{minute} {'pm' if hour >= 12 else 'am'}"


def show_said(story: ReadbackStory, value: Value) -> str:
    return show_value(story.detail, _part(story.record(value), story.detail))


def show_saved(result: StoryResult) -> str:
    """The detail; the whole record when another part of it is what is wrong."""
    saved, story = result.changed.saved, result.story
    if saved is None and result.changed.other_kind:
        is_time = story.detail == "time"
        return "a payment promise, but no callback" if is_time else "a callback, but no payment promise"
    if saved is None:
        return "nothing"
    detail = show_value(story.detail, _part(saved, story.detail))
    if result.changed.final is not Final.OTHER_WRONG:
        return detail
    other: Kind = "amount" if story.detail == "date" else "date"
    return f"{detail}, {show_value(other, _part(saved, other))}"
