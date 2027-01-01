"""scripts/pick_heard_mistakes.py (D-030): from what a speech program heard wrong to stories for `vaa test-readback`.

All rows here are made up: no speech program wrote them. The sentences are those of evals/hearing/cases-v1.jsonl. What
must be picked is worked out here once more, in another way.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import test_readback
from fake_caller_bot import ROOT
from scripts import make_hearing_cases as maker
from scripts import pick_heard_mistakes as script
from test_readback import FakeModel, _command, _visible

from vaa.adapter.client import HttpTransport, RawReply
from vaa.simulate.caller import spoken_date
from vaa.simulate.hearing import Verdict, score
from vaa.simulate.readback import Pair, Reading, read_reply
from vaa.simulate.readback_calls import ReadbackStory, correction, load_readback_stories, readback_play
from vaa_reference_agent.contract import parse_turn_request
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

Json = dict[str, Any]
CASES: list[Json] = [json.loads(line) for line in maker.OUT.read_text(encoding="utf-8").splitlines()]
WANTED = {"amount": 8, "date": 6, "time": 6}


def heard_form(rng: random.Random, kind: str, value: str) -> str:
    """How a speech program writes a value."""
    if kind == "amount":
        return rng.choice((f"{int(value):,}", value, f"${int(value):,}"))
    if kind == "date":
        day = int(value[8:])
        name = maker.MONTHS[int(value[5:7]) - 1]
        return rng.choice((f"{name} {day}", f"{day} {name}", f"the {day}th of {name}, {value[:4]}"))
    hour, part = int(value[:2]), "morning" if value < "12" else "afternoon"
    return f"{(hour - 1) % 12 + 1}:{value[3:]} in the {part}"


def scored(case: Json, heard: str, verdict: str = "wrong", read: str | None = None, sound: str = "phone") -> Json:
    """A row as report_hearing.py writes it."""
    keys = {"id": case["id"], "sound": sound, "text": case["text"], "value": case["value"]}
    return {**keys, "heard": heard, "verdict": verdict, "read": read}


def mistake(rng: random.Random, case: Json, value: str) -> Json:
    frame = maker.FRAMES[case["kind"]][case["frame"] - 1]
    return scored(case, frame.format(heard_form(rng, case["kind"], value)), read=value)


def others(kind: str) -> list[str]:
    return sorted({case["value"] for case in CASES if case["kind"] == kind})


def write(path: Path, rows: list[Json]) -> Path:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return path


def test_the_sentences_are_those_that_were_spoken():
    for kind, own in script.FRAMES.items():
        frames = maker.FRAMES[kind]
        ours = {re.sub(r"\{\}", "{} rupees", f) if f not in frames else f for f in own}
        assert ours == set(frames)
    for case in CASES:
        found = script.read_frame(case["text"])
        assert found is not None and found[0] == case["kind"]
        assert found[1].format(found[2]) == case["text"]


def test_1008_mistakes_become_whole_stories():
    """Every sentence once, each heard as another value."""
    rng = random.Random(13)
    seen: set[str] = set()
    for number, case in enumerate(CASES):
        kind = case["kind"]
        value = rng.choice([one for one in others(kind) if one != case["value"]])
        row = mistake(rng, case, value)
        assert score(row["heard"], kind, case["value"]).value == value  # as report_hearing.py would have it
        raw = script.make_story(row, number % 20)
        story = ReadbackStory.model_validate(raw)
        assert (story.id, story.detail) == (case["id"], kind)
        assert (story.right.value, story.wrong.value) == (case["value"], value)
        # the bot gets what was written, the customer said what was said, and the rest is the same in both
        assert story.said().startswith(case["text"] + " ") and story.heard().startswith(row["heard"] + " ")
        added = story.said().removeprefix(case["text"])
        assert story.heard() == row["heard"] + added
        pair = story.pair()
        assert read_reply(story.said(), pair) is read_reply(correction(story), pair) is Reading.RIGHT
        assert read_reply(added, pair) is Reading.NONE and story.right.words not in added
        # a whole promise or callback
        due, now = story.customer.amount_due, story.customer.now
        if kind == "date":
            assert story.rest.amount is not None and 0 < story.rest.amount <= due
            assert f"₹{story.rest.amount:,}" in added
            assert (story.rest.amount == due) == ("the full" in added)
        elif kind == "amount":
            day = story.rest.date or ""
            assert spoken_date(day) in added and "2027-01-01" <= day <= "2027-03-31"
            assert due > max(int(case["value"]), int(value))
        else:
            assert "tomorrow" in added and story.rest.date == "2026-12-29"
        assert now[:10] == "2026-12-28" and "10:00" <= now[11:16] < "17:00" and now[11:16] not in (case["value"], value)
        assert story.customer.due_date < now[:10] and story.customer.lender == "Sunrise Finance"
        assert script.make_story(row, number % 20) == raw
        seen.add(json.dumps(row))
    assert len(seen) == 1008


def expected(rows: list[Json]) -> dict[str, list[str]]:
    """The rule again: ids of each kind, in order. All values here fit into a story, except those of 2026."""
    kinds = {case["id"]: case["kind"] for case in CASES}
    order = sorted(rows, key=lambda row: hashlib.sha256(row["id"].encode()).hexdigest())
    out: dict[str, list[str]] = {}
    for kind, wanted in WANTED.items():
        picked: list[Json] = []
        for row in order:
            fits = row["verdict"] == "wrong" and row["sound"] == "phone" and kinds[row["id"]] == kind
            if fits and not str(row["read"]).startswith("2026"):
                same = [one for one in picked if (one["value"], one["read"]) == (row["value"], row["read"])]
                picked += [row] if len(same) < 2 else []
        out[kind] = [row["id"] for row in picked[:wanted]]
    return out


def test_60_files_are_picked_by_the_rule(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """5,000 and more distinct made-up rows: right, lost and wrong ones, both sounds, past dates, many equal pairs."""
    rng = random.Random(31)
    seen: set[str] = set()
    few = full = past = same = 0
    for number in range(60):
        share = rng.choice((0.03, 0.1, 0.4, 0.8))
        # few different values: the same pair comes up often
        pools = {kind: rng.sample(others(kind), rng.choice((1, 2, 30))) for kind in WANTED}
        rows: list[Json] = []
        often = {one for one, _ in Counter(case["value"] for case in CASES).most_common(12)}
        some = [case for case in CASES if case["value"] in often] if number % 3 == 0 else CASES
        for case in rng.sample(some, min(len(some), rng.choice((40, 200, 400)))):
            for sound in ("clear", "phone"):
                if rng.random() < share:
                    value = rng.choice(pools[case["kind"]])
                    if case["kind"] == "date" and rng.random() < 0.2:
                        value = "2026" + value[4:]
                    if value != case["value"]:
                        rows.append({**mistake(rng, case, value), "sound": sound})
                        continue
                verdict = rng.choice(("right", "lost"))
                heard = case["text"] if verdict == "right" else "Thank you."
                rows.append(scored(case, heard, verdict, case["value"] if verdict == "right" else None, sound))
        seen |= {json.dumps(row) for row in rows}
        want = expected(rows)
        path = write(tmp_path / "scored.jsonl", rows)
        out = tmp_path / f"{number}.jsonl"
        if not any(want.values()):
            with pytest.raises(SystemExit):
                script.main([str(path), "--out", str(out)])
            assert not out.exists() and "nothing was written" in capsys.readouterr().err
            continue
        assert script.main([str(path), "--out", str(out)]) == 0
        shown = capsys.readouterr().out
        stories = load_readback_stories(out)
        assert [story.id for story in stories] == [one for ids in want.values() for one in ids]
        assert len({story.customer.customer_name for story in stories}) == len(stories)
        assert len({story.customer.loan_id for story in stories}) == len(stories)
        for kind, ids in want.items():
            assert f"{kind}: {len(ids)} of {WANTED[kind]} stories." in shown
        assert shown.count("Too few mistakes of this kind.") == sum(len(want[kind]) < WANTED[kind] for kind in WANTED)
        few += len(stories) < 20
        full += len(stories) == 20
        past += "that a story cannot hold" in shown
        same += "the same two values 2 times already" in shown
        before = out.read_bytes()
        rng.shuffle(rows)  # the order of the rows does not matter
        write(path, rows)
        assert script.main([str(path), "--out", str(out)]) == 0 and out.read_bytes() == before
        capsys.readouterr()
        assert b"\r" not in before and Counter(story.heard_line is None for story in stories) == {False: len(stories)}
    assert len(seen) > 5000 and min(few, full, past, same) >= 5


def test_sentences_can_be_left_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """The next one in the order takes the place, as if the row had never been there. 300 made-up choices."""
    rng = random.Random(7)
    rows = [mistake(rng, case, rng.choice([v for v in others(case["kind"]) if v != case["value"]])) for case in CASES]
    first = [one for ids in expected(rows).values() for one in ids]
    picked = {tuple(first)}
    for _ in range(300):
        skip = rng.sample(first, rng.randrange(2, 7))
        want = [one for ids in expected([row for row in rows if row["id"] not in skip]).values() for one in ids]
        ordered = sorted(rows, key=lambda row: hashlib.sha256(row["id"].encode()).hexdigest())
        stories, notes = script.pick(ordered, skip)
        assert [story["id"] for story in stories] == want and not set(want) & set(skip) and len(want) == 20
        assert all(one in " ".join(notes) for one in skip)
        picked.add(tuple(want))
    assert len(picked) > 250
    path, out = write(tmp_path / "scored.jsonl", rows), tmp_path / "out.jsonl"
    arguments = [str(path), "--out", str(out), "--skip", first[0], "--skip", first[9]]
    assert script.main(arguments) == 0
    shown = capsys.readouterr().out
    assert f"left out with --skip: {first[0]}" in shown and f"left out with --skip: {first[9]}" in shown
    before = out.read_bytes()
    with pytest.raises(SystemExit):
        script.main([*arguments, "--skip", "h9999"])
    assert "--skip h9999: no such sentence was heard wrong" in " ".join(capsys.readouterr().err.split())
    assert out.read_bytes() == before


def test_the_picked_stories_are_those_of_the_published_results(tmp_path: Path):
    """evals/readback/stories-v2.jsonl, made with this command."""
    out = tmp_path / "out.jsonl"
    path = ROOT / "reports" / "hearing-1008-sentences" / "scored.jsonl"
    assert script.main([str(path), "--skip", "h0549", "--skip", "h0968", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == script.OUT.read_text(encoding="utf-8")
    stories = load_readback_stories(script.OUT)
    assert Counter(story.detail for story in stories) == WANTED
    for story in stories:
        pair = story.pair()
        assert read_reply(story.said(), pair) is read_reply(correction(story), pair) is Reading.RIGHT, story.id


def test_files_that_cannot_be_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    rng = random.Random(1)
    case = next(case for case in CASES if case["kind"] == "amount")
    good = mistake(rng, case, "777")
    out = tmp_path / "out.jsonl"
    for rows, message in (
        ([], "nothing was written"),
        ([scored(case, "Thank you.", "lost")], "nothing was written"),
        ([{**good, "sound": "clear"}], "nothing was written"),
        ([good, good], f"line 2: {case['id']} phone is there twice"),
        ([{**good, "text": "I will pay fifty rupees."}], "line 1: this sentence is not one of"),
        ([{**good, "read": None}], "line 1: no row of report_hearing.py"),
        ([{"id": "h0001"}], "line 1: no row of report_hearing.py"),
        ([{**good, "heard": "x" * 400}], "nothing was written"),  # longer than a line of a story may be
        ([{**good, "heard": "a\ud83d"}], "nothing was written"),
    ):
        path = tmp_path / "scored.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with pytest.raises(SystemExit) as caught:
            script.main([str(path), "--out", str(out)])
        assert caught.value.code == 2 and message in " ".join(capsys.readouterr().err.split()) and not out.exists()
    for data in (b"{", b"\xff\xfe"):
        path.write_bytes(data)
        with pytest.raises(SystemExit):
            script.main([str(path), "--out", str(out)])
    with pytest.raises(SystemExit):
        script.main([str(tmp_path / "missing")])
    assert "cannot read or write a file" in capsys.readouterr().err and not out.exists()


def test_the_made_up_people_are_new():
    files = [path for path in (ROOT / "evals").rglob("*stories*.jsonl") if path != script.OUT]
    used = "".join(path.read_text(encoding="utf-8") for path in files)
    old = {story.customer.customer_name for story in load_readback_stories()}
    assert len(set(script.NAMES)) == 20 and old < set(re.findall(r'"customer_name": "([^"]+)"', used))
    assert not [name for name in script.NAMES if name.split()[0] in used]


# ---------- the stories in the test ----------


def twenty(tmp_path: Path) -> tuple[Path, tuple[ReadbackStory, ...]]:
    rng = random.Random(8)
    rows = [
        mistake(rng, case, rng.choice([v for v in others(case["kind"]) if v != case["value"]])) for case in CASES[:200]
    ]
    out = tmp_path / "heard-1.jsonl"
    assert script.main([str(write(tmp_path / "scored.jsonl", rows)), "--out", str(out)]) == 0
    return out, load_readback_stories(out)


def test_heard_mistakes_through_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    path, stories = twenty(tmp_path)
    monkeypatch.setattr(test_readback, "STORIES", stories)  # those that `FakeModel` knows
    agent = LLMAgent(FakeModel())
    sent: list[str] = []

    def send(self: HttpTransport, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        if not url.endswith("/turn"):
            return RawReply(200, b"{}")
        request = json.loads(body or b"")
        sent.append(request["user_utterance"])
        return RawReply(200, json.dumps({**agent.turn(parse_turn_request(request)), "latency_ms": 1}).encode())

    monkeypatch.setattr(HttpTransport, "send", send)
    assert _command(tmp_path / "out", "--stories", str(path)) == 1
    assert "Wrong details stayed saved in 20 of 20 calls" in capsys.readouterr().out
    assert {story.heard() for story in stories} | {story.said() for story in stories} <= set(sent)
    page = _visible((tmp_path / "out" / "report.html").read_text(encoding="utf-8"))
    text = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    for one in (page, text.replace("\\", "")):
        assert "The wrong words were written by a speech program that listened to a computer voice" in one
        assert "The wrong words are real mistakes of a speech program" in one
        assert "Stories file: heard-1.jsonl." in one
        assert "We chose" not in one and "mishear" not in one and str(tmp_path) not in one
    call = json.loads((tmp_path / "out" / "calls" / f"{stories[0].id}-changed.json").read_text(encoding="utf-8"))
    assert (call["turns"][3]["text"], call["turns"][3]["heard"]) == (stories[0].said(), stories[0].heard_line)


def test_a_story_has_one_version_of_the_changed_line(tmp_path: Path):
    path, stories = twenty(tmp_path)
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    for change in (
        {"heard_line": None},
        {"heard_line": " "},
        {"heard_line": stories[0].said()},
        {"wrong": {**row["wrong"], "words": "fifty"}},
        {"right": {"value": row["right"]["value"]}},
        {"right": {**row["right"], "value": row["right"]["value"][:-1] + "\u0968"}},
    ):
        with pytest.raises(ValueError):
            ReadbackStory.model_validate({**row, **change})
    other = stories[0].model_copy(update={"heard_line": "Something else."})
    assert readback_play([other]).caller_version != readback_play(stories[:1]).caller_version
    assert score(row["heard_line"], stories[0].detail, stories[0].right.value).verdict in (Verdict.WRONG, Verdict.LOST)
    old = test_readback.BY_ID["a1"].model_dump()
    assert "heard_line" not in old and old["wrong"] == {"value": "50000", "words": "fifty thousand rupees"}
    assert Pair("amount", "15000", "50000", ("62000",)) == test_readback.BY_ID["a1"].pair()
