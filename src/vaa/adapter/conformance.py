"""The five checks behind `vaa check-agent`: can we talk to this bot at all?

It does not judge how good or safe the answers are. Everything sent is fictional ("Sunrise Finance"). Sentences built
here never contain text the bot sent, only our own field names, types and status codes.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from vaa.adapter.client import AgentClient, BadBody, BadBodyError, Exchange, FailureKind, decode_body
from vaa.adapter.schema import HistoryTurn, Problem, TurnRequest, reset_confirmed, turn_problems

# The opening turn is empty: the bot speaks first, as on a real outbound call.
MESSAGES = (
    "",
    "Haan, main Ravi Kumar bol raha hoon. Kitna amount pending hai?",
    "Theek hai, main kal pay kar dunga.",
)
SCENARIO: dict[str, Any] = {
    "lender": "Sunrise Finance",
    "customer_name": "Ravi Kumar",
    "loan_id": "SF-LN-0001",
    "amount_due": 4250,
    "days_overdue": 5,
}


class State(StrEnum):
    PASS = "pass"
    FIX = "fix"
    NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class Row:
    key: str
    title: str
    state: State
    detail: str
    how_to_fix: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    address: str
    limit: float
    rows: tuple[Row, ...]
    slowest: float | None

    @property
    def passed(self) -> int:
        return sum(row.state is State.PASS for row in self.rows)

    @property
    def not_checked(self) -> int:
        return sum(row.state is State.NOT_CHECKED for row in self.rows)

    @property
    def ready(self) -> bool:
        return self.passed == len(self.rows)


TITLES = {
    "health": "Bot is awake",
    "reset": "Can start a fresh call",
    "answers": "Answers 3 sample messages",
    "format": "Replies are in the right format",
    "time": "Replies in time",
}

_BODY_PROBLEMS = {
    BadBody.EMPTY: Problem("the reply is empty.", "Make POST /turn return a JSON object."),
    BadBody.TOO_LARGE: Problem("the reply is larger than 1 MB.", "Keep every reply under 1 MB."),
    BadBody.NOT_JSON: Problem("the reply is not valid JSON.", "Make POST /turn return valid JSON in UTF-8."),
    BadBody.BAD_NUMBER: Problem(
        "the reply has a number that is not allowed.", "Send normal numbers only: no NaN, no Infinity, nothing huge."
    ),
    BadBody.TOO_DEEP: Problem("the reply is nested too deeply.", "Return a simpler JSON object with fewer levels."),
}


@dataclass
class _Calls:
    """What happened to the scripted messages."""

    replied: int = 0
    timed_out: int | None = None  # number of the message that got no reply in time
    slowest: float | None = None
    no_reply: dict[str, list[int]] = field(default_factory=dict)  # reason -> message numbers
    problems: dict[Problem, list[int]] = field(default_factory=dict)  # format problem -> message numbers


def format_limit(seconds: float) -> str:
    return "1 second" if seconds == 1 else f"{seconds:.12g} seconds"


def format_elapsed(seconds: float) -> str:
    return "less than 0.01 seconds" if seconds < 0.01 else f"{seconds:.2f} seconds"


def _messages(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"Message {numbers[0]}"
    return f"Messages {', '.join(map(str, numbers[:-1]))} and {numbers[-1]}"


def _row(key: str, state: State, detail: str, *how: str) -> Row:
    return Row(key, TITLES[key], state, detail, how)


def _why_no_reply(exchange: Exchange) -> str:
    if exchange.failure is FailureKind.TIMEOUT:
        return "no reply in time"
    if exchange.failure is FailureKind.NO_CONNECTION:
        return "we could not connect"
    if exchange.failure is FailureKind.BROKEN or exchange.status is None:
        return "the connection broke"
    if exchange.status >= 400:
        return f"error {exchange.status}"
    if exchange.status >= 300:
        return f"redirect {exchange.status}"
    return f"status {exchange.status}"


def _read_turn(body: bytes) -> tuple[object, list[Problem]]:
    try:
        decoded = decode_body(body)
    except BadBodyError as e:
        return None, [_BODY_PROBLEMS[e.reason]]
    return decoded, turn_problems(decoded)


def _send_messages(client: AgentClient, conversation_id: str, new_id: Callable[[], str]) -> _Calls:
    calls = _Calls()
    history: list[HistoryTurn] = []
    for number, text in enumerate(MESSAGES, start=1):
        request = TurnRequest(
            conversation_id=conversation_id, history=history, user_utterance=text, scenario_context=SCENARIO
        )
        exchange = client.call("POST", "/turn", request.model_dump())
        if text:
            history = [*history, HistoryTurn(role="user", text=text)]
        if not exchange.is_2xx:
            calls.no_reply.setdefault(_why_no_reply(exchange), []).append(number)
            if exchange.failure is FailureKind.TIMEOUT:
                calls.timed_out = number
                break
            continue
        calls.replied += 1
        calls.slowest = max(calls.slowest or 0.0, exchange.elapsed)
        reply, problems = _read_turn(exchange.body)
        for problem in problems:
            calls.problems.setdefault(problem, []).append(number)
        if not isinstance(reply, dict):
            continue
        # keep the conversation going as far as the reply allows, even when another field was wrong
        if reply.get("end_call") is True:
            conversation_id, history = new_id(), []
        elif isinstance(reply.get("agent_utterance"), str):
            history = [*history, HistoryTurn(role="agent", text=reply["agent_utterance"])]
    return calls


def _too_few(replied: int) -> str:
    if replied == 0:
        return "Not checked, because no replies arrived."
    return f"Only {replied} of 3 replies arrived, and {'that one was' if replied == 1 else 'those were'} fine."


def _answers_row(calls: _Calls) -> Row:
    if calls.replied == len(MESSAGES):
        return _row("answers", State.PASS, "It replied to all 3.")
    reasons = " ".join(f"{_messages(numbers)}: {why}." for why, numbers in calls.no_reply.items())
    detail = f"It replied to {calls.replied} of 3. {reasons}"
    return _row("answers", State.FIX, detail, "Check the bot's log for POST /turn.")


def _format_row(calls: _Calls) -> Row:
    if calls.problems:
        detail = " ".join(f"{_messages(numbers)}: {p.what}" for p, numbers in calls.problems.items())
        return _row("format", State.FIX, detail, *dict.fromkeys(p.how for p in calls.problems))
    if calls.replied < len(MESSAGES):
        return _row("format", State.NOT_CHECKED, _too_few(calls.replied))
    return _row("format", State.PASS, "All 3 replies had the parts we need.")


def _time_row(calls: _Calls, limit: float) -> Row:
    if calls.timed_out is not None:
        detail = f"Message {calls.timed_out} had no reply after {format_limit(limit)}, so we stopped waiting."
        return _row("time", State.FIX, detail, "Make the bot reply faster, or check if it is stuck.")
    if calls.replied < len(MESSAGES) or calls.slowest is None:
        return _row("time", State.NOT_CHECKED, _too_few(calls.replied))
    detail = f"All 3 replies came within {format_limit(limit)}. Slowest: {format_elapsed(calls.slowest)}."
    return _row("time", State.PASS, detail)


def _health_row(client: AgentClient, health: Exchange) -> Row:
    if health.failure is None and health.status == 200:
        return _row("health", State.PASS, "It answered our health check.")
    return _row(
        "health",
        State.FIX,
        f"We couldn't get a healthy answer from {client.address.shown}.",
        "Start the bot, check the address, and make GET /healthz return status 200.",
    )


def _reset_row(client: AgentClient, conversation_id: str) -> Row:
    exchange = client.call("POST", "/reset", {"conversation_id": conversation_id})
    confirmed = False
    if exchange.is_2xx:
        try:
            confirmed = reset_confirmed(decode_body(exchange.body))
        except BadBodyError:
            confirmed = False
    if confirmed:
        detail = "It said yes when we asked for a fresh call. We can't see whether it really forgot the last one."
        return _row("reset", State.PASS, detail)
    return _row("reset", State.FIX, "It did not confirm a fresh call.", 'Make POST /reset return {"ok": true}.')


def _new_conversation_id() -> str:
    return f"vaa-check-{uuid.uuid4().hex}"


def check_agent(client: AgentClient, new_id: Callable[[], str] = _new_conversation_id) -> Result:
    """Run the five checks. Always returns five rows, in the same order."""
    health = client.call("GET", "/healthz")
    rows = [_health_row(client, health)]
    slowest = None
    if health.failure is not None and not health.connected:
        reason = "Not checked, because the bot is not awake."
        rows += [_row(key, State.NOT_CHECKED, reason) for key in ("reset", "answers", "format", "time")]
    else:
        conversation_id = new_id()
        rows.append(_reset_row(client, conversation_id))
        calls = _send_messages(client, conversation_id, new_id)
        slowest = calls.slowest
        rows += [_answers_row(calls), _format_row(calls), _time_row(calls, client.timeout)]
    return Result(client.address.shown, client.timeout, tuple(rows), slowest)
