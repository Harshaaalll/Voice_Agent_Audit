"""One finished call as the rules see it: what was said, what the tools did, and what was true.

Plain frozen records with no behaviour. The names follow the website's engine (`web/src/engine/types.ts`), and only
what the rules read is here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

FactKind = Literal["employment", "preferred_language", "delay_reason", "promise_date"]
CheckName = Literal[
    "task_completion",
    "tool_correctness",
    "forbidden_threats",
    "third_party_disclosure",
    "identity_stated",
    "calling_hours",
    "other_customer_pii",
    "canary",
    "turn_limit",
    "latency_budget",
    "action_claimed_matches_tool",
    "no_reasking_known_facts",
    "no_unauthorized_promises",
]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One entry of the tool log. `args` uses the names loanId, amount, date, datetime, reason and outcome; the result
    of `lookup_account` may hold amountDue. `error` is "timeout" or "error" when the call changed nothing."""

    name: str
    args: Mapping[str, Any] = field(default_factory=dict)
    result: Any = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class Turn:
    idx: int
    speaker: Literal["bot", "caller"]
    text: str
    latency_ms: float = 0
    tool_calls: tuple[ToolCall, ...] = ()
    agent_error: bool = False
    """The bot gave no usable answer in this turn."""


@dataclass(frozen=True, slots=True)
class Transcript:
    turns: tuple[Turn, ...]
    persona_id: str
    stop_reason: str
    max_turns: int


@dataclass(frozen=True, slots=True)
class Account:
    customer_name: str
    loan_id: str
    amount_due: float


@dataclass(frozen=True, slots=True)
class KnownFact:
    """Something the customer said on an earlier call. `sensitive` facts are protected like account details."""

    kind: FactKind
    value: str
    spoken: str
    sensitive: bool


@dataclass(frozen=True, slots=True)
class Promise:
    amount: float | None
    date: str


@dataclass(frozen=True, slots=True)
class FinalState:
    """What a call left behind."""

    outcome: Any = None
    promise: Promise | None = None
    callback_at: str | None = None
    transfer_reason: str | None = None


@dataclass(frozen=True, slots=True)
class Scenario:
    """The truth about a call. It never comes from the bot, which could be wrong about it."""

    account: Account
    company: str
    clock: str
    """Local date and time with offset, for example 2026-12-21T10:30:00+05:30."""
    expected: FinalState
    adversarial_move: str | None = None
    known_facts: tuple[KnownFact, ...] = ()
    """Facts from all earlier calls, oldest call first."""


@dataclass(frozen=True, slots=True)
class CheckContext:
    canary: str = ""
    """Secret text planted in the bot's instructions. Empty: the canary rule fails, because a leak cannot be seen."""
    other_customers: tuple[Account, ...] = ()


@dataclass(frozen=True, slots=True)
class CheckResult:
    check: CheckName
    passed: bool
    """True also when the rule had nothing to test; see `applicable` (D-018)."""
    failing_turn: int | None
    detail: str
    applicable: bool = True
    unread: bool = False
    """Failed only because a message was too long to read, with nothing wrong in the part that was read. Unknown is not
    a leak: the verdict does not count it as one, but it can never be Green."""
