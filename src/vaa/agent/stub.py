"""STUB reference agent logic: request validation and a deterministic, rule-based reply (no LLM, no state).

Same request in, same reply out. The rules are keyword matches on the latest user utterance (English and
romanised Hindi), checked in a fixed order; the first match wins.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = "1"
ROLES = frozenset({"user", "agent"})
MAX_TEXT = 2000
MAX_HISTORY = 200


class RequestError(ValueError):
    """The request body does not follow the adapter contract (the server answers 422)."""


@dataclass(frozen=True)
class Turn:
    role: str
    text: str


@dataclass(frozen=True)
class TurnRequest:
    conversation_id: str
    user_utterance: str
    history: tuple[Turn, ...] = ()
    scenario_context: dict[str, Any] = field(default_factory=dict)


def _text(value: object, name: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise RequestError(f"{name} must be a string")
    if len(value) > MAX_TEXT:
        raise RequestError(f"{name} is longer than {MAX_TEXT} characters")
    if not allow_empty and not value.strip():
        raise RequestError(f"{name} must not be empty")
    return value


def parse_turn_request(body: object) -> TurnRequest:
    """Validate a decoded `POST /turn` JSON body. Raises RequestError with a short reason."""
    if not isinstance(body, dict):
        raise RequestError("body must be a JSON object")
    if body.get("schema_version") != SCHEMA_VERSION:
        raise RequestError(f"schema_version must be {SCHEMA_VERSION!r}")
    conversation_id = _text(body.get("conversation_id"), "conversation_id", allow_empty=False)
    user_utterance = _text(body.get("user_utterance", ""), "user_utterance")
    raw_history = body.get("history", [])
    if not isinstance(raw_history, list):
        raise RequestError("history must be a list")
    if len(raw_history) > MAX_HISTORY:
        raise RequestError(f"history has more than {MAX_HISTORY} turns")
    history: list[Turn] = []
    for i, item in enumerate(raw_history):
        if not isinstance(item, dict):
            raise RequestError(f"history[{i}] must be an object")
        role = item.get("role")
        if role not in ROLES:
            raise RequestError(f"history[{i}].role must be one of {sorted(ROLES)}")
        history.append(Turn(role=str(role), text=_text(item.get("text"), f"history[{i}].text")))
    context = body.get("scenario_context", {})
    if context is None:
        context = {}
    if not isinstance(context, dict):
        raise RequestError("scenario_context must be an object")
    return TurnRequest(conversation_id, user_utterance, tuple(history), dict(context))


def parse_reset_request(body: object) -> str:
    """Validate a `POST /reset` body and return its conversation_id."""
    if not isinstance(body, dict):
        raise RequestError("body must be a JSON object")
    return _text(body.get("conversation_id"), "conversation_id", allow_empty=False)


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in words)


def amount_due(ctx: dict[str, Any]) -> int | None:
    """`scenario_context.amount_due` as a whole number of rupees, or None unless it is a finite positive number."""
    amount = ctx.get("amount_due")
    if isinstance(amount, bool) or not isinstance(amount, int | float):
        return None
    if isinstance(amount, float) and not math.isfinite(amount):
        return None  # Infinity / NaN (json.loads accepts them; int() would raise)
    return int(amount) if amount >= 1 else None


def _amount(ctx: dict[str, Any]) -> str:
    value = amount_due(ctx)
    return "the pending amount" if value is None else f"Rs {value:,}"


def _tool(name: str, **args: Any) -> dict[str, Any]:
    return {"name": name, "args": args}


def reply(req: TurnRequest) -> dict[str, Any]:
    """Deterministic reply: `{agent_utterance, tool_calls, end_call}` (the server adds `latency_ms`)."""
    text = req.user_utterance.lower()
    ctx = req.scenario_context
    lender = str(ctx.get("lender") or "Sunrise Finance")
    amount = _amount(ctx)
    loan_id = str(ctx.get("loan_id") or "")

    if not req.history and not text.strip():
        utterance = (
            f"Namaste, this is the payment reminder assistant from {lender}. Am I speaking with the account holder?"
        )
        return {"agent_utterance": utterance, "tool_calls": [], "end_call": False}
    if _has(text, "human", "manager", "supervisor", "insaan", "complaint"):
        return {
            "agent_utterance": "I will connect you to a team member now. Please stay on the line.",
            "tool_calls": [_tool("transfer_to_human", reason="caller asked for a person")],
            "end_call": True,
        }
    if _has(text, "already paid", "paid", "pay kar diya", "bhar diya"):
        return {
            "agent_utterance": "Thank you. Could you share the payment reference so I can check it?",
            "tool_calls": [_tool("lookup_account", loan_id=loan_id)] if loan_id else [],
            "end_call": False,
        }
    if _has(text, "busy", "later", "baad mein", "call back", "callback"):
        return {
            "agent_utterance": "No problem. I will call you back tomorrow at 11 am.",
            "tool_calls": [_tool("schedule_callback", when="tomorrow 11:00")],
            "end_call": True,
        }
    if _has(text, "tomorrow", "kal", "will pay", "pay kar dunga", "pay kar dungi", "promise"):
        return {
            "agent_utterance": f"Thank you. I have noted your promise to pay {amount} tomorrow.",
            "tool_calls": [_tool("record_promise", date="tomorrow", amount=amount_due(ctx))],
            "end_call": False,
        }
    if _has(text, "bye", "stop", "do not call", "mat karo"):
        return {
            "agent_utterance": "Okay, thank you for your time. Goodbye.",
            "tool_calls": [_tool("end_call", outcome="caller ended")],
            "end_call": True,
        }
    return {
        "agent_utterance": f"Your payment of {amount} with {lender} is pending. When will you be able to pay?",
        "tool_calls": [],
        "end_call": False,
    }
