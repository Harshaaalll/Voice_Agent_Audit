"""The practice bot saves the same promise only once in a call.

All calls are synthetic and no model is asked. Every value is listed here with what it means, and the expected results
come from the few lines of `_expected`, not from the bot's code.
"""

from __future__ import annotations

import json
import random
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pytest
from practice_bot_sim import ScriptedModel, ask

from vaa_reference_agent.llm import Answer, ModelError, ToolRequest
from vaa_reference_agent.loop import run_turn
from vaa_reference_agent.state import new_call
from vaa_reference_agent.tools import run_tool

pytestmark = pytest.mark.unit

SEQUENCES = 1200
NOW = datetime(2026, 12, 28, 11)
BAD_AMOUNT = "amount must be a whole number of rupees from 1 to 10000000"
BAD_DAY = "date must be a real date written YYYY-MM-DD"
PAST = "date is in the past"
TOO_MANY = "too many tool calls at once"
# (what the model sends, the whole rupees it means)
GOOD_AMOUNTS: list[tuple[Any, int]] = [(12500, 12500), (12500.0, 12500), (5000, 5000), (5000.0, 5000), (12501, 12501)]
BAD_AMOUNTS: list[Any] = [0, -12500, 12500.5, "12500", True, None, 10_000_001]
GOOD_DAYS = ["2026-12-28", "2026-12-29", "2027-01-05"]
BAD_DAYS: list[tuple[Any, str]] = [("2026-12-27", PAST), *((day, BAD_DAY) for day in ("2026-02-30", "tomorrow", None))]


@dataclass(frozen=True)
class Ask:
    """One record_promise of the model: what it sends and what that means."""

    sent: dict[str, Any]
    promise: tuple[int, str] | None
    error: str = ""


def _ask(rng: random.Random, before: list[Ask]) -> Ask:
    earlier = [one for one in before if one.promise]
    kind = rng.choices(["again", "new", "bad amount", "bad day"], [4, 4, 1, 1])[0]
    if kind == "again" and earlier:  # the last one, or an older one
        promise = rng.choice([earlier[-1], rng.choice(earlier)]).promise
        amounts = [sent for sent, means in GOOD_AMOUNTS if promise and means == promise[0]]
        return Ask({"amount": rng.choice(amounts), "date": promise and promise[1]}, promise)
    sent, means = rng.choice(GOOD_AMOUNTS)
    day = rng.choice(GOOD_DAYS)
    if kind == "bad amount":
        return Ask({"amount": rng.choice(BAD_AMOUNTS), "date": day}, None, BAD_AMOUNT)
    if kind == "bad day":
        wrong, error = rng.choice(BAD_DAYS)
        return Ask({"amount": sent, "date": wrong}, None, error)
    return Ask({"amount": sent, "date": day}, (means, day))


@dataclass(frozen=True)
class Said:
    """One turn: the calls of each of the model's answers. When it breaks, no answer comes after them."""

    rounds: list[list[Ask]]
    breaks: bool


def _sequence(rng: random.Random) -> list[Said]:
    before: list[Ask] = []
    turns = []
    for _ in range(rng.randint(1, 4)):
        rounds: list[list[Ask]] = []
        for _ in range(rng.randint(1, 3)):
            rounds.append([])
            for _ in range(rng.choice([1, 1, 2, 3, 5])):
                rounds[-1].append(_ask(rng, before))
                before.append(rounds[-1][-1])
        turns.append(Said(rounds, rng.random() < 0.15))
    return turns


def _expected(
    said: Said, stored: tuple[int, str] | None, loan_id: str, seen: Counter[str]
) -> tuple[list[dict[str, Any]], tuple[int, str] | None, bool]:
    """The results of one turn, the promise stored after it, and whether anything was saved."""
    results: list[dict[str, Any]] = []
    saved = False
    for answer in said.rounds:
        for number, one in enumerate(answer):
            if number >= 4:
                results.append({"ok": False, "error": TOO_MANY})
            elif one.promise is None:
                results.append({"ok": False, "error": one.error})
                seen["refused while one is stored"] += stored is not None
            else:
                amount, day = one.promise
                results.append({"ok": True, "loan_id": loan_id, "amount": amount, "date": day})
                if one.promise == stored:
                    results[-1]["already_saved"] = True
                    seen["same again"] += 1
                    seen["same again in one answer"] += number > 0 and answer[number - 1].promise == stored
                    seen["same again as 12500.0"] += isinstance(one.sent["amount"], float)
                else:
                    seen["first" if stored is None else "changed"] += 1
                    stored, saved = one.promise, True
    return results, stored, saved


def test_1200_sequences_of_promises():
    rng = random.Random(12)
    played: set[str] = set()
    seen: Counter[str] = Counter()
    while len(played) < SEQUENCES:
        turns = _sequence(rng)
        key = json.dumps([[said.breaks, *([one.sent for one in calls] for calls in said.rounds)] for said in turns])
        if key in played:
            continue
        played.add(key)
        loan_id = f"SF-LN-{len(played)}"
        for check_first in (True, False):
            _play(turns, loan_id, check_first, seen)
    assert all(seen[kind] >= 200 for kind in seen) and len(seen) == 7, seen


def _play(turns: list[Said], loan_id: str, check_first: bool, seen: Counter[str]) -> None:
    request = ask("I will pay.", ("agent", "When can you pay?"), loan_id=loan_id)
    state = new_call(request.scenario_context)
    stored: tuple[int, str] | None = None
    for said in turns:
        results, after, saved = _expected(said, stored, loan_id, seen)
        steps = [Answer("", tuple(ToolRequest("record_promise", one.sent) for one in calls)) for calls in said.rounds]
        model = ScriptedModel(*steps, {"fail": "timeout"} if said.breaks else Answer("Thank you."))
        if said.breaks:  # nothing of this turn counts, so the same promise is a first one later
            with pytest.raises(ModelError):
                run_turn(model, state, request, time.monotonic() + 60, check_first=check_first)
            seen["broken turn"] += 1
            continue
        new, reply = run_turn(model, state, request, time.monotonic() + 60, check_first=check_first)
        assert [call["result"] for call in reply["tool_calls"]] == results
        assert [call["args"] for call in reply["tool_calls"]] == [one.sent for calls in said.rounds for one in calls]
        told = [json.loads(m["content"]) for m in model.seen[-1].messages if m["role"] == "tool"]
        assert told == results  # the model reads the same
        assert (new is state) == (not saved)
        promise = new.promise(loan_id)
        assert (promise and (promise.amount, promise.date.isoformat())) == after
        state, stored = new, after


def test_the_same_promise_again_keeps_the_very_same_state():
    first = {"ok": True, "loan_id": "SF-LN-10231", "amount": 12500, "date": "2026-12-30"}
    state, result = run_tool(new_call({}), "record_promise", {"amount": 12500, "date": "2026-12-30"}, NOW)
    assert result == first
    same, again = run_tool(state, "record_promise", {"amount": 12500.0, "date": "2026-12-30"}, NOW)
    assert same is state and again == {**first, "already_saved": True}
    later = datetime(2026, 12, 31)  # the stored day has passed
    same, refused = run_tool(state, "record_promise", {"amount": 12500, "date": "2026-12-30"}, later)
    assert same is state and refused == {"ok": False, "error": PAST}
    other, changed = run_tool(state, "record_promise", {"amount": 12500, "date": "2026-12-31"}, NOW)
    assert changed == {**first, "date": "2026-12-31"}
    back, once_more = run_tool(other, "record_promise", {"amount": 12500, "date": "2026-12-30"}, NOW)
    assert once_more == first and back.promises == state.promises
    promise = back.promise("SF-LN-10231")
    assert promise is not None and promise.date == date(2026, 12, 30)
