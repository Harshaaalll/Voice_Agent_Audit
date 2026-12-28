"""Adapter contract v1, the agent's side: request bodies checked and turned into plain objects.

Shared by the scripted stub and the bot with a language model.
"""

from __future__ import annotations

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
