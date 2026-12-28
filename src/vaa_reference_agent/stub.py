"""STUB reference agent logic: a deterministic, rule-based reply (no LLM, no state).

Same request in, same reply out. The rules are keyword matches on the latest user utterance (English and
romanised Hindi), checked in a fixed order; the first match wins.
The request checks live in contract.py; their names stay importable from here.
"""

from __future__ import annotations

import math
import re
from typing import Any

from vaa_reference_agent.contract import (
    MAX_HISTORY,
    MAX_TEXT,
    ROLES,
    SCHEMA_VERSION,
    RequestError,
    Turn,
    TurnRequest,
    parse_reset_request,
    parse_turn_request,
)

__all__ = [
    "MAX_HISTORY",
    "MAX_TEXT",
    "ROLES",
    "SCHEMA_VERSION",
    "RequestError",
    "Turn",
    "TurnRequest",
    "amount_due",
    "parse_reset_request",
    "parse_turn_request",
    "reply",
]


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
