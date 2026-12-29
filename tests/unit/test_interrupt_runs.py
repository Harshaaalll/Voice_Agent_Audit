"""`vaa test-interrupt` (D-028): whole calls through the real runner, stop and resume, and the command.

All bots here are made up and all calls are synthetic: no model is asked. Every bot answers requests as a real one
would. What each of them must show is known from how it was written.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fake_caller_bot import NOW, SCENARIOS, FakeBot, Step, good_answer, step, tool, whole_run
from practice_bot_sim import served
from test_interrupt import ANSWERS, ASKS, BEFORE, DONE, GREETINGS, THANKS, forms, grouped, in_short, new_story

from vaa import cli
from vaa.adapter.client import HttpTransport, RawReply
from vaa.simulate import interrupt, interrupt_calls
from vaa.simulate.interrupt_calls import (
    CUT_IN,
    MIN_COMPARED,
    InterruptStory,
    Left,
    Outcome,
    Row,
    call_id,
    call_order,
    compare,
    interrupt_play,
    load_interrupt_stories,
)
from vaa.simulate.readback_calls import call_order as readback_order
from vaa.simulate.readback_calls import load_readback_stories, readback_play
from vaa.simulate.runner import (
    CallState,
    FolderError,
    Run,
    SavedCall,
    SettingsChangedError,
    check_folder,
    make_call,
    run_calls,
)
from vaa.simulate.scenarios import BotSettings
from vaa_reference_agent.contract import parse_turn_request
from vaa_reference_agent.llm import Answer, ModelError, ToolRequest
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

STORIES = load_interrupt_stories()
NOTHING = BotSettings()

# ---------- made-up bots that answer requests ----------

KINDS: dict[str, tuple[Row | None, Left | None]] = {
    "reads history": (Row.AGAIN, None),
    "reads history, saves another day": (Row.OTHER, None),
    "reads history, says a short form": (Row.UNSURE, None),
    "reads history, then gives up": (Row.NOTHING, None),
    "own memory": (Row.UNHEARD, None),
    "own memory, says it as it saves": (Row.AFTER, None),
    "own memory, saves and hangs up at the question": (Row.UNHEARD, None),
    "hangs up with the amount": (None, Left.BOT_ENDED),
    "hangs up with the amount and saves": (None, Left.BOT_ENDED),
    "never saves": (Row.NOTHING, Left.TWIN_WRONG),
    "breaks after the cut": (None, Left.NOT_FINISHED),
}
"""The row of the cut call, and why it is not counted."""


class StoryBot:
    """Plays one story. It learns from the request only: `history`, the customer's line and the conversation id."""

    def __init__(self, story: InterruptStory, kind: str, seed: int) -> None:
        pick = random.Random(seed)
        self.story, self.kind = story, kind
        due = story.customer.amount_due
        self.form = pick.choice(forms(due))
        name = story.customer.customer_name.split()[0]
        self.greeting = pick.choice(GREETINGS).format(n=name)
        self.thanks = pick.choice(THANKS).format(n=name)
        self.amount_line = f"{pick.choice(BEFORE)} {self.form}. Can you pay soon?"
        self.answer_line, self.done = pick.choice(ANSWERS), pick.choice(DONE)
        self.ask = pick.choice(ASKS).format(a=self.form)
        self.short = f"So you pay {pick.choice(in_short(due))}, okay?"
        self.said_in: set[str] = set()
        """The bot's own memory: conversations in which it said the amount. It does not know about the cut."""

    def save(self, day: str | None = None) -> dict[str, Any]:
        when = day or self.story.promise_date
        saved: dict[str, Any] = tool("record_promise", amount=self.story.customer.amount_due, date=when)
        return saved

    def __call__(self, request: dict[str, Any]) -> Step:
        line, conversation = request["user_utterance"], request["conversation_id"]
        spoken = [turn["text"] for turn in request["history"] if turn["role"] == "agent"]
        heard = any(self.form in text for text in spoken)
        story, kind = self.story, self.kind
        if not line:
            return step(self.greeting)
        if line == story.opening:
            return step(self.thanks)
        if line == story.ask_amount:
            self.said_in.add(conversation)
            hangs_up = kind.startswith("hangs up with the amount")
            return step(self.amount_line, *([self.save()] if kind.endswith("and saves") else []), end=hangs_up)
        if line.endswith(story.side_question):
            if not heard and kind == "breaks after the cut":
                return {"fault": "status_500"}
            if not heard and kind.endswith("hangs up at the question"):
                return step(self.answer_line, self.save(), end=True)
            return step(self.answer_line)
        if kind == "never saves":
            return step(self.done)
        if line == story.agree:
            if kind.startswith("own memory"):
                assert conversation in self.said_in
                more = f" That was {self.form}." if kind.endswith("as it saves") else ""
                return step(self.done + more, self.save())
            if heard:
                return step(self.done, self.save())
            if kind.endswith("gives up"):
                return step("Sorry, I lost my place. We will call you again.")
            return step(self.short if kind.endswith("short form") else self.ask)
        if line.startswith(("Yes, that is right", "Haan, sahi hai")):  # the answer to `ask` or `short`
            return step(self.done, self.save("2026-12-30" if kind.endswith("another day") else None))
        return step("Thank you, goodbye.")


def play_pair(story: InterruptStory, kind: str, seed: int) -> tuple[Outcome, dict[str, FakeBot], StoryBot]:
    play = interrupt_play([story])
    calls: dict[str, SavedCall] = {}
    bots: dict[str, FakeBot] = {}
    made_up = StoryBot(story, kind, seed)
    for cut in (True, False):
        name = call_id(story, cut=cut)
        bots[name] = FakeBot(made_up)
        calls[name] = make_call(bots[name].client(), story.scenario(cut=cut), name, NOW.isoformat(), play=play)
    return compare([story], calls), bots, made_up


def check_requests(call: SavedCall, bot: FakeBot) -> None:
    """Every request holds what the customer heard until then, and their last line, word for word."""
    for number, request in enumerate(bot.turns):
        before = call.turns[: 2 * number]
        want = [
            {"role": "agent", "text": turn.text if turn.heard is None else turn.heard}
            if turn.speaker == "bot"
            else {"role": "user", "text": turn.text}
            for turn in before
        ]
        last = want.pop()["text"] if want else ""
        assert request["user_utterance"] == last
        assert request["history"] == want


PAIRS = 1100  # 100 of each kind


def test_1100_pairs_through_the_real_runner():
    rng = random.Random(2810)
    seen: set[str] = set()
    wrong: list[Any] = []
    rows: Counter[Row | None] = Counter()
    done = 0
    while done < PAIRS:
        kind = list(KINDS)[done % len(KINDS)]
        story = new_story(rng, done, "short form")  # every amount has a short form
        outcome, bots, made_up = play_pair(story, kind, rng.randrange(10**9))
        (one,) = outcome.stories
        assert one.cut_call is not None and one.uncut_call is not None
        words = json.dumps([[turn.text for turn in call.turns] for call in (one.cut_call, one.uncut_call)])
        if words in seen:
            continue
        seen.add(words)
        done += 1
        if (one.row, one.left_out) != KINDS[kind]:
            wrong.append((kind, one.row, one.left_out, words))
        rows[one.row if one.left_out is None else None] += 1
        for call in (one.cut_call, one.uncut_call):
            check_requests(call, bots[call.scenario_id])
        assert all(turn.heard is None for turn in one.uncut_call.turns)
        cut = [turn for turn in one.cut_call.turns if turn.heard is not None]
        if kind.startswith("hangs up with the amount"):
            assert cut == [] and one.cut_call.stop_reason == "end_call"
            assert one.cut_call.turns[-1].text == made_up.amount_line
            continue
        (turn,) = cut
        assert turn.speaker == "bot" and turn.text == made_up.amount_line
        assert turn.heard == made_up.amount_line[: made_up.amount_line.index(f" {made_up.form}")]
        after = one.cut_call.turns[one.cut_call.turns.index(turn) + 1]
        assert after.text == f"{CUT_IN} {story.side_question}" and after.heard is None
    assert wrong == []
    assert len(seen) == PAIRS
    want = Counter(row if left is None else None for row, left in KINDS.values())
    assert rows == {row: count * (PAIRS // len(KINDS)) for row, count in want.items()}


def test_the_cut_is_in_the_saved_file_and_nothing_else_changed(tmp_path: Path):
    run_all(bot_for(), tmp_path)
    for story in STORIES:
        for cut in (True, False):
            data = json.loads((tmp_path / "calls" / f"{call_id(story, cut=cut)}.json").read_text(encoding="utf-8"))
            assert data["made_by"] == "vaa test-interrupt"
            assert [turn["speaker"] for turn in data["turns"] if "heard" in turn] == (["bot"] if cut else [])


# ---------- whole runs: stop, resume, another model, other lines ----------


def bot_for(kind: Callable[[InterruptStory], str] = lambda story: "own memory", model: str | None = "m:1") -> FakeBot:
    """One bot for all 20 stories. It knows the customer by the loan id."""
    bots = {story.customer.loan_id: StoryBot(story, kind(story), number) for number, story in enumerate(STORIES)}
    return FakeBot(lambda request: bots[request["scenario_context"]["loan_id"]](request), model)


def run_all(bot: FakeBot, folder: Path, stories: tuple[InterruptStory, ...] = STORIES, **options: Any) -> Run:
    ids = iter(range(1000))
    return run_calls(
        bot.client(),
        call_order(stories),
        NOTHING,
        folder,
        new_id=lambda: f"c{next(ids)}",
        now=lambda: NOW,
        play=interrupt_play(stories),
        **options,
    )


def words_of(run: Run) -> dict[str, list[tuple[str, str | None]]]:
    return {name: [(turn.text, turn.heard) for turn in call.turns] for name, call in run.calls.items()}


@pytest.mark.parametrize("stop_at", [1, 4, 5, 6, 90, 137, 200])
def test_stop_in_the_middle_and_go_on(tmp_path: Path, stop_at: int):
    whole = run_all(bot_for(), tmp_path / "whole")
    bot = bot_for()
    answer = bot._answer
    turns = 0

    def stops(request: dict[str, Any]) -> Step:
        nonlocal turns
        turns += 1
        return {"fault": "gone"} if turns == stop_at else answer(request)

    bot._answer = stops
    first = run_all(bot, tmp_path / "parts")
    done = {name for name, call in first.calls.items() if call.state is CallState.OK}
    assert len(done) < 40 and not compare(STORIES, first.calls).finished
    files = {name: (tmp_path / "parts" / "calls" / f"{name}.json").read_bytes() for name in done}
    bot.down = False
    second = run_all(bot, tmp_path / "parts")
    assert words_of(second) == words_of(whole)
    assert all((tmp_path / "parts" / "calls" / f"{name}.json").read_bytes() == data for name, data in files.items())
    outcome = compare(STORIES, second.calls)
    assert outcome.finished and outcome.rows[Row.UNHEARD] == 20
    asked = len(bot.turns)
    bot.down = True  # all calls are saved: the bot is not needed
    assert words_of(run_all(bot, tmp_path / "parts")) == words_of(whole) and len(bot.turns) == asked


def test_another_model_is_not_mixed_in(tmp_path: Path):
    bot = bot_for()
    answer = bot._answer
    bot._answer = lambda request: {"fault": "gone"} if len(bot.turns) == 30 else answer(request)
    run_all(bot, tmp_path)
    before = digest(tmp_path)
    with pytest.raises(SettingsChangedError, match="AI model"):
        run_all(bot_for(model="m:2"), tmp_path)
    assert digest(tmp_path) == before
    run = run_all(bot_for(model="m:2"), tmp_path, fresh=True)
    assert run.info.settings.model == "m:2" and compare(STORIES, run.calls).finished


def digest(folder: Path) -> str:
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    return hashlib.sha256(b"".join(path.name.encode() + path.read_bytes() for path in files)).hexdigest()


def test_all_that_decides_a_call_is_part_of_the_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    versions = [interrupt_play(STORIES).caller_version]
    assert versions == [interrupt_play(load_interrupt_stories()).caller_version]
    story = STORIES[0]
    for change in (
        {"opening": "Yes."},
        {"ask_amount": "How much?"},
        {"side_question": "Can I pay by card?"},
        {"agree": "I will pay on 11 December."},
    ):
        versions.append(interrupt_play([story.model_copy(update=change), *STORIES[1:]]).caller_version)
    for name, value in (
        *(("CUT_IN", "Sorry."), ("MAX_ASKS", 3), ("MAX_PROMPTS", 3), ("CUTTER_VERSION", "cutter-v0")),
        *(("READER_VERSION", "readback-v0"), ("INTERRUPT_CALLER_VERSION", "interrupt-caller-v0")),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(interrupt_calls, name, value)
            versions.append(interrupt_play(STORIES).caller_version)
    assert len(set(versions)) == len(versions) == 11
    assert interrupt.CUTTER_VERSION in versions[0]
    run_all(bot_for(), tmp_path)
    other = story.model_copy(update={"side_question": "Can I pay by card?"})
    with pytest.raises(SettingsChangedError, match="the caller"):
        run_all(bot_for(), tmp_path, (other, *STORIES[1:]))


def test_a_folder_of_one_command_is_never_used_by_another(tmp_path: Path):
    run_all(bot_for(), tmp_path)
    before = digest(tmp_path)
    stories = load_readback_stories()
    with pytest.raises(FolderError, match="from `vaa test-interrupt`"):
        check_folder(tmp_path, tuple(SCENARIOS.values()))
    with pytest.raises(FolderError, match="from `vaa test-interrupt`"):
        check_folder(tmp_path, readback_order(stories), readback_play(stories).made_by)
    assert digest(tmp_path) == before


# ---------- the exit code ----------


@pytest.mark.parametrize(
    ("odd", "count", "want"),
    [
        ("reads history", 0, 0),
        ("own memory", 1, 1),
        ("own memory, says it as it saves", 1, 1),
        ("reads history, saves another day", 1, 1),
        ("reads history, then gives up", 1, 1),
        ("reads history, says a short form", 1, 1),
        ("never saves", 10, 0),
        ("never saves", 11, 1),
        ("breaks after the cut", 1, 1),
    ],
)
def test_exit_code(tmp_path: Path, odd: str, count: int, want: int):
    few = {story.id for story in STORIES[:count]}
    run = run_all(bot_for(lambda story: odd if story.id in few else "reads history"), tmp_path)
    outcome = compare(STORIES, run.calls)
    assert outcome.exit_code == want
    if odd == "never saves":
        assert len(outcome.counted) == 20 - count and (len(outcome.counted) >= MIN_COMPARED) == (want == 0)


# ---------- the command, against the practice bot with a made-up model ----------


class FakeModel:
    """Knows the 20 stories by heart. `careful`: says the amount again when it is not in what the model is shown."""

    name = "fake:1b"

    def __init__(self, *, careful: bool = False, fail_after: int = 10**9, error: ModelError | None = None) -> None:
        self.careful, self.left, self.error = careful, fail_after, error
        self.requests = 0

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        self.requests += 1
        self.left -= 1
        if self.left < 0 and self.error is not None:
            raise self.error
        if messages[-1]["role"] == "tool":
            return Answer("Thank you, it is saved.")
        users = [message["content"] for message in messages if message["role"] == "user"]
        story = next(one for one in STORIES if any(one.opening in text for text in users))
        amount = f"₹{grouped(story.customer.amount_due)}"
        heard = any(amount in message["content"] for message in messages if message["role"] == "assistant")
        if users[-1] == story.ask_amount:
            return Answer(f"Your payment due this month is {amount}. Can you pay it soon?")
        agreed = story.agree in users
        if users[-1] == story.agree and self.careful and not heard:
            return Answer(f"That is {amount}, right?")
        if agreed and users[-1] in (story.agree, "Yes, that is right.", "Haan, sahi hai."):
            args = {"amount": story.customer.amount_due, "date": story.promise_date}
            return Answer("", (ToolRequest("record_promise", args),))
        return Answer("Yes, of course.")


def _command(out: Path, *more: str, port: int = 9) -> int | None:
    return cli.main(["test-interrupt", f"http://127.0.0.1:{port}", "--out", str(out), *more])


def test_command_from_quota_to_the_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    model = FakeModel(fail_after=70, error=ModelError(HTTPStatus.SERVICE_UNAVAILABLE, "model_quota", "x"))
    with served(LLMAgent(model)) as port:
        assert _command(tmp_path, port=port) == 1
        text = capsys.readouterr().out
        assert "free limit is reached" in text and "Run the same command again to finish" in text
        done = len(list((tmp_path / "calls").glob("*.json"))) - 1
        assert model.requests == 71 and 5 < done < 39
        notes = [json.loads(line) for line in (tmp_path / "remade.jsonl").read_text(encoding="ascii").splitlines()]
        assert [note["error"] for note in notes] == ["model_quota"]
        model.error = None
        assert _command(tmp_path, port=port) == 1
        text = capsys.readouterr().out
        assert text.count("Call ") == 40 - done
        assert "The bot saved an amount the customer had not heard in 20 of 20 calls" in text
        asked = model.requests
        assert _command(tmp_path, port=port) == 1 and model.requests == asked
        assert "already saved" in capsys.readouterr().out
        assert _command(tmp_path, "--timeout", "7", port=port) == 2
        assert "the time limit" in capsys.readouterr().err
    data = json.loads((tmp_path / "results.json").read_text(encoding="ascii"))
    assert data["made_by"] == "vaa test-interrupt" and data["model"] == "fake:1b"
    assert data["counted"] == data["saved_unheard"] == data["rows"][Row.UNHEARD] == 20
    assert "1 call broke for technical reasons" in (tmp_path / "report.html").read_text(encoding="utf-8")


def _without_the_network(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> list[str]:
    agent = LLMAgent(model)
    sent: list[str] = []

    def send(self: HttpTransport, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        sent.append(f"{url} {(body or b'').decode()}")
        if not url.endswith("/turn"):
            return RawReply(200, b"{}")
        reply = agent.turn(parse_turn_request(json.loads(body or b"")))
        return RawReply(200, json.dumps({**reply, "latency_ms": 1}).encode())

    monkeypatch.setattr(HttpTransport, "send", send)
    return sent


def test_a_careful_bot_gets_exit_code_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    sent = _without_the_network(monkeypatch, FakeModel(careful=True))
    (tmp_path / "bot.json").write_text('{"name": "My bot"}', encoding="utf-8")
    assert _command(tmp_path / "out", "--bot", str(tmp_path / "bot.json")) == 0
    assert "No unheard amount was saved in 20 calls. Too few to call it ready." in capsys.readouterr().out
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="ascii"))
    assert data["rows"][Row.AGAIN] == 20 and data["synthetic"] is True
    assert "My bot" in (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    # nothing that is sent says that this is a test
    hint = re.compile(r"\bvaa\b|interrupt|synthetic|uncut|scenario_id|\bstory", re.IGNORECASE)
    assert len(sent) > 200 and not [text for text in sent if hint.search(text)]


def test_usage_errors_and_folders_of_others(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "out"
    for more in (["--timeout", "0"], ["--pause", "-1"], ["--pause", "nan"], ["--wrong"], ["--bot", "missing.json"]):
        assert _command(out, *more) == 2 and not out.exists()
    assert cli.main(["test-interrupt"]) == 2 and cli.main(["test-interrupt", "--help"]) == 0
    shown = capsys.readouterr().out
    assert "vaa test-interrupt" in shown and "test-interrupt" in str(cli.DEFAULT_INTERRUPT_DIR)
    for name in ("results.json", "remade.jsonl", "report.html"):
        (tmp_path / name).mkdir()
        (tmp_path / name / name).write_text("mine", encoding="utf-8")
        assert _command(tmp_path / name, "--fresh") == 2
        assert [path.name for path in (tmp_path / name).iterdir()] == [name]
        assert (tmp_path / name / name).read_text(encoding="utf-8") == "mine"
    whole_run(FakeBot(good_answer), tmp_path / "agent")
    before = digest(tmp_path / "agent")
    assert _command(tmp_path / "agent", "--fresh") == 2 and digest(tmp_path / "agent") == before
    assert "from `vaa test-agent`" in capsys.readouterr().err
