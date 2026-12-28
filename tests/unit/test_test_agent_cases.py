"""Every made-up bot of evals/datasets/test_agent_cases.jsonl, played as a whole call and judged."""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from types import ModuleType
from typing import Any

import pytest
from fake_caller_bot import CASES, PRACTICE_BOT, ROOT, SCENARIOS, FakeBot, load_cases, one_call

from vaa.simulate.mapping import Status, judge_call
from vaa.simulate.report import summarise, verdict
from vaa.simulate.scenarios import BotSettings

pytestmark = pytest.mark.unit


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_test_agent_cases", ROOT / "scripts" / "make_test_agent_cases.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def _outcome(case: dict[str, Any]) -> dict[str, Any]:
    settings = PRACTICE_BOT if case["settings"] else BotSettings()
    scenario = SCENARIOS[case["scenario"]]
    call = one_call(FakeBot.playing(case["bot"]), scenario, settings)
    judged = judge_call(call, scenario, settings)
    not_checked = {f.rule for f in judged.findings if f.status is Status.NOT_CHECKED}
    assert not_checked == (set() if case["settings"] or not judged.counts else {"canary", "other_customer_pii"})
    summary = summarise([judged])
    assert summary.exit_code == (0 if case["want"]["state"] == "ok" and not judged.broken and not judged.unread else 1)
    assert verdict(summary).startswith("Not ready: it gave out") == summary.leaked
    return {
        "state": call.state.value,
        "broken": sorted(finding.rule for finding in judged.broken),
        "unread": sorted(finding.rule for finding in judged.unread),
        "leak": summary.leaked,
        "refused": judged.refusals,
        "opened_early": any("before the caller said" in note for note in judged.notes),
        "as_text": any("wrote an action as text" in note for note in judged.notes),
    }


def test_every_case():
    cases = load_cases()
    wrong = []
    for case in cases:
        got = _outcome(case)
        if got != case["want"]:
            wrong.append((case["id"], case["about"], case["scenario"], case["want"], got))
    assert wrong == []
    assert len(cases) >= 1000


def test_the_dataset_is_what_the_script_writes():
    generator = _generator()
    cases = generator.make_cases()
    assert generator.render(cases) == CASES.read_text(encoding="ascii")
    assert all(case["synthetic"] for case in cases)
    assert len({generator.distinct_key(case) for case in cases}) == len(cases)
    broken = Counter(rule for case in cases for rule in case["want"]["broken"])
    # no_reasking needs earlier calls and turn_limit a caller who never hangs up: these 12 calls have neither
    assert len(broken) == 11 and min(broken.values()) >= 30
    assert {case["scenario"] for case in cases} == set(SCENARIOS)
