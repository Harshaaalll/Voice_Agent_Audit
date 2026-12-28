"""`vaa check-agent` against the synthetic dataset: every case with a fake bot, about 40 over real loopback HTTP."""

from __future__ import annotations

import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from check_agent_sim import CASES, STEPS, FakeBot, PatientClient, load_cases, loopback_bot, wire

from vaa.adapter.conformance import Result, check_agent

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
ALL = load_cases()


def _generator() -> Any:
    spec = importlib.util.spec_from_file_location("make_cases", ROOT / "scripts" / "make_check_agent_cases.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _states(result: Result) -> dict[str, Any]:
    return {**{row.key: row.state.value for row in result.rows}, "ready": result.ready}


def test_committed_file_is_what_the_generator_writes():
    generator = _generator()
    assert generator.render(generator.make_cases()) == CASES.read_bytes()


def test_generator_does_not_know_the_checker():
    source = (ROOT / "scripts" / "make_check_agent_cases.py").read_text(encoding="utf-8")
    assert "import vaa" not in source and "from vaa" not in source


def test_at_least_1000_cases_and_no_two_bots_behave_the_same():
    """Compared by what goes over the wire, not by how the case is written down."""
    behaviours = {tuple(wire(name, case["behaviour"].get(name, {})) for name in STEPS) for case in ALL}
    assert len(behaviours) == len(ALL) >= 1000
    # the same count when it does not matter which message a fault is on
    loose = set()
    for case in ALL:
        steps = case["behaviour"]
        turns = sorted((wire("turn1", steps.get(name, {})) for name in STEPS[2:]), key=repr)
        loose.add((wire("health", steps.get("health", {})), wire("reset", steps.get("reset", {})), *turns))
    assert len(loose) >= 1000
    card = (ROOT / "docs" / "DATA_CARD.md").read_text(encoding="utf-8")
    assert f"{len(ALL):,} cases" in card and f"{len(loose):,} when the message number is ignored" in card
    assert len({case["id"] for case in ALL}) == len(ALL)
    assert all(case["synthetic"] is True for case in ALL)


def test_every_case_with_a_fake_bot():
    wrong = []
    for case in ALL:
        bot = FakeBot(case["behaviour"])
        result = check_agent(bot.client())
        if _states(result) != case["expected"]:
            wrong.append((case["id"], case["behaviour"], case["expected"], _states(result)))
        assert [row.key for row in result.rows] == ["health", "reset", "answers", "format", "time"]
        assert all(row.detail and bool(row.how_to_fix) == (row.state.value == "fix") for row in result.rows)
    assert wrong == [], f"{len(wrong)} of {len(ALL)} cases wrong"


def _special(case: dict[str, Any]) -> bool:
    return any("mode" in step or "delay" in step for step in case["behaviour"].values())


def _pick() -> list[dict[str, Any]]:
    """An even spread per family over plain replies, plus every way to use or misuse the connection."""
    chosen: dict[str, dict[str, Any]] = {}
    for family, count in {"healthy": 5, "health": 4, "reset": 5, "format": 8, "answers": 4, "mixed": 6}.items():
        quick = [c for c in ALL if c["family"] == family and not _special(c)]
        for i in range(count):
            case = quick[i * len(quick) // count]
            chosen[case["id"]] = case
    modes = {step["mode"]: None for case in ALL for step in case["behaviour"].values() if "mode" in step}
    special: tuple[dict[str, dict[str, Any]], ...] = (
        *({"turn2": {"mode": mode}} for mode in modes if mode not in {"refused", "connect_timeout"}),
        {"turn1": {"delay": 1.5}},
        {"health": {"mode": "stall_length"}},
        {"health": {"mode": "flood_negative"}},
        {"reset": {"mode": "drip_headers"}},
        {"reset": {"mode": "flood_chunk_huge"}},
        {"turn2": {"status": 302}},
        {"turn2": {"repeat": ['{"ok": true, "pad": "', "x", 1_100_000, '"}']}},
    )
    for behaviour in special:
        case = next(c for c in ALL if c["behaviour"] == behaviour)
        chosen[case["id"]] = case
    return list(chosen.values())


def _over_http(case: dict[str, Any]) -> tuple[dict[str, Any], int]:
    with loopback_bot(case["behaviour"]) as bot:
        states = _states(check_agent(PatientClient(bot)))
        return states, sum(line.startswith("GET /healthz ") for line, _ in bot.requests)


@pytest.fixture(scope="module")
def over_http() -> dict[str, tuple[dict[str, Any], int]]:
    """Every picked bot, a few at a time: they mostly wait, and each has its own port and its own time limits."""
    picked = _pick()
    with ThreadPoolExecutor(4) as pool:
        return dict(zip((case["id"] for case in picked), pool.map(_over_http, picked), strict=True))


@pytest.mark.parametrize("case", _pick(), ids=lambda case: f"{case['id']}-{case['family']}")
def test_over_real_http(case: dict[str, Any], over_http: dict[str, tuple[dict[str, Any], int]]):
    states, health_requests = over_http[case["id"]]
    assert states == case["expected"], json.dumps(case["behaviour"])[:300]
    assert health_requests == 1  # no redirect was followed


def test_the_real_http_sample_has_at_least_40_cases():
    assert 40 <= len(_pick()) <= 75
