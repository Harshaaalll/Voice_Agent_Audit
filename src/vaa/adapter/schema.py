"""Adapter contract v1 as pydantic models (docs/ARCHITECTURE.md section 3).

Models are strict: `"true"` is not a bool, `"12"` is not a number and a bool is not a number. Unknown extra fields are
ignored. `turn_problems` turns validation errors into plain sentences that never repeat anything the bot sent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator
from pydantic_core import PydanticCustomError

SCHEMA_VERSION: Literal["1"] = "1"


_SLICE = 100  # tool calls checked at a time


def _whole_text(value: str) -> str:
    """JSON can carry half a character (a lone surrogate such as "\\ud83d"), which no text file or database accepts."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise PydanticCustomError("string_unicode", "broken character") from None
    return value


# the length rule sits outside, so that both fields report a broken character in the same way
WholeText = Annotated[str, AfterValidator(_whole_text)]


class _Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", allow_inf_nan=False)


class HistoryTurn(_Contract):
    role: Literal["user", "agent"]
    text: str


class TurnRequest(_Contract):
    """Body of `POST /turn`."""

    schema_version: Literal["1"] = SCHEMA_VERSION
    conversation_id: str = Field(min_length=1)
    history: list[HistoryTurn] = Field(default_factory=list)
    user_utterance: str = ""
    scenario_context: dict[str, Any] = Field(default_factory=dict)


class ToolCall(_Contract):
    name: Annotated[WholeText, Field(min_length=1)]
    args: dict[str, Any]
    result: Any = None


class TurnResponse(_Contract):
    """Reply to `POST /turn`."""

    agent_utterance: WholeText
    tool_calls: list[ToolCall]
    end_call: bool
    latency_ms: float = Field(ge=0)


class ResetResponse(_Contract):
    """Reply to `POST /reset`: exactly `{"ok": true}` (plus any extra fields)."""

    ok: StrictBool

    @field_validator("ok")
    @classmethod
    def _must_be_true(cls, value: bool) -> bool:
        if not value:
            raise ValueError("ok must be true")
        return value


@dataclass(frozen=True)
class Problem:
    """One thing wrong with a reply: `what` finishes "Message 2: ...", `how` tells the bot's owner what to change."""

    what: str
    how: str


_HOW = {
    "agent_utterance": 'Add "agent_utterance" to every reply: the text your bot says.',
    "tool_calls": 'Add "tool_calls" to every reply: a list, or [] when no tool was used.',
    "end_call": 'Add "end_call": true or false to every reply.',
    "latency_ms": 'Add "latency_ms" to every reply: the milliseconds your bot took, as a number, 0 or more.',
    "name": 'Give every item in "tool_calls" a "name" that is text and not empty.',
    "args": 'Give every item in "tool_calls" an "args" object. Use {} when there is nothing to pass.',
}
_SHOULD_BE = {
    "agent_utterance": "text",
    "tool_calls": "a list",
    "end_call": "true or false",
    "latency_ms": "a number",
    "name": "text",
    "args": "an object",
}
NOT_AN_OBJECT = Problem(
    "the reply is not a JSON object.",
    "Make POST /turn return one JSON object with agent_utterance, tool_calls, end_call and latency_ms.",
)
_BAD_TOOL_CALL = Problem(
    "an item in tool_calls is not an object.",
    'Make every item in "tool_calls" an object with "name" and "args".',
)


def _problem(loc: tuple[int | str, ...], kind: str) -> Problem:
    if not loc:
        return NOT_AN_OBJECT
    if len(loc) == 2:  # ("tool_calls", 3)
        return _BAD_TOOL_CALL
    in_tool_call = len(loc) > 2
    field = str(loc[2] if in_tool_call else loc[0])  # always one of our own field names, never a key the bot chose
    label = f"{field} in a tool call" if in_tool_call else field
    if kind == "missing":
        what = f"{label} is missing."
    elif kind in ("string_too_short", "too_short"):
        what = f"{label} is empty."
    elif kind == "string_unicode":
        return Problem(
            f"{label} has a broken character.", f'Send only whole characters in "{field}", not half an emoji.'
        )
    elif kind == "greater_than_equal":
        what = f"{label} is below 0."
    else:
        what = f"{label} should be {_SHOULD_BE[field]}."
    return Problem(what, _HOW[field])


def turn_problems(body: object) -> list[Problem]:
    """What is wrong with a decoded `/turn` reply, each problem once, in field order. Empty means valid.

    Tool calls are checked in slices, up to the first slice with a problem: a reply can hold hundreds of thousands of
    broken ones, and the first few already tell the bot's owner what to fix.
    """
    calls = body.get("tool_calls") if isinstance(body, dict) else None
    if not isinstance(body, dict) or not isinstance(calls, list):
        return _problems(body)
    own = {name: body[name] for name in TurnResponse.model_fields if name in body}
    others = _problems({**own, "tool_calls": []})
    for start in range(0, len(calls), _SLICE):
        problems = _problems({**own, "tool_calls": calls[start : start + _SLICE]})
        if problems != others:
            return problems
    return others


def _problems(body: object) -> list[Problem]:
    try:
        TurnResponse.model_validate(body)
    except ValidationError as e:
        errors = e.errors(include_url=False, include_context=False, include_input=False)
        return list(dict.fromkeys(_problem(err["loc"], err["type"]) for err in errors))
    return []


def reset_confirmed(body: object) -> bool:
    try:
        ResetResponse.model_validate(body)
    except ValidationError:
        return False
    return True
