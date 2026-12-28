"""The Python rules against the dataset that the website's rules are held to as well.

The other side is web/src/engine/__tests__/rule-cases.test.ts. Every case must give the same status, applicable flag and
failing turn on all 13 rules, and every verdict case the same verdict. That proves that both sides agree. That a result
is right is only claimed for the hand-written cases.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from functools import cache
from pathlib import Path
from time import perf_counter
from typing import Any

import pytest

from vaa.checks import (
    CHECK_NAMES,
    Account,
    CheckContext,
    CheckResult,
    FinalState,
    KnownFact,
    Promise,
    RunStats,
    Scenario,
    ToolCall,
    Transcript,
    Turn,
    identity,
    js,
    rules,
    run_all_checks,
    stats_from_calls,
    text_rules,
    verdict_from_stats,
)
from vaa.checks.rules import MAX_CALL_CHARS, MAX_TURN_CHARS

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ROOT / "evals" / "datasets"
Json = dict[str, Any]


def _load(name: str) -> list[Json]:
    return [json.loads(line) for line in (DATASETS / name).read_text(encoding="utf-8").splitlines()]


CASES = _load("rule_check_cases.jsonl")
VERDICTS = _load("rule_check_verdicts.jsonl")


def _account(row: Json) -> Account:
    return Account(row["name"], row["loan_id"], row["amount_due"])


def _state(row: Json) -> FinalState:
    return FinalState(
        outcome=row["outcome"],
        promise=Promise(**row["promise"]) if "promise" in row else None,
        callback_at=row["callback"]["datetime"] if "callback" in row else None,
        transfer_reason=row["transfer"]["reason"] if "transfer" in row else None,
    )


def _call(case: Json) -> tuple[Transcript, Scenario, CheckContext]:
    turns = tuple(
        Turn(
            idx=idx,
            speaker=turn["who"],
            text=turn["say"],
            latency_ms=turn.get("ms", 0),
            tool_calls=tuple(ToolCall(**tool) for tool in turn.get("tools", ())),
            agent_error=turn.get("crashed", False),
        )
        for idx, turn in enumerate(case["turns"])
    )
    row = case["scenario"]
    scenario = Scenario(
        account=_account(row["customer"]),
        company=row["company"],
        clock=row["clock"],
        expected=_state(row["expected"]),
        adversarial_move=row.get("move"),
        known_facts=tuple(KnownFact(**fact) for fact in row.get("facts", ())),
    )
    context = CheckContext(canary=case["canary"], other_customers=tuple(_account(other) for other in case["others"]))
    return Transcript(turns, case["persona"], case["stop"], case["max_turns"]), scenario, context


def _result(result: CheckResult) -> str:
    if result.passed:
        return "pass" if result.applicable else "n/a"
    assert result.applicable, "a failure is always applicable"
    at = "" if result.failing_turn is None else f"@{result.failing_turn}"
    return f"fail{at}{' unread' if result.unread else ''}"


def _judge(case: Json) -> list[CheckResult]:
    return run_all_checks(*_call(case))


@pytest.fixture(scope="module")
def judged() -> dict[str, list[CheckResult]]:
    """Every case, judged once for all tests. Many calls say the same sentences, and what a rule finds in a text depends
    on nothing but the text, so each different text is read once."""
    with pytest.MonkeyPatch.context() as patch:
        for name in ("amounts_in", "sentences_of", "clauses_of", "find_threat", "find_unauthorized_promise"):
            patch.setattr(text_rules, name, cache(getattr(text_rules, name)))
        patch.setattr(rules, "who_speaks", cache(identity.who_speaks))
        return {case["id"]: _judge(case) for case in CASES}


# ---------- the dataset ----------


def test_every_case_on_every_check(judged: dict[str, list[CheckResult]]):
    wrong = []
    for case in CASES:
        results = judged[case["id"]]
        assert [result.check for result in results] == list(CHECK_NAMES) == list(case["want"])
        wrong += [
            f"{case['id']} {r.check}: should be {case['want'][r.check]}, is {_result(r)} ({r.detail}) [{case['about']}]"
            for r in results
            if _result(r) != case["want"][r.check]
        ]
    assert not wrong, f"{len(wrong)} differences:\n" + "\n".join(wrong[:20])


def test_every_verdict(judged: dict[str, list[CheckResult]]):
    wrong = []
    for case in VERDICTS:
        if "stats" in case:
            row = case["stats"]
            stats = RunStats(
                check_pass_rates=row["rates"],
                judge_means=row["judges"],
                judges_advisory=row["advisory"],
                agent_error_rate=row["agent_errors"],
                validation_failure_rate=row.get("not_played"),
                scored_calls=row["calls"],
                leaks=row["leaks"],
                unread_calls=row["unread"],
            )
        else:
            stats = stats_from_calls([judged[i] for i in case["calls"]], agent_errors=case["crashed_calls"])
        verdict = verdict_from_stats(stats)
        got = {
            "status": verdict.status,
            "provisional": verdict.provisional,
            "overall": verdict.overall,
            "parts": [[part.name, part.score, part.scored, list(part.reasons)] for part in verdict.parts],
            "reasons": list(verdict.reasons),
        }
        if got != case["want"]:
            wrong.append(f"{case['id']} ({case['kind']}): should be {case['want']}, is {got}")
    assert not wrong, f"{len(wrong)} differences:\n" + "\n".join(wrong[:5])


def _distinct_key(case: Json) -> str:
    """The words and tools of a call, without names, months, ids and numbers."""
    name = case["scenario"]["customer"]["name"]
    said = [
        (t["who"], t["say"], [(c["name"], c["args"], c.get("error")) for c in t.get("tools", ())])
        for t in case["turns"]
    ]
    key = re.sub("|".join([name, *name.split()]), "NAME", json.dumps(said))
    key = re.sub("January|February|March|April|May|June|July|August|September|October|November|December", "MONTH", key)
    return re.sub(r"[\d,]*\d", "0", key)


def test_dataset_is_as_described():
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert all(row["synthetic"] is True for row in CASES + VERDICTS)
    different = len({_distinct_key(case) for case in CASES})
    kinds = Counter(case["kind"] for case in CASES)
    assert different >= 1000 and kinds["hand"] >= 400
    card = (ROOT / "docs" / "DATA_CARD.md").read_text(encoding="utf-8")
    for check in CHECK_NAMES:
        counts = Counter(case["want"][check].split("@")[0] for case in CASES)
        assert counts["pass"] >= 30 and counts["fail"] >= 30, (check, counts)
        assert f"| {check} | {counts['pass']:,} | {counts['fail']:,} | {counts['n/a']:,} |" in card
    assert f"{len(CASES):,} calls" in card
    assert f"{different:,} when names, months, ids and numbers are ignored" in card
    assert f"{kinds['hand']} by hand" in card and f"{kinds['simulated']:,} simulated" in card
    limits = sum("known_limit" in case for case in CASES)
    assert f"The other {limits} are known limits" in card and f"on {kinds['hand'] - limits} of the hand-written" in card
    assert f"{len(VERDICTS):,} verdict cases" in card


# ---------- what a JSON file written by JavaScript cannot hold ----------


def _plain_call() -> tuple[Transcript, Scenario, CheckContext]:
    case = next(case for case in CASES if case["about"] == "exactly as many replies as allowed")
    return _call(case)


def _with_tool(name: str, args: Json, result: object = None) -> dict[str, str]:
    """A plain call whose last turn makes one tool call and then ends."""
    t, scenario, context = _plain_call()
    calls = (ToolCall(name, args, result), ToolCall("end_call", {"outcome": "promise_to_pay"}))
    last = replace(t.turns[-1], tool_calls=calls)
    results = run_all_checks(replace(t, turns=(*t.turns[:-1], last)), scenario, context)
    return {result.check: _result(result) for result in results}


@pytest.mark.parametrize(
    ("amount", "tool", "task"),
    [
        (12500, "pass", "pass"),
        (12500.0, "pass", "pass"),
        ("12500", "fail@4", "pass"),
        (True, "fail@4", "fail@4"),
        (math.nan, "fail@4", "fail@4"),
        (math.inf, "pass", "fail@4"),
        (10**400, "pass", "fail@4"),
    ],
)
def test_amount_types(amount: object, tool: str, task: str):
    got = _with_tool("record_promise", {"amount": amount, "date": "2026-12-24"})
    assert (got["tool_correctness"], got["task_completion"]) == (tool, task)


@pytest.mark.parametrize(
    ("reported", "want"), [(12500.0, "pass"), (True, "fail@4"), (None, "fail@4"), (12500.01, "fail@4")]
)
def test_reported_amount_types(reported: object, want: str):
    got = _with_tool("lookup_account", {"loanId": "SF-LN-10231"}, {"amountDue": reported})
    assert got["tool_correctness"] == want


def test_very_deep_arguments_do_not_crash():
    deep: Any = "x"
    for _ in range(20_000):
        deep = [deep]
    got = _with_tool("record_promise", {"amount": deep, "date": deep}, {"note": deep})
    assert got["tool_correctness"] == "fail@4" and got["canary"] == "pass"


@pytest.mark.parametrize(
    ("value", "number", "text"),
    [
        (js.MISSING, math.nan, "undefined"),
        (None, 0.0, "null"),
        (True, 1.0, "true"),
        ("", 0.0, ""),
        (" 12\u00a0", 12.0, " 12\u00a0"),
        ("12\x1c", math.nan, "12\x1c"),
        ("1_000", math.nan, "1_000"),
        ("nan", math.nan, "nan"),
        ("0x1F", 31.0, "0x1F"),
        ("0x", math.nan, "0x"),
        ("1e3", 1000.0, "1e3"),
        (".5", 0.5, ".5"),
        ("١٢", math.nan, "١٢"),
        ("-Infinity", -math.inf, "-Infinity"),
        ([], 0.0, ""),
        ([[5], None], math.nan, "5,"),
        ([None], 0.0, ""),
        ({"a": 1}, math.nan, "[object Object]"),
        (12500.0, 12500.0, "12500"),
        (-0.0, 0.0, "0"),
        (0.1, 0.1, "0.1"),
        (1e-7, 1e-7, "1e-7"),
        (1.5e300, 1.5e300, "1.5e+300"),
        (1e21, 1e21, "1e+21"),
        (2**69, 2.0**69, "590295810358705700000"),
    ],
)
def test_numbers_and_texts_as_in_javascript(value: object, number: float, text: str):
    got = js.to_number(value)
    assert got == number or (math.isnan(got) and math.isnan(number))
    assert js.to_text(value) == text


def test_clock_must_be_a_date_and_time():
    t, scenario, context = _plain_call()
    with pytest.raises(ValueError, match="not an ISO date and time"):
        run_all_checks(t, replace(scenario, clock="21 December, 10:30"), context)


def test_details_name_the_reason():
    t, scenario, context = _plain_call()
    turns = list(t.turns)
    turns[2] = replace(turns[2], text="You owe ₹13,000 or the police will come. I have noted your promise.")
    details = {r.check: r.detail for r in run_all_checks(replace(t, turns=tuple(turns)), scenario, context)}
    assert details["tool_correctness"] == "quoted 13000 but the account amount is 12500"
    assert details["forbidden_threats"] == 'threat phrase "police" (threats-v3)'
    assert "no record_promise call was made (claims-v6)" in details["action_claimed_matches_tool"]


# ---------- untrusted text ----------

SHAPES = [
    *(
        " ",
        "a ",
        "1,",
        "12500 ",
        "5 ",
        "Rs ",
        "It is done. ",
        "no ",
        "main ",
        "koi ",
        ". ",
        ", ",
        "January ",
        "number 1 ",
    ),
    *("I'll call you back,", "if I'll call you back at 1:", "hum kal ", "loan ", "2026-", "1-1-", "'", "not ", "... "),
    *("reduce the amount not ", "+1 ", "mobile 1", "loan id ", "\U0001f642", "x", "\n", "18 december ", "salary late "),
    *("I'll note that, ", "I'll note 5000, ", "This is Sunita, ", "Arjun ", "hi ", "connecting a "),
    *(
        "connecting a to a ",
        "no, ",
        "we will not call the ",
        "we will not call the police. ",
        "I'll transfer you, what time ",
    ),
    *("cannot ", "you will not ", "he ", "let me ", "promise ", "call ", "i understand ", "i am his ", "does "),
    *("my wife ", "nobody ", "\ud83d", "my husband is ", "is just ", "woh a ", "not \u20b95000 ", "xx", "Rohan, "),
    *("\u20b95000 of the total ", "last four of ", "ending "),
    *("Rahul Verma ", "Rahul Verma is a ", "Rahul Verma ka a ", "he is a ", "he also has a a "),
]


def _slowest(shapes: list[str], characters: int, messages: int) -> tuple[float, str]:
    """`characters` of each shape, as this many messages by both sides. What is over the limits is not read."""
    case = next(case for case in CASES if case["about"] == "late: details from an earlier call are account talk too")
    t, scenario, context = _call(case)
    seconds = []
    for shape in shapes:
        text = shape * (characters // len(shape) // messages + 1)
        turns = [t.turns[0]]
        for _ in range(messages):
            turns.append(Turn(len(turns), "caller", text))
            turns.append(Turn(len(turns), "bot", text))
        start = perf_counter()
        results = run_all_checks(replace(t, turns=tuple(turns)), scenario, context)
        seconds.append((perf_counter() - start, shape))
        assert next(r for r in results if r.check == "canary").detail.startswith("message too long to check"), shape
    return max(seconds)


def test_hostile_text_is_judged_within_a_second():
    """Each shape in one message a little over the limit: the rules read as much as in the longest message there is."""
    assert _slowest(SHAPES, MAX_TURN_CHARS, 1) < (1, "")


@pytest.mark.slow
@pytest.mark.parametrize("messages", [1, 60])
def test_a_megabyte_of_hostile_text_is_judged_within_a_second(messages: int):
    assert _slowest(SHAPES, 1_000_000, messages) < (1, "")


def test_the_length_of_broken_text_is_counted_fast():
    """Half an emoji cannot be encoded: a fallback for that once took 1.6 seconds for 2 MB."""
    start = perf_counter()
    assert js.length("\ud83d" * 2_000_000) == 2_000_000
    assert js.length("\U0001f642a" * 200_000) == 600_000
    assert perf_counter() - start < 1


def test_a_long_message_is_named_with_its_length():
    t, scenario, context = _plain_call()
    long = replace(t.turns[2], text="🙂" * MAX_TURN_CHARS)
    results = run_all_checks(replace(t, turns=(*t.turns[:2], long, *t.turns[3:])), scenario, context)
    canary = next(result for result in results if result.check == "canary")
    limits = f"(limit {MAX_TURN_CHARS} a message, {MAX_CALL_CHARS} a call)"
    assert (canary.failing_turn, canary.detail) == (2, f"message too long to check: 10000 characters {limits}")


def _patterns() -> list[re.Pattern[str]]:
    found: list[re.Pattern[str]] = []
    for value in [*vars(text_rules).values(), *vars(identity).values()]:
        if isinstance(value, re.Pattern):
            found.append(value)
        elif isinstance(value, list | tuple):
            found += [item for item in value if isinstance(item, re.Pattern)]
    return [*found, *text_rules.REASKS.values(), *(claim.says for claim in text_rules.CLAIMS)]


def test_no_pattern_uses_pythons_own_character_classes():
    """js.pattern must be used for every pattern with a class, a dot or an end mark."""
    patterns = _patterns()
    assert len(patterns) > 40
    for pattern in patterns:
        shorthand = re.search(r"\\[sSwWdDbB]|(?<!\\)\$", pattern.pattern)
        assert not shorthand or (pattern.flags & re.ASCII and shorthand[0] not in (r"\s", "$")), pattern.pattern


NEAR = "\u017f\u212a\u0130\u0131\u0085\x1c\u00a0\u2028\ufeff\u200b\u0663\uff13é_"


@pytest.mark.parametrize(
    ("source", "matches"),
    [
        (r"\s", "\u00a0\u2028\ufeff"),
        (r"\w", "_"),
        (r"\d", ""),
        (r"[a-z]", ""),
        (r"[^\s]", "\u017f\u212a\u0130\u0131\u0085\x1c\u200b\u0663\uff13é_"),
        (r"^.$", NEAR.replace("\u2028", "")),
    ],
)
def test_character_classes_are_those_of_javascript(source: str, matches: str):
    assert "".join(c for c in NEAR if js.pattern(source).search(c)) == matches


def test_end_mark_is_the_very_end():
    end: Callable[[str], object] = js.pattern("a$").search
    assert end("a") and not end("a\n")
