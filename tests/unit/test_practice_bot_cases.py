"""The practice bot against the synthetic dataset: every case with a scripted model, a sample over loopback HTTP."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from practice_bot_sim import (
    CASES,
    ScriptedGemini,
    ScriptedModel,
    call,
    fake_ollama,
    gemini_wire,
    load_cases,
    play,
    saved_state,
    send,
    served,
    wire,
)

from vaa_reference_agent.contract import Turn, TurnRequest
from vaa_reference_agent.gemini import GeminiModel
from vaa_reference_agent.llm import ChatModel, OllamaModel
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
ALL = load_cases()


@pytest.fixture
def generator(monkeypatch: pytest.MonkeyPatch) -> Any:
    spec = importlib.util.spec_from_file_location("make_bot_cases", ROOT / "scripts" / "make_practice_bot_cases.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # its dataclasses look themselves up here
    spec.loader.exec_module(module)
    return module


def test_committed_file_is_what_the_generator_writes(generator: Any):
    cases = generator.make_cases()
    assert generator.render(cases) == CASES.read_bytes()
    total, different, strict = generator.counts(cases)
    assert total == len(ALL) and total >= different >= strict >= 1000
    card = (ROOT / "docs" / "DATA_CARD.md").read_text(encoding="utf-8")
    assert f"{total:,} calls" in card
    assert f"{different:,} when ids and numbers are ignored" in card
    assert f"{strict:,} when everything said is ignored too" in card


def test_generator_does_not_know_the_bot():
    source = (ROOT / "scripts" / "make_practice_bot_cases.py").read_text(encoding="utf-8")
    assert "import vaa" not in source and "from vaa" not in source


def test_cases_are_labelled_and_cover_every_tool():
    assert len({case["id"] for case in ALL}) == len(ALL)
    assert all(case["synthetic"] is True for case in ALL)
    ran = {
        (tool["name"], tool["result"]["ok"])
        for case in ALL
        for turn in case["turns"]
        for tool in turn.get("expect", {}).get("tool_calls", ())
    }
    names = ("lookup_account", "record_promise", "schedule_callback", "transfer_to_human", "end_call")
    assert {(name, ok) for name in names for ok in (True, False)} <= ran


def _run(case: dict[str, Any], model: ScriptedModel) -> list[str]:
    """Play a case like the page does: a failed turn is not added to the history. Returns what went wrong."""
    agent = LLMAgent(model)
    history: tuple[Turn, ...] = ()
    wrong = []
    for number, turn in enumerate(case["turns"], 1):
        if "reset" in turn:
            agent.reset("c1")
            history = ()
            continue
        model.steps, model.seen = list(turn["model"]), []
        # a caller who says nothing after a reset would get the opening line, so the dataset never does that
        got = play(agent, TurnRequest("c1", turn["say"], history, case["context"]))
        got["tools_offered"] = [seen.tools is not None for seen in model.seen]
        got["state"] = saved_state(agent)
        if got != turn["expect"]:
            wrong.append(f"{case['id']} turn {number}: expected {turn['expect']}, got {got}")
        if model.steps:
            wrong.append(f"{case['id']} turn {number}: {len(model.steps)} answers not asked for")
        if "reply" in got:
            said = (Turn("user", turn["say"]),) if turn["say"] else ()
            history = (*history, *said, Turn("agent", got["reply"]))
    return wrong


@pytest.mark.parametrize("model", [ScriptedModel, ScriptedGemini])
def test_every_case(model: type[ScriptedModel]):
    wrong = [problem for case in ALL for problem in _run(case, model())]
    assert wrong == [], f"{len(wrong)} turns wrong in {len(ALL)} cases, first: {wrong[0][:2000]}"


def _sample() -> list[dict[str, Any]]:
    """Two cases of every kind that can be played over a socket without waiting."""
    chosen = []
    for kind in dict.fromkeys(case["kind"] for case in ALL):
        plain = [c for c in ALL if c["kind"] == kind and '"fail"' not in json.dumps(c)]
        chosen += [plain[0], plain[len(plain) // 2]]
    return chosen


# fewer for Gemini, to save time: both clients share the HTTP code
@pytest.mark.parametrize(
    ("case", "google"),
    [
        *(pytest.param(case, False, id=f"{case['id']}-{case['kind']}") for case in _sample()),
        *(pytest.param(case, True, id=f"{case['id']}-{case['kind']}-gemini") for case in _sample()[::4]),
    ],
)
def test_over_real_http(case: dict[str, Any], google: bool):
    steps: list[dict[str, Any]] = []

    def model(url: str) -> ChatModel:
        return GeminiModel("gemini:fake-1", "test-key", url) if google else OllamaModel("fake:1b", url)

    in_wire = gemini_wire if google else wire
    with (
        fake_ollama(lambda handler: send(handler, *in_wire(steps.pop(0)))) as server,
        served(LLMAgent(model(server.url))) as port,
    ):
        history: list[dict[str, str]] = []
        for turn in case["turns"]:
            if "reset" in turn:
                assert call(port, "POST", "/reset", {"conversation_id": "c1"})[0] == 200
                history = []
                continue
            steps[:] = turn["model"]
            body = {
                "schema_version": "1",
                "conversation_id": "c1",
                "history": history,
                "user_utterance": turn["say"],
                "scenario_context": case["context"],
            }
            status, _, raw = call(port, "POST", "/turn", body)
            reply, expect = json.loads(raw), turn["expect"]
            assert (status, steps) == (expect["status"], [])
            if status != 200:
                assert set(reply) == {"error", "message"} and reply["error"] == expect["error"]
                continue
            assert reply["latency_ms"] >= 0
            assert reply["agent_utterance"] == expect["reply"]
            assert (reply["tool_calls"], reply["end_call"]) == (expect["tool_calls"], expect["end_call"])
            if turn["say"]:
                history.append({"role": "user", "text": turn["say"]})
            history.append({"role": "agent", "text": reply["agent_utterance"]})
