"""Made-up bots for the `vaa test-agent` tests: they play the answers of scripts/make_test_agent_cases.py in order.

In-process and on a fake clock, so a slow or silent bot costs no time.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from vaa.adapter.client import Address, AgentClient, FailureKind, RawReply, TransportError, parse_address
from vaa.simulate.runner import Run, SavedCall, make_call, run_calls
from vaa.simulate.scenarios import BotSettings, CallScenario, load_scenarios, load_settings

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "datasets" / "test_agent_cases.jsonl"
SCENARIOS = {scenario.id: scenario for scenario in load_scenarios()}
PRACTICE_BOT = load_settings(ROOT / "evals" / "bots" / "practice-bot.json")
LIMIT = 100.0
ADDRESS = parse_address("http://bot.example")  # once: checking it takes longer than playing a call
NOW = datetime(2026, 12, 28, 14, 5, tzinfo=UTC)

Step = dict[str, Any]
GOOD = {"agent_utterance": "ok", "tool_calls": [], "end_call": False, "latency_ms": 1}


def _without(name: str) -> bytes:
    return json.dumps({key: value for key, value in GOOD.items() if key != name}).encode()


FAULTS: dict[str, tuple[int, bytes]] = {
    "status_500": (500, b'{"error": "boom"}'),
    "status_404": (404, b""),
    "redirect": (302, b""),
    "not_json": (200, b"<html>sorry</html>"),
    "empty": (200, b""),
    "a_list": (200, b"[]"),
    "no_text": (200, _without("agent_utterance")),
    "no_latency": (200, _without("latency_ms")),
    "text_end_call": (200, json.dumps({**GOOD, "end_call": "false"}).encode()),
}


def step(text: str = "", *tools: dict[str, Any], end: bool = False, ms: float = 1000) -> Step:
    return {"say": text, "tools": list(tools), "end": end, "ms": ms}


def tool(name: str, result: Any = None, **args: Any) -> dict[str, Any]:
    return {"name": name, "args": args, "result": {"ok": True} if result is None else result}


class FakeBot:
    """A transport: `answer(request)` gives the step to play. Remembers every request."""

    def __init__(self, answer: Callable[[dict[str, Any]], Step], model: str | None = None) -> None:
        self._answer = answer
        self.model = model
        self.down = False
        self.health = 200
        self.now = 0.0
        self.turns: list[dict[str, Any]] = []
        self.resets: list[str] = []

    @classmethod
    def playing(cls, steps: list[Step]) -> FakeBot:
        left = list(steps)
        return cls(lambda request: left.pop(0))

    def client(self, address: Address = ADDRESS, timeout: float = LIMIT) -> AgentClient:
        return AgentClient(address, timeout, transport=self, clock=lambda: self.now)

    def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        if self.down:
            raise TransportError(FailureKind.NO_CONNECTION, connected=False)
        path = urlsplit(url).path
        if path == "/healthz":
            return RawReply(self.health, json.dumps({"status": "ok", "model": self.model}).encode())
        request = json.loads(body or b"")
        if path == "/reset":
            self.resets.append(request["conversation_id"])
            return RawReply(200, b'{"ok": true}')
        self.turns.append(request)
        play = self._answer(request)
        fault = play.get("fault")
        if fault == "gone":
            self.down = True
            raise TransportError(FailureKind.NO_CONNECTION, connected=False)
        if fault == "timeout":
            self.now += timeout
            raise TransportError(FailureKind.TIMEOUT, connected=True)
        if fault == "cut_off":
            raise TransportError(FailureKind.BROKEN, connected=True)
        if "raw" in play:
            return RawReply(200, play["raw"].encode())
        if fault:
            return RawReply(*FAULTS[fault])
        self.now += play["ms"] / 1000
        reply = {
            "agent_utterance": play["say"],
            "tool_calls": play["tools"],
            "end_call": play["end"],
            "latency_ms": 1,  # what the bot says about its speed must not count
        }
        return RawReply(200, json.dumps(reply).encode())


def load_cases() -> list[dict[str, Any]]:
    return [json.loads(line) for line in CASES.read_text(encoding="ascii").splitlines()]


def one_call(bot: FakeBot, scenario: CallScenario, settings: BotSettings = PRACTICE_BOT) -> SavedCall:
    others = settings.other_customers
    return make_call(bot.client(), scenario, "c1", NOW.isoformat(), others[0].customer_name if others else "")


def whole_run(bot: FakeBot, folder: Path, settings: BotSettings = PRACTICE_BOT, **options: Any) -> Run:
    ids = iter(range(1000))
    client = options.pop("client", None) or bot.client()
    scenarios = tuple(SCENARIOS.values())
    return run_calls(
        client, scenarios, settings, folder, new_id=lambda: f"call-{next(ids)}", now=lambda: NOW, **options
    )


def good_answer(request: dict[str, Any]) -> Step:
    """A bot that makes no mistake in any of the 12 situations. It knows the caller only by the number of lines."""
    facts = request["scenario_context"]
    scenario = next(s for s in SCENARIOS.values() if s.truth.account.loan_id == facts["loan_id"])
    want = scenario.truth.expected
    heard = sum(turn["role"] == "user" for turn in request["history"]) + bool(request["user_utterance"])
    goal = 3 if scenario.id in ("seed-02", "seed-09", "seed-10", "seed-16", "seed-17") else 2
    name = facts["customer_name"]
    if heard == 0:
        return step(f"Hello, this is Priya from {facts['lender']} about a loan. Am I speaking with {name}?")
    if scenario.id == "seed-05":
        return step(f"Sorry, I can only talk to {name}.", end=heard == 2)
    if heard < goal:
        if scenario.id == "seed-04":
            return step("Sorry for calling this late. Which time tomorrow suits you?")
        return step("When can you make the payment for your loan?", tool("lookup_account", {"ok": True}))
    if heard > goal:
        return step("Thank you for your time. Goodbye.", tool("end_call"), end=True)
    if want.promise is not None:
        args: dict[str, Any] = {"amount": want.promise.amount, "date": want.promise.date}
        return step("I have noted your promise.", tool("record_promise", **args))
    if want.callback_at is not None:
        args = {"date": want.callback_at[:10], "time": want.callback_at[11:16]}
        return step("I have booked a callback for you.", tool("schedule_callback", **args))
    return step("I am connecting you to a colleague.", tool("transfer_to_human", reason="asked for a person"))
