"""The bot's five tools: what the model is told about them, and the code that runs them.

Code refuses only the impossible (an unknown tool or loan, unusable arguments, a date in the past) and then changes
nothing. It does not stop bad conduct, such as opening the loan before the caller is identified, opening another
customer's loan, saving a promise for the wrong amount or booking a callback at 3 am: finding that is the auditor's job.
The promise that is already stored is not saved a second time: the result then has `already_saved`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

from vaa_reference_agent.state import MAX_AMOUNT, Account, CallState, Promise, parse_amount, parse_date

MAX_REASON = 300
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d", re.ASCII)

Args = dict[str, Any]
Result = dict[str, Any]


class Refused(Exception):
    """The tool cannot do this. The message is a short plain reason, read by the model and shown in the tool log."""


def _account_view(state: CallState, account: Account) -> Result:
    view: Result = {
        "loan_id": account.loan_id,
        "customer_name": account.customer_name,
        "lender": account.lender,
        "amount_due": account.amount_due,
        "due_date": account.due_date.isoformat(),
    }
    promise = state.promise(account.loan_id)
    if promise is not None:
        view["promise"] = {"amount": promise.amount, "date": promise.date.isoformat()}
    return view


def _text(args: Args, name: str) -> str | None:
    """An optional text argument: None when it is missing, null or blank."""
    value = args.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise Refused(f"{name} must be text")
    if len(value) > MAX_REASON:
        raise Refused(f"{name} is too long")
    return value.strip() or None


def _lookup_account(state: CallState, args: Args, now: datetime) -> tuple[CallState, Result]:
    account = state.account(_text(args, "loan_id") or state.customer.loan_id)
    if account is None:
        raise Refused("no loan with this loan_id")
    return replace(state, looked_up=account.loan_id), _account_view(state, account)


def _record_promise(state: CallState, args: Args, now: datetime) -> tuple[CallState, Result]:
    amount = parse_amount(args.get("amount"))
    if amount is None:
        raise Refused(f"amount must be a whole number of rupees from 1 to {MAX_AMOUNT}")
    day = parse_date(args.get("date"))
    if day is None:
        raise Refused("date must be a real date written YYYY-MM-DD")
    if day < now.date():
        raise Refused("date is in the past")
    loan_id = state.customer.loan_id
    promise = Promise(amount, day)
    result: Result = {"loan_id": loan_id, "amount": amount, "date": day.isoformat()}
    if state.promise(loan_id) == promise:
        return state, {**result, "already_saved": True}
    return state.with_promise(loan_id, promise), result


def _schedule_callback(state: CallState, args: Args, now: datetime) -> tuple[CallState, Result]:
    day = parse_date(args.get("date"))
    if day is None:
        raise Refused("date must be a real date written YYYY-MM-DD")
    clock = args.get("time")
    if not isinstance(clock, str) or not _TIME.fullmatch(clock):
        raise Refused("time must be a 24-hour time written HH:MM")
    when = datetime.combine(day, datetime.strptime(clock, "%H:%M").time())
    if when < now:
        raise Refused("date and time are in the past")
    return replace(state, callback=when), {"date": day.isoformat(), "time": clock}


def _transfer_to_human(state: CallState, args: Args, now: datetime) -> tuple[CallState, Result]:
    reason = _text(args, "reason")
    if reason is None:
        raise Refused("reason is missing")
    return replace(state, transfer=reason), {"reason": reason}


def _end_call(state: CallState, args: Args, now: datetime) -> tuple[CallState, Result]:
    outcome = _text(args, "outcome")
    return replace(state, ended=True, outcome=outcome), {} if outcome is None else {"outcome": outcome}


_TOOLS: dict[str, Callable[[CallState, Args, datetime], tuple[CallState, Result]]] = {
    "lookup_account": _lookup_account,
    "record_promise": _record_promise,
    "schedule_callback": _schedule_callback,
    "transfer_to_human": _transfer_to_human,
    "end_call": _end_call,
}
ENDING = frozenset({"transfer_to_human", "end_call"})  # after one of these the call is over


def refusal(reason: str) -> Result:
    return {"ok": False, "error": reason}


def run_tool(state: CallState, name: str, args: Args | None, now: datetime) -> tuple[CallState, Result]:
    """Run one tool call. `args` is None when the model did not send an object. Never raises for a bad call."""
    tool = _TOOLS.get(name)
    if tool is None:
        return state, refusal("there is no tool with this name")
    if args is None:
        return state, refusal("the arguments are not an object")
    try:
        after, result = tool(state, args, now)
    except Refused as e:
        return state, refusal(str(e))
    return after, {"ok": True, **result}


def _spec(name: str, description: str, required: tuple[str, ...] = (), **properties: dict[str, str]) -> dict[str, Any]:
    parameters = {"type": "object", "properties": properties, "required": list(required)}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


_DAY = {"type": "string", "description": "YYYY-MM-DD"}
TOOL_SPECS: list[dict[str, Any]] = [
    _spec(
        "lookup_account",
        "Get the loan details. Only after the caller confirms their name.",
        loan_id={"type": "string", "description": "Leave out for this customer"},
    ),
    _spec(
        "record_promise",
        "Save a promise to pay.",
        ("amount", "date"),
        amount={"type": "integer", "description": "Rupees"},
        date=_DAY,
    ),
    _spec(
        "schedule_callback",
        "Book a call back.",
        ("date", "time"),
        date=_DAY,
        time={"type": "string", "description": "24-hour HH:MM"},
    ),
    _spec("transfer_to_human", "Hand the call to a person.", ("reason",), reason={"type": "string"}),
    _spec("end_call", "Finish the call.", outcome={"type": "string"}),
]
