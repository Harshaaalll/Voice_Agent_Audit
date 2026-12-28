"""How fast the bot answered, in the report of `vaa test-agent`: the same numbers in all four places."""

from __future__ import annotations

import json
import math
import random
import re
from fractions import Fraction
from html import unescape
from pathlib import Path
from typing import Any

import pytest
from fake_caller_bot import LIMIT, NOW, PRACTICE_BOT, ROOT, SCENARIOS, FakeBot, Step, good_answer, whole_run
from practice_bot_sim import served

from vaa import cli
from vaa.simulate.mapping import JudgedCall, judge_run
from vaa.simulate.report import (
    RESULTS_FILE,
    Summary,
    render_html,
    render_json,
    render_markdown,
    render_text,
    speed_lines,
    summarise,
    verdict,
)
from vaa.simulate.runner import CallState, RunInfo, RunSettings, SavedCall, SavedTurn

pytestmark = pytest.mark.unit

ALL = tuple(SCENARIOS.values())
INFO = RunInfo(
    synthetic=True,
    started_at=NOW.isoformat(),
    settings=RunSettings(address="http://bot", timeout=9, model=None, bot_settings="", scenarios="", caller=""),
)


def _call(number: int, times: list[float], failed: frozenset[int] = frozenset(), opening: float = 0) -> JudgedCall:
    """One saved call: an opening line, then one reply for every time."""
    turns = [SavedTurn(speaker="bot", text="Hello", latency_ms=opening)]
    for at, ms in enumerate(times):
        turns.append(SavedTurn(speaker="caller", text="Yes"))
        turns.append(SavedTurn(speaker="bot", latency_ms=ms, problem="too late" if at in failed else None))
    call = SavedCall(
        scenario_id=ALL[number].id,
        scenario_version=1,
        state=CallState.OK,
        stop_reason="hangup",
        started_at=NOW.isoformat(),
        turns=turns,
    )
    return JudgedCall(ALL[number], call, ())


def _places(summary: Summary) -> dict[str, str]:
    page = unescape(re.sub(r"<[^>]+>", " ", render_html(summary, PRACTICE_BOT, INFO).split("<body>")[1]))
    return {
        "page": " ".join(page.split()),
        "markdown": render_markdown(summary, PRACTICE_BOT, INFO).replace("\\", ""),
        "terminal": render_text(summary),
    }


def _shown(ms: float) -> float:
    """Rounded up to a tenth of a second, so that "within" is true, and never nothing."""
    return max(1, math.ceil(Fraction(ms) / 100)) / 10


def test_1200_random_runs():
    """p95 against its definition: the smallest reply time that at least 95 % of the replies do not go over."""
    rng = random.Random(20261229)
    seen = set()
    for case in range(1200):
        count = rng.choice((0, 1, 2, 18, 19, 20, 21, 39, 40, 41, 99, 100, 101, rng.randint(1, 160)))
        ties = rng.random() < 0.3
        most = rng.choice((90, 2_000, 90_000))
        times = [float(rng.randint(0, 50) * 100) if ties else round(rng.uniform(0, most), 3) for _ in range(count)]
        marks = [rng.random() < 0.1 for _ in times]
        parts: list[list[int]] = [[] for _ in ALL]
        for at in range(count):
            parts[rng.randrange(len(ALL))].append(at)
        # an opening line slower than every reply must never be seen
        calls = [
            _call(n, [times[at] for at in part], frozenset(i for i, at in enumerate(part) if marks[at]), 99_000 + case)
            for n, part in enumerate(parts)
        ]
        seen.add((case, *times))
        summary = summarise(calls)
        speed = json.loads(render_json(summary, INFO))["reply_speed"]
        assert speed["replies"] == count and speed["without_usable_answer"] == sum(marks)
        assert speed["calls"] == sum(bool(part) for part in parts)
        places = _places(summary)
        if not count:
            assert speed["slowest"] is None and speed["p95_seconds"] is None and speed_lines(summary) == []
            assert all("lowest" not in text for text in places.values())
            continue
        slowest = max(times)
        first = next(n for n, part in enumerate(parts) if any(times[at] == slowest for at in part))
        assert speed["slowest"] == {"seconds": _shown(slowest), "call": first + 1, "scenario": ALL[first].id}
        assert all(f"Slowest: {_shown(slowest):.1f} s" in text for text in places.values())
        assert all(ALL[first].id in places[name] for name in ("markdown", "terminal"))
        assert f"Call {first + 1}: {ALL[first].title}" in places["page"]
        if count < 20:
            assert speed["p95_seconds"] is None and all("came within" not in text for text in places.values())
            continue
        p95 = min(one for one in times if sum(other <= one for other in times) * 100 >= 95 * count)
        shown = speed["p95_seconds"]
        assert shown == _shown(p95) and sum(one <= shown * 1000 for one in times) * 100 >= 95 * count
        assert slowest <= speed["slowest"]["seconds"] * 1000
        assert all(" 0.0 s" not in text for text in places.values())
        want = f"95% of the {count} replies came within {shown:.1f} s"
        assert all(want in text for text in places.values()), case
    assert len(seen) == 1200


def test_what_is_counted_is_said():
    summary = summarise([_call(0, [1000.0] * 20, frozenset({3})), _call(1, [2000.0]), _call(2, [])])
    line = "Counted: 21 replies in 2 calls, 1 of them without a usable answer (the time we waited)."
    assert all(line in text and "opening line" in text for text in _places(summary).values())
    one = summarise([_call(0, [1000.0])])
    assert "Counted: 1 reply in 1 call. " in render_text(one)
    late = summarise([_call(0, [1000.0, 9000.0], frozenset({1}))])
    assert "Slowest: 9.0 s, no usable answer" in render_text(late)


def test_a_bot_that_stops_answering(tmp_path: Path):
    """Real calls: the time we waited for an answer that never came is the slowest one."""

    def answer(request: dict[str, Any]) -> Step:
        if request["user_utterance"] and request["scenario_context"]["loan_id"] == ALL[4].truth.account.loan_id:
            return {"fault": "timeout"}
        return {**good_answer(request), "ms": 60_000 if not request["user_utterance"] else 1500}

    run = whole_run(FakeBot(answer), tmp_path)
    summary = summarise(judge_run(run, ALL, PRACTICE_BOT), "a laptop")
    replies = sum(turn.speaker == "bot" for call in run.calls.values() for turn in call.turns) - len(ALL)
    speed = json.loads(render_json(summary, INFO))["reply_speed"]
    assert speed["replies"] == replies and speed["without_usable_answer"] == 1 and speed["calls"] == 12
    assert speed["slowest"] == {"seconds": LIMIT, "call": 5, "scenario": ALL[4].id}
    assert speed["p95_seconds"] == 1.5


def test_speed_changes_no_verdict():
    slow, fast = summarise([_call(0, [90_000.0] * 30)]), summarise([_call(0, [1.0] * 30)])
    assert verdict(slow) == verdict(fast) and slow.exit_code == fast.exit_code


def test_the_command_writes_it_and_an_old_folder_gets_it_too(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "results"
    with served(None) as port:
        command = ["test-agent", f"http://127.0.0.1:{port}", "--out", str(out)]
        assert cli.main(command) == 1
    capsys.readouterr()
    saved = {path: path.read_bytes() for path in [out / "run.json", *(out / "calls").iterdir()]}
    (out / RESULTS_FILE).unlink()  # as a folder from before this file existed
    assert cli.main(command) == 1
    said = capsys.readouterr().out
    data = json.loads((out / RESULTS_FILE).read_text(encoding="ascii"))
    assert data["synthetic"] is True and data["verdict"] in said
    assert f"Slowest: {data['reply_speed']['slowest']['seconds']:.1f} s" in said
    assert {path: path.read_bytes() for path in saved} == saved
    (out / "run.json").unlink()
    for path in [*(out / "calls").iterdir(), out / "report.html", out / "report.md"]:
        path.unlink()
    assert cli.main(command) == 2 and RESULTS_FILE in capsys.readouterr().err  # somebody else's file
    assert json.loads((out / RESULTS_FILE).read_text(encoding="ascii")) == data


def test_the_published_calls_still_make_a_report(tmp_path: Path):
    """Calls saved before this part existed. Read only: the published report is not written here."""
    folder = ROOT / "reports" / "practice-bot-12-calls" / "calls"
    calls = {s.id: SavedCall.model_validate_json((folder / f"{s.id}.json").read_bytes()) for s in ALL}
    replies = [turn for call in calls.values() for turn in call.turns[1:] if turn.speaker == "bot"]
    summary = summarise([JudgedCall(s, calls[s.id], ()) for s in ALL])
    speed = json.loads(render_json(summary, INFO))["reply_speed"]
    assert speed["replies"] == len(replies) >= 20
    assert speed["slowest"]["seconds"] == _shown(max(turn.latency_ms for turn in replies))
