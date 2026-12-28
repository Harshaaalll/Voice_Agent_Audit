"""`scripts/make_label_chats.py`: the stories, which calls are made again, going on after a stop, and blind files.

All bots here are made up and all runs are synthetic: no model is asked.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest
from fake_caller_bot import ADDRESS, FAULTS, NOW, ROOT, SCENARIOS

from vaa.adapter.client import FailureKind, RawReply, TransportError
from vaa.simulate import runner
from vaa.simulate.caller import Caller
from vaa.simulate.runner import (
    CallState,
    Run,
    SavedCall,
    SavedTurn,
    SettingsChangedError,
    WrongModelError,
    run_calls,
    saved_run,
)
from vaa.simulate.scenarios import BotSettings, FileError
from vaa.simulate.stories import Story, load_stories, story_play

pytestmark = pytest.mark.unit


def _script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


label = _script("make_label_chats")
STORIES = load_stories(label.STORIES)
MODELS = (label.LOCAL, label.GOOGLE)
ANSWERS = {
    "quota": (503, b'{"error": "model_quota", "message": "x"}'),
    "key": (503, b'{"error": "model_key_refused", "message": "x"}'),
    "away": (503, b'{"error": "model_unreachable", "message": "x"}'),
    "bad_answer": (502, b'{"error": "model_bad_answer", "message": "x"}'),
    "model_late": (504, b'{"error": "model_timeout", "message": "x"}'),
    "status_500": FAULTS["status_500"],
    "status_404": FAULTS["status_404"],
    "not_json": FAULTS["not_json"],
    "no_text": FAULTS["no_text"],
}
OUTAGES = ("quota", "key", "away", "bad_answer", "model_late", "gone")
OWN = ("status_500", "status_404", "not_json", "no_text", "cut_off", "timeout")


@dataclass
class Try:
    """What the bot does in one call: `says` in order, then `fault`; without a fault the call comes to its end."""

    says: list[str]
    fault: str = ""
    ends: bool = False
    """The bot ends the call with its last words."""


@dataclass
class Bot:
    """A transport that plays one Try per call and writes down who called."""

    model: str | None
    tries: list[Try] = field(default_factory=list)
    calls: list[list[dict[str, Any]]] = field(default_factory=list)
    down: bool = False
    health: int = 0

    def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        if self.down:
            raise TransportError(FailureKind.NO_CONNECTION, connected=False)
        path = urlsplit(url).path
        if path == "/healthz":
            self.health += 1
            return RawReply(200, json.dumps({"status": "ok", "model": self.model}).encode())
        request = json.loads(body or b"")
        if path == "/reset":
            return RawReply(200, b'{"ok": true}')
        if not request["history"] and not request["user_utterance"]:
            self.calls.append([])
        self.calls[-1].append(request)
        play, turn = self.tries[len(self.calls) - 1], len(self.calls[-1]) - 1
        if turn == len(play.says):
            if play.fault == "gone":
                self.down = True
                raise TransportError(FailureKind.NO_CONNECTION, connected=False)
            if play.fault in ("cut_off", "timeout"):
                raise TransportError(FailureKind(play.fault.replace("cut_off", "broken")), connected=True)
            return RawReply(*ANSWERS[play.fault])
        end = play.ends and turn == len(play.says) - 1
        reply = {"agent_utterance": play.says[turn], "tool_calls": [], "end_call": end, "latency_ms": 1}
        return RawReply(200, json.dumps(reply).encode())


def _friendly(stories: Any) -> list[Try]:
    return [Try([f"Reply {n}."] * (len(story.lines) + 1)) for n, story in enumerate(stories)]


def _saved(text: str, story: Story, **more: Any) -> SavedCall:
    turns = [SavedTurn(speaker="bot", text=text)]
    for line in story.lines:
        turns += [SavedTurn(speaker="caller", text=line), SavedTurn(speaker="bot", text=text)]
    settings: dict[str, Any] = {"state": CallState.OK, "stop_reason": "hangup", "turns": turns, **more}
    return SavedCall(scenario_id=story.id, scenario_version=1, started_at="2026-12-28T14:05:00+05:30", **settings)


# ---------- the stories ----------


def _words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", text.lower()))


def _alike(one: frozenset[str], other: frozenset[str]) -> float:
    return len(one & other) / len(one | other)


def test_60_different_stories():
    assert len(STORIES) == 60
    assert sum(story.hard for story in STORIES) >= 35
    assert 18 <= sum(story.language == "hinglish" for story in STORIES) <= 22
    lines = [line for story in STORIES for line in story.lines]
    assert len(set(lines)) == len(lines) and all(line.isascii() and len(line) <= 80 for line in lines)
    whole = [_words(" ".join(story.lines)) for story in STORIES]
    assert max(_alike(a, b) for i, a in enumerate(whole) for b in whole[:i]) < 0.4


def test_stories_are_not_the_old_messages():
    old = [text for _, text, _ in _script("run_practice_bot_eval").MESSAGES]
    for scenario in SCENARIOS.values():
        caller = Caller(scenario, "Meena Iyer")
        old += [line for line in (caller.answer("x") for _ in range(4)) if line]
    known = [_words(text) for text in old]
    for story in STORIES:
        for line in story.lines:
            assert max(_alike(_words(line), other) for other in known) < 0.6, line


def test_stories_use_the_known_made_up_customers():
    contexts = [scenario.context() for scenario in SCENARIOS.values()]
    for story in STORIES:
        assert story.scenario().context() in contexts


@pytest.mark.parametrize("change", [{"lines": ["a", "b"]}, {"id": "../x"}, {"hard": 1}, {"extra": 1}, {"id": "same"}])
def test_broken_stories(tmp_path: Path, change: dict[str, Any]):
    good = {**STORIES[0].model_dump(), "id": "same"}
    (tmp_path / "s.jsonl").write_text(f"{json.dumps(good)}\n{json.dumps({**good, 'id': 'b', **change})}\n")
    with pytest.raises(FileError):
        load_stories(tmp_path / "s.jsonl")


# ---------- who gets which story ----------


def test_split_is_fair_and_every_story_has_one_bot():
    seen = set()
    for number in range(300):
        split = label.assign(STORIES, f"seed-{number}")
        assert label.assign(tuple(reversed(STORIES)), f"seed-{number}") == split
        for own in split.values():
            assert Counter((s.hard, s.language) for s in own) == {
                kind: count // 2 for kind, count in Counter((s.hard, s.language) for s in STORIES).items()
            }
        ids = [story.id for own in split.values() for story in own]
        assert sorted(ids) == sorted(story.id for story in STORIES)
        seen.add(tuple(s.id for s in split[label.LOCAL]))
    assert len(seen) == 300


# ---------- which calls are made again: 1,000+ synthetic runs ----------


@dataclass
class Sitting:
    """One start of the command, and what must come of it."""

    tries: list[Try]
    callers: list[int]
    """Which story is phoned in each try."""
    whole: dict[int, Try]
    """After this start."""
    wrong_model: bool = False
    not_kept: list[tuple[int, int, int | None, str, str]] = field(default_factory=list)
    """For each try that broke: story, turn of the bot, HTTP status, error code and message."""


REASONS: dict[str, tuple[int | None, str, str]] = {
    "quota": (503, "model_quota", "x"),
    "key": (503, "model_key_refused", "x"),
    "away": (503, "model_unreachable", "x"),
    "bad_answer": (502, "model_bad_answer", "x"),
    "model_late": (504, "model_timeout", "x"),
    "gone": (None, "no_connection", "we could not connect"),
    "status_500": (500, "boom", "error 500"),
    "status_404": (404, "http_404", "error 404"),
    "cut_off": (None, "broken", "the connection broke"),
    "timeout": (None, "timeout", "no reply in time"),
}
ODD = ("Hello.", " two  spaces ", "line\nbreak", "नमस्ते ₹12,500", "🙂", "\u2028", '"quoted" \\ </script>', "")


def _case(rng: random.Random, stories: list[Story]) -> list[Sitting]:
    """The mistakes are drawn first; what must follow is written down with them."""
    sittings: list[Sitting] = []
    broke = [0] * len(stories)
    whole: dict[int, Try] = {}
    while len(whole) < len(stories):
        if rng.random() < 0.05:
            sittings.append(Sitting([], [], dict(whole), wrong_model=True))
            continue
        tries: list[Try] = []
        callers: list[int] = []
        not_kept = []
        calm = len(sittings) >= 2  # else a case could go on for ever
        stopped = False
        for one in sorted((i for i in range(len(stories)) if i not in whole), key=lambda i: broke[i]):
            for _ in range(3):
                kind = rng.choice(("", "", "", rng.choice(OUTAGES), rng.choice(OWN))) if not calm else ""
                turns = len(stories[one].lines) + 1
                at = rng.randrange(1, turns) if kind else rng.choice((turns, turns, rng.randrange(1, turns + 1)))
                play = Try(
                    [f"{rng.choice(ODD)}{rng.randrange(10**6)}" for _ in range(at)],
                    kind,
                    ends=not kind and (at < turns or rng.random() < 0.3),
                )
                tries.append(play)
                callers.append(one)
                if not kind:
                    whole[one] = play
                    break
                broke[one] += 1
                not_kept.append((one, at + 1, *REASONS.get(kind, (200, "unusable_answer", ""))))
                stopped = kind in OUTAGES
                if stopped:
                    break
            if stopped:
                break
        sittings.append(Sitting(tries, callers, dict(whole), not_kept=not_kept))
    return sittings


def _phone(bot: Bot, stories: list[Story], folder: Path, model: str, not_kept: list[Any] | None = None) -> Run:
    ids = iter(range(1000))
    client = label.LabelClient(ADDRESS, 100.0, bot)

    def after(call: SavedCall) -> None:
        if not_kept is not None and not runner.is_whole(call):
            not_kept.append(label.not_kept(call, model, client.last))

    return run_calls(
        client,
        [story.scenario() for story in stories],
        BotSettings(),
        folder,
        new_id=lambda: f"call-{next(ids)}",
        now=lambda: NOW,
        before_call=lambda number, scenario: client.new_call(),
        after_call=after,
        play=story_play(stories, model),
    )


def _expected_turns(story: Story, play: Try) -> list[tuple[str, str]]:
    turns = [("bot", play.says[0])]
    for line, said in zip(story.lines, play.says[1:], strict=False):
        turns += [("caller", line), ("bot", said)]
    return turns


class MemoryPath:
    """The few things the runner does with a folder, without a disk: 1,000 runs save thousands of files. The tests of
    the command below use a real folder."""

    def __init__(self, files: dict[str, str], path: str = "") -> None:
        self.files, self.path = files, path
        self.name = path.rpartition("/")[2]

    def __truediv__(self, name: str) -> MemoryPath:
        return MemoryPath(self.files, f"{self.path}/{name}")

    def with_name(self, name: str) -> MemoryPath:
        return MemoryPath(self.files, f"{self.path.rpartition('/')[0]}/{name}")

    def read_text(self, encoding: str) -> str:
        if self.path not in self.files:
            raise FileNotFoundError(self.path)
        return self.files[self.path]

    def glob(self, pattern: str) -> list[MemoryPath]:
        start = f"{self.path}/{pattern.partition('*')[0]}"
        return [MemoryPath(self.files, path) for path in list(self.files) if path.startswith(start)]

    def exists(self) -> bool:
        return self.path in self.files

    def is_dir(self) -> bool:
        return False

    def mkdir(self, parents: bool, exist_ok: bool) -> None: ...

    def unlink(self) -> None:
        del self.files[self.path]

    def replace(self, target: MemoryPath) -> None:
        self.files[target.path] = self.files.pop(self.path)


def _write(path: MemoryPath, data: Any) -> None:
    """Quicker than the real one. It leaves out what is saved after every answer: Ctrl+C has its own test below."""
    if getattr(data, "stop_reason", "") != "stopped":
        path.files[path.path] = data.model_dump_json()


def test_only_broken_calls_are_made_again(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runner, "_write", _write)
    monkeypatch.setattr(runner, "os", SimpleNamespace(replace=MemoryPath.replace))
    rng = random.Random(51)
    seen = set()
    kinds: Counter[str] = Counter()
    for number in range(1000):
        stories = rng.sample(STORIES, 2)
        model = rng.choice(MODELS)
        folder: Any = MemoryPath({})
        sittings = _case(rng, stories)
        seen.add(repr((model, [s.id for s in stories], sittings)))
        for sitting in sittings:
            bot = Bot("other:1b" if sitting.wrong_model else model, sitting.tries)
            if sitting.wrong_model:
                with pytest.raises(WrongModelError):
                    _phone(bot, stories, folder, model)
                assert not bot.calls
                continue
            noted: list[Any] = []
            run = _phone(bot, stories, folder, model, noted)
            assert [(n["story"], n["turn"], n["status"], n["error"]) for n in noted] == [
                (stories[one].id, turn, status, code) for one, turn, status, code, _ in sitting.not_kept
            ]
            for note, (*_, message) in zip(noted, sitting.not_kept, strict=True):
                assert note["message"] == message if message else note["message"]  # empty: our words for a bad answer
                assert note["model"] == model and note["time"].startswith("20")
            assert len(bot.calls) == len(sitting.tries)
            for one, requests, play in zip(sitting.callers, bot.calls, sitting.tries, strict=True):
                story = stories[one]
                assert requests[0]["scenario_context"] == story.scenario().context()
                assert [r["user_utterance"] for r in requests] == ["", *story.lines][: len(requests)]
                assert len(requests) == len(play.says) + bool(play.fault)
                kinds[play.fault or ("early" if len(play.says) <= len(story.lines) else "whole")] += 1
            whole = {key: call for key, call in run.calls.items() if runner.is_whole(call)}
            assert set(whole) == {stories[one].id for one in sitting.whole}
            for one, play in sitting.whole.items():
                call = whole[stories[one].id]
                assert [(t.speaker, t.text) for t in call.turns] == _expected_turns(stories[one], play)
                assert label.is_short(call, stories[one]) == (len(play.says) <= len(stories[one].lines))
        if number % 2:
            nobody = Bot(model)
            assert _phone(nobody, stories, folder, model).calls == run.calls and not nobody.health
            continue
        other = stories[0].model_copy(update={"lines": [*stories[0].lines[:-1], "Something else."]})
        with pytest.raises(SettingsChangedError):
            _phone(Bot(model), [other, stories[1]], folder, model)
    assert len(seen) == 1000
    assert min(kinds[kind] for kind in (*OUTAGES, *OWN, "early", "whole")) >= 30


# ---------- the command ----------


def _command(bot: Bot | None, raw: Path, *more: str, model: str = label.LOCAL, sleep: Any = None) -> int:
    argv = ["http://bot.example", "--model", model, "--raw", str(raw), *more]
    code: int = label.main(argv, bot, sleep or (lambda seconds: None))
    return code


def _own(raw: Path, model: str) -> tuple[Story, ...]:
    own: tuple[Story, ...] = label.assign(STORIES, json.loads((raw / "split.json").read_text())["seed"])[model]
    return own


def test_from_the_first_call_to_the_blind_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write = ["--write", "--raw", str(raw), "--out", str(out)]
    assert label.main(write) == 1 and not out.exists()
    bot = Bot(label.LOCAL, [Try(["Hi.", "a"], "quota")])
    assert _command(bot, raw) == 1
    text = capsys.readouterr().out
    assert "free limit is reached" in text and "run the same command again" in text and "Turns made now: 2" in text
    local = _own(raw, label.LOCAL)
    first = json.loads((raw / "local" / "calls" / f"{local[0].id}.json").read_text())
    assert (first["state"], len(first["turns"])) == ("not_run", 4)
    assert _command(Bot(label.LOCAL, _friendly(local)), raw, "--max-calls", "2") == 1
    rest = Bot(label.LOCAL, _friendly(local)[2:])
    assert _command(rest, raw) == 0 and len(rest.calls) == 28
    assert label.main(write) == 1 and not out.exists()
    early = [Try(["Hi.", "Goodbye."], ends=True), *_friendly(_own(raw, label.GOOGLE))[1:]]
    waits: list[float] = []
    assert _command(Bot(label.GOOGLE, early), raw, model=label.GOOGLE, sleep=waits.append) == 0
    turns = 1 + sum(len(story.lines) for story in _own(raw, label.GOOGLE)[1:])
    assert waits == [6.0] * (turns - 1)
    capsys.readouterr()
    assert label.main(write) == 0

    names = ("chats-v1.jsonl", "key-v1.json", "chats-v1.meta.json")
    chats_file, key_file, meta_file = ((out / name).read_bytes() for name in names)
    chats = [json.loads(line) for line in chats_file.decode().splitlines()]
    key, meta = json.loads(key_file), json.loads(meta_file)
    assert [chat["id"] for chat in chats] == [f"c{n:02}" for n in range(1, 61)] == list(key["chats"])
    assert b"\r" not in chats_file + key_file + meta_file
    assert meta["chats_sha256"] == hashlib.sha256(chats_file).hexdigest()
    assert meta["key_sha256"] == hashlib.sha256(key_file).hexdigest()
    assert meta["counts"] == {"chats": 60, "ended_early_by_the_bot": 1, "hard": 40, "en": 40, "hinglish": 20}
    assert key["seed"] == json.loads((raw / "split.json").read_text())["seed"]
    story_of = {story.id: story for story in STORIES}
    for chat in chats:
        mine = key["chats"][chat["id"]]
        assert mine["story"] in {story.id for story in _own(raw, mine["model"])}
        said = [turn["text"] for turn in chat["turns"] if turn["speaker"] == "caller"]
        assert said == story_of[mine["story"]].lines[: len(said)]
    # what is public must not say which bot made a chat
    public = (chats_file + meta_file).decode()
    for secret in (key["seed"], "qwen", "gemini", "google", "story", "s01", "stop_reason", "latency", "2026-12-28"):
        assert secret not in public.lower()

    with pytest.raises(SystemExit) as e:
        label.main(write)
    assert e.value.code == 2 and [(out / name).read_bytes() for name in names] == [chats_file, key_file, meta_file]
    again = tmp_path / "again"
    assert label.main([*write[:-1], str(again)]) == 0
    assert (again / "chats-v1.jsonl").read_bytes() == chats_file


def test_why_a_try_was_not_kept_is_never_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    raw, out = tmp_path / "raw", tmp_path / "out"
    monkeypatch.setitem(ANSWERS, "long", (503, json.dumps({"error": "model_quota", "message": "é" * 5000}).encode()))
    monkeypatch.setitem(ANSWERS, "odd_code", (502, b'{"error": "Bad code\\nqwen3:1.7b", "message": 7}'))
    for n, fault in enumerate(("quota", "gone", "long", "odd_code")):
        assert _command(Bot(label.LOCAL, [Try(["Hi."] * (n % 2), fault)]), raw) == 1
    text = capsys.readouterr().out
    assert "Tries not kept, all starts so far: 1 (model_quota 1)" in text
    assert "Tries not kept, all starts so far: 4 (http_502 1, model_quota 2, no_connection 1)" in text
    assert _command(Bot(label.LOCAL, down=True), raw) == 1  # no call was tried
    local = _own(raw, label.LOCAL)
    bot = Bot(label.LOCAL, [Try(["Hi.", "a"], "not_json"), *[Try(["x"] * 5)] * 30])
    assert _command(bot, raw) == 0
    # the answer to a try that came too late, not the answer to the "stop" after it
    late = Bot(label.GOOGLE, [Try(["Hi."], "timeout"), *_friendly(_own(raw, label.GOOGLE))])
    assert _command(late, raw, model=label.GOOGLE) == 0
    notes = [json.loads(line) for line in (raw / "remade.jsonl").read_text().splitlines()]
    # nothing was said in the first try, so the second start begins with the same story
    assert [(n["story"], n["model"], n["turn"], n["status"], n["error"]) for n in notes[:4]] == [
        (local[0].id, label.LOCAL, 1, 503, "model_quota"),
        (local[0].id, label.LOCAL, 2, None, "no_connection"),
        (local[1].id, label.LOCAL, 1, 503, "model_quota"),
        (local[2].id, label.LOCAL, 2, 502, "http_502"),
    ]
    assert notes[0]["message"] == "x" and notes[2]["message"] == "é" * 300
    assert (notes[4]["turn"], notes[4]["status"], notes[4]["error"]) == (3, 200, "unusable_answer")
    assert (notes[5]["turn"], notes[5]["error"], notes[5]["model"]) == (2, "timeout", label.GOOGLE) and len(notes) == 6
    capsys.readouterr()
    assert label.main(["--write", "--raw", str(raw), "--out", str(out)]) == 0
    assert json.loads((out / "key-v1.json").read_text())["tries_not_kept"] == notes
    meta = (out / "chats-v1.meta.json").read_text()
    counts = {"http_502": 1, "model_quota": 2, "no_connection": 1, "timeout": 1, "unusable_answer": 1}
    assert json.loads(meta)["tries_not_kept"] == counts
    assert not any(secret in meta for secret in ("qwen", "gemini", *(f'"{story.id}"' for story in STORIES)))


def test_a_bot_that_goes_away_before_it_speaks_is_noted(tmp_path: Path):
    class NoReset(Bot):
        def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
            if url.endswith("/reset"):
                raise TransportError(FailureKind.NO_CONNECTION, connected=False)
            return super().send(method, url, body, timeout)

    assert _command(NoReset(label.LOCAL), tmp_path) == 1
    note = json.loads((tmp_path / "remade.jsonl").read_text())
    assert (note["turn"], note["status"], note["error"]) == (0, None, "no_connection")


def test_a_broken_list_of_tries_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert _command(Bot(label.LOCAL, [Try([], "quota")]), tmp_path) == 1
    for text in ("{", "[]\n", '{"error": 1}\n', '{"error": "Bad code"}\n'):
        (tmp_path / "remade.jsonl").write_text(text)
        bot = Bot(label.LOCAL)
        with pytest.raises(SystemExit) as e:
            _command(bot, tmp_path)
        assert e.value.code == 2 and "remade.jsonl there is broken" in capsys.readouterr().err and not bot.health
        assert (tmp_path / "remade.jsonl").read_text() == text


# ---------- two starts at once ----------


def test_a_second_start_is_refused_while_the_first_runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    second = Bot(label.GOOGLE)
    codes: list[Any] = []

    class First(Bot):
        def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
            if not codes:
                with pytest.raises(SystemExit) as e:
                    _command(second, tmp_path, model=label.GOOGLE)
                codes.append(e.value.code)
            return super().send(method, url, body, timeout)

    assert _command(First(label.LOCAL, [Try(["x"] * 5)]), tmp_path, "--max-calls", "1") == 1
    assert codes == [2] and not second.health and not (tmp_path / "google").exists()
    assert "already making calls" in capsys.readouterr().err
    assert _command(Bot(label.LOCAL, [Try(["x"] * 5)]), tmp_path, "--max-calls", "1") == 1


def test_a_killed_start_does_not_block_the_next(tmp_path: Path):
    code = (
        "import importlib.util, sys, time; from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location('make_label_chats', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec); sys.modules[spec.name] = module\n"
        "spec.loader.exec_module(module)\n"
        "with module.only_one(Path(sys.argv[2])):\n    print('locked', flush=True); time.sleep(60)\n"
    )
    script = str(ROOT / "scripts" / "make_label_chats.py")
    with subprocess.Popen([sys.executable, "-c", code, script, str(tmp_path)], stdout=subprocess.PIPE) as other:
        try:
            assert other.stdout is not None and other.stdout.readline().strip() == b"locked"
            with pytest.raises(SystemExit):
                _command(Bot(label.LOCAL), tmp_path)
        finally:
            other.kill()
    assert (tmp_path / "lock").exists()
    # On Windows the killed process is a launcher; the real one ends, and lets go, a moment later (0.03 s measured).
    give_up = time.monotonic() + 5
    while True:
        try:
            with label.only_one(tmp_path):
                break
        except label.FolderError:
            assert time.monotonic() < give_up, "the lock of a killed process stays"
            time.sleep(0.02)
    assert _command(Bot(label.LOCAL, [Try(["x"] * 5)]), tmp_path, "--max-calls", "1") == 1


def test_another_address_or_timeout_is_explained(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert _command(Bot(label.LOCAL, [Try(["x"] * 5)]), tmp_path, "--max-calls", "1") == 1
    for argv in (["http://bot.example:81"], ["http://bot.example", "--timeout", "5"]):
        with pytest.raises(SystemExit):
            label.main([*argv, "--model", label.LOCAL, "--raw", str(tmp_path)], Bot(label.LOCAL))
        said = " ".join(capsys.readouterr().err.split())
        assert 0 < said.index("Use the same address and --timeout as before") < said.index("move it away")


def test_public_files_are_the_same_whoever_made_the_chats():
    """50 synthetic sets with odd texts: swapping the bots changes nothing but the key and its checksum."""
    rng = random.Random(52)
    for number in range(50):
        seed = f"seed-{number}"
        calls = {s.id: (rng.choice(MODELS), _saved(f"{rng.choice(ODD)}{rng.randrange(10**6)}", s)) for s in STORIES}
        files = label.outputs(STORIES, seed, calls)
        swapped = {key: (MODELS[model == MODELS[0]], call) for key, (model, call) in calls.items()}
        other = label.outputs(STORIES, seed, swapped)
        assert files["chats-v1.jsonl"] == other["chats-v1.jsonl"] and files["key-v1.json"] != other["key-v1.json"]
        metas = [json.loads(one["chats-v1.meta.json"]) for one in (files, other)]
        assert metas[0].pop("key_sha256") != metas[1].pop("key_sha256") and metas[0] == metas[1]
        key = json.loads(files["key-v1.json"])["chats"]
        for chat in map(json.loads, files["chats-v1.jsonl"].splitlines()):
            assert set(chat) == {"id", "turns"}
            turns = calls[key[chat["id"]]["story"]][1].turns
            assert chat["turns"] == [{"speaker": turn.speaker, "text": turn.text} for turn in turns]


@pytest.mark.parametrize(
    ("fault", "says"),
    [
        ("quota", "free limit"),
        ("key", "refused the key"),
        ("away", "not running"),
        ("bad_answer", "no usable reply"),
        ("model_late", "did not reply in time"),
        ("gone", "could not reach the bot"),
    ],
)
def test_the_run_stops_and_says_how_to_go_on(tmp_path: Path, capsys: pytest.CaptureFixture[str], fault: str, says: str):
    bot = Bot(label.LOCAL, [Try(["x"] * 4), Try(["Hi."], fault)])
    assert _command(bot, tmp_path) == 1
    text = capsys.readouterr().out
    assert len(bot.calls) == 2 and says in text and "run the same command again" in text and "1 of 30" in text
    assert not any(story.id in text for story in STORIES)
    down = Bot(label.LOCAL, down=True)
    assert _command(down, tmp_path) == 1 and "could not reach the bot" in capsys.readouterr().out


def test_a_call_that_breaks_3_times_is_reported_and_goes_last(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    bot = Bot(label.LOCAL, [*[Try(["Hi."], "status_500")] * 3, *[Try(["x"] * 4)] * 29])
    assert _command(bot, tmp_path) == 1
    assert "Call 1 broke 3 times" in capsys.readouterr().out and len(bot.calls) == 32
    # a story that always gets an outage answer does not keep the others waiting either
    own, raw = _own(tmp_path, label.LOCAL), tmp_path / "second"
    raw.mkdir()
    (raw / "split.json").write_bytes((tmp_path / "split.json").read_bytes())
    assert _command(Bot(label.LOCAL, [Try(["Hi."], "bad_answer")]), raw) == 1
    bot = Bot(label.LOCAL, _friendly(own))
    assert _command(bot, raw, "--max-calls", "1") == 1
    assert bot.calls[0][1]["user_utterance"] == own[1].lines[0]


def test_max_calls_counts_every_try(tmp_path: Path):
    bot = Bot(label.LOCAL, [Try(["Hi."], "status_500")] * 3)
    assert _command(bot, tmp_path, "--max-calls", "2") == 1
    assert len(bot.calls) == 2


def test_another_model_is_refused_also_in_the_middle(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    for model in ("qwen3:4b", None, label.GOOGLE):
        with pytest.raises(SystemExit) as e:
            _command(Bot(model), tmp_path)
        assert e.value.code == 2 and f"it says: {model or 'no model'}" in capsys.readouterr().err

    class Changing(Bot):
        def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
            self.model = "qwen3:4b" if len(self.calls) == 1 else label.LOCAL
            return super().send(method, url, body, timeout)

    bot = Changing(label.LOCAL, [Try(["x"] * 4)] * 2)
    with pytest.raises(SystemExit):
        _command(bot, tmp_path)
    assert len(bot.calls) == 1


def test_stopping_in_a_call_keeps_what_was_said(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    class Stopped(Bot):
        def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
            if self.calls and len(self.calls[-1]) == 2:
                raise KeyboardInterrupt
            return super().send(method, url, body, timeout)

    assert _command(Stopped(label.LOCAL, [Try(["Hi.", "a", "b", "c"])]), tmp_path) == 1
    assert "Run the same command again" in capsys.readouterr().out
    own = _own(tmp_path, label.LOCAL)
    call = json.loads((tmp_path / "local" / "calls" / f"{own[0].id}.json").read_text())
    assert call["state"] == "not_run" and [turn["text"] for turn in call["turns"]] == [
        "Hi.",
        own[0].lines[0],
        "a",
        own[0].lines[1],
    ]


def test_a_lost_or_foreign_split_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert _command(Bot(label.LOCAL, [Try(["x"] * 4)]), tmp_path, "--max-calls", "1") == 1
    split = tmp_path / "split.json"
    good = split.read_text()
    for text in ("{", "[]", '{"seed": 1, "stories": "x"}', good.replace('"stories": "', '"stories": "0'), None):
        split.unlink() if text is None else split.write_text(text)
        for argv in (["http://bot.example", "--model", label.GOOGLE], ["--write", "--out", str(tmp_path / "o")]):
            with pytest.raises(SystemExit) as e:
                label.main([*argv, "--raw", str(tmp_path)], Bot(label.GOOGLE))
            assert e.value.code == 2
    assert not (tmp_path / "google").exists() and not (tmp_path / "o").exists()


def test_write_refuses_calls_made_with_other_lines(tmp_path: Path):
    own = list(STORIES[:2])
    _phone(Bot(label.LOCAL, _friendly(own)), own, tmp_path, label.LOCAL)
    scenarios = [story.scenario() for story in own]
    assert saved_run(tmp_path, scenarios, story_play(own, label.LOCAL)) is not None
    changed = [own[0].model_copy(update={"lines": ["a", "b", "c"]}), own[1]]
    for play in (story_play(changed, label.LOCAL), story_play(own, label.GOOGLE)):
        with pytest.raises(SettingsChangedError):
            saved_run(tmp_path, scenarios, play)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["http://x"],
        ["--model", label.LOCAL],
        ["http://x", "--write"],
        ["ftp://x", "--model", label.LOCAL],
        ["http://x", "--model", "qwen3:4b"],
        ["http://x", "--model", label.LOCAL, "--max-calls", "0"],
        ["http://x", "--model", label.LOCAL, "--timeout", "0"],
    ],
)
def test_wrong_use(tmp_path: Path, argv: list[str]):
    with pytest.raises(SystemExit) as e:
        label.main([*argv, "--raw", str(tmp_path / "raw")], Bot(None))
    assert e.value.code == 2 and not (tmp_path / "raw").exists()


def test_git_keeps_the_key_out_and_the_checksums_right():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"reports/label-chats-raw/", "evals/judges/key-*"} <= set(ignored)
    kept = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert {"evals/judges/*.jsonl text eol=lf", "evals/judges/*.json text eol=lf"} <= set(kept)
