"""Phones the bot, one call after another, and saves each call as soon as it ends.

Every call ends in one of four states, decided before any rule looks at it:
- ok: the call came to its end;
- agent_error: the bot gave no usable answer 3 times in a row, or one came too late. Its fault, so the call counts;
- caller_failed: our own caller could not play its part. Our fault, so the call does not count;
- not_run: we could not reach the bot, or were stopped. The same command tries again later. What was said until then
  stays saved, because private details that came out stay out.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
)

from vaa.adapter.client import AgentClient, BadBodyError, Exchange, FailureKind, decode_body
from vaa.adapter.conformance import read_turn, why_no_reply
from vaa.adapter.schema import HistoryTurn, ToolCall, TurnRequest, TurnResponse
from vaa.simulate.caller import CALLER_VERSION, Caller, CallerError
from vaa.simulate.scenarios import BotSettings, CallScenario, fingerprint

MAX_ERRORS = 3
"""Turns in a row without a usable answer, after which we give up on a call."""
MAX_BOT_TURNS = 16
MAX_TRIES = 3
"""With `whole_only`: how often one start makes a call that breaks for its own reason, before it goes on."""
RUN_FILE = "run.json"
CALLS_DIR = "calls"
REPORT_FILES = ("report.html", "report.md")


class CallState(StrEnum):
    OK = "ok"
    AGENT_ERROR = "agent_error"
    CALLER_FAILED = "caller_failed"
    NOT_RUN = "not_run"


FINISHED = frozenset({CallState.OK, CallState.AGENT_ERROR})
"""These count, and are not made again."""

MadeBy = Literal["vaa test-agent", "vaa test-readback", "vaa test-interrupt"]
StopReason = Literal["end_call", "hangup", "turn_limit", "agent_errors", "caller_failed", "no_connection", "stopped"]


# ---------- what is saved ----------


class _Saved(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", allow_inf_nan=False)


class SavedTurn(_Saved):
    speaker: Literal["bot", "caller"]
    text: str = ""
    """What was said. In a turn of the bot with a problem: what could still be read of it."""
    latency_ms: float = 0
    """Measured by us, from sending the message to the last byte of the answer."""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    """Exactly as the bot reported them."""
    problem: str | None = None
    """Why this turn of the bot had no usable answer. Our words, never the bot's."""
    heard: str | None = None
    """What reached the other side, when that is not `text`: words of the caller that we changed on the way, or the part
    of the bot's reply before the caller cut in. Not in the file when it is the same."""

    @model_serializer(mode="wrap")
    def _only_when_changed(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.heard is None:
            data.pop("heard", None)
        return data


class SavedCall(_Saved):
    made_by: MadeBy = "vaa test-agent"
    synthetic: Literal[True] = True
    scenario_id: str
    scenario_version: int
    state: CallState
    stop_reason: StopReason
    started_at: str
    note: str = ""
    turns: list[SavedTurn] = Field(default_factory=list)


class RunSettings(_Saved):
    """What must stay the same for calls of two sittings to belong in one report."""

    address: str
    timeout: float
    model: str | None
    """The language model, as the bot names it in /healthz. None: it does not say."""
    bot_settings: str
    scenarios: str
    caller: str


_SETTING_NAMES = {
    "address": "the bot's address",
    "timeout": "the time limit",
    "model": "the bot's AI model",
    "bot_settings": "the --bot settings file",
    "scenarios": "the scenarios",
    "caller": "the caller",
}


class RunInfo(_Saved):
    made_by: MadeBy = "vaa test-agent"
    synthetic: Literal[True]
    started_at: str
    settings: RunSettings

    @field_validator("started_at")
    @classmethod
    def _is_a_date(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


@dataclass(frozen=True)
class Run:
    info: RunInfo
    calls: dict[str, SavedCall]
    """By scenario id. A scenario without an entry was never tried."""
    earlier: dict[str, tuple[SavedCall, ...]] = field(default_factory=dict)
    """By scenario id: tries that broke off after the bot had spoken, before the call was made again."""

    def finished(self, scenario: CallScenario) -> bool:
        call = self.calls.get(scenario.id)
        return call is not None and call.state in FINISHED


@dataclass(frozen=True, slots=True)
class Changed:
    """A line that reaches the bot with other words than the caller said."""

    said: str
    heard: str


@dataclass(frozen=True, slots=True)
class CutIn:
    """The caller cut the bot off. The history then holds `heard` instead of the bot's whole reply."""

    heard: str
    said: str
    """The caller's line."""


class Talker(Protocol):
    def answer(self, bot_text: str) -> str | Changed | CutIn | None:
        """The next line after what the bot just said, or None to hang up. Only `Changed.heard` reaches the bot."""
        ...


@runtime_checkable
class SeesSaves(Protocol):
    """A caller that must know what the bot's tools stored. Called before every `answer`. No other caller is told."""

    def sees(self, tool_calls: Sequence[ToolCall]) -> None: ...


@dataclass(frozen=True)
class Play:
    """How a run is played. Without any changes: as `vaa test-agent` does it."""

    new_caller: Callable[[CallScenario, str], Talker] = Caller
    caller_version: str = CALLER_VERSION
    """Must change with every line the callers say: calls with other lines are not mixed in."""
    model: str | None = None
    """The model the bot must name in /healthz, asked before every call."""
    whole_only: bool = False
    """Only whole calls count. A call ends at the first turn without a usable answer and is made again."""
    max_calls: int | None = None
    """Calls to make in this start, tries included."""
    made_by: MadeBy = "vaa test-agent"
    """The command. A folder of one command is never used by another one."""

    def finished(self, run: Run, scenario: CallScenario) -> bool:
        call = run.calls.get(scenario.id)
        return run.finished(scenario) if not self.whole_only else call is not None and is_whole(call)


def is_whole(call: SavedCall) -> bool:
    """The call came to its end and every turn has a usable answer. What the bot said does not matter."""
    return call.state is CallState.OK and all(turn.problem is None for turn in call.turns)


class WrongModelError(Exception):
    """The bot runs another model than the one expected. The message is the name it gives, or empty."""


class SettingsChangedError(Exception):
    """The folder holds calls made with other settings."""

    def __init__(self, changed: Sequence[str]) -> None:
        super().__init__(" and ".join(changed))


class FolderError(Exception):
    """The folder holds files that are not ours, or no longer ours to understand. The message names one of them."""


def _write(path: Path, data: _Saved) -> None:
    """Whole file or nothing, also when the computer stops halfway. ASCII, because a bot can send half an emoji."""
    text = json.dumps(data.model_dump(mode="python"), indent=1, allow_nan=False)
    part = path.with_name(path.name + ".part")
    part.write_text(text + "\n", encoding="ascii", newline="\n")
    os.replace(part, path)


def _parse_call(path: Path, scenario: CallScenario) -> SavedCall | None:
    """None when the file is not there, broken or not one of ours."""
    try:
        call = SavedCall.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return None
    return call if call.scenario_id == scenario.id else None


def _read_call(path: Path, scenario: CallScenario) -> SavedCall | None:
    """None means: that call is made again."""
    call = _parse_call(path, scenario)
    return call if call is not None and call.scenario_version == scenario.version else None


def _call_file(folder: Path, scenario: CallScenario) -> Path:
    return folder / CALLS_DIR / f"{scenario.id}.json"


def _earlier_files(folder: Path, scenario: CallScenario) -> dict[int, Path]:
    """`seed-01.try-1.json`, `seed-01.try-2.json`: tries that broke off, oldest first."""
    named = re.compile(rf"{re.escape(scenario.id)}\.try-([1-9][0-9]{{0,8}})\.json")
    found = ((named.fullmatch(path.name), path) for path in (folder / CALLS_DIR).glob(f"{scenario.id}.try-*.json"))
    return dict(sorted((int(match[1]), path) for match, path in found if match))


def _read_run(folder: Path, info: RunInfo, scenarios: Sequence[CallScenario]) -> Run:
    run = Run(info, {})
    for scenario in scenarios:
        call = _read_call(_call_file(folder, scenario), scenario)
        if call is not None:
            run.calls[scenario.id] = call
        tries = [_read_call(path, scenario) for path in _earlier_files(folder, scenario).values()]
        if any(tries):
            run.earlier[scenario.id] = tuple(one for one in tries if one is not None)
    return run


def _keep_last_try(folder: Path, scenario: CallScenario, run: Run) -> None:
    """The call is about to be made again: what was said in the last try stays, under another name."""
    path, last = _call_file(folder, scenario), run.calls.get(scenario.id)
    if last is None or not last.turns:
        return
    number = max(_earlier_files(folder, scenario), default=0) + 1
    os.replace(path, path.with_name(f"{scenario.id}.try-{number}.json"))
    run.earlier[scenario.id] = (*run.earlier.get(scenario.id, ()), last)


def _read_info(folder: Path) -> RunInfo | None:
    """None when there is no run.json, or it is not one of ours."""
    try:
        return RunInfo.model_validate(json.loads((folder / RUN_FILE).read_text(encoding="utf-8")))
    except (FileNotFoundError, NotADirectoryError, ValueError, RecursionError):
        return None


def check_folder(
    folder: Path,
    scenarios: Sequence[CallScenario],
    made_by: MadeBy = "vaa test-agent",
    reports: Sequence[str] = REPORT_FILES,
) -> RunInfo | None:
    """The saved run in the folder, or None when all our file names are free. Changes nothing.

    Only our own run.json makes the other files ours to write over. Raises FolderError when there is none but there are
    files with our names, and OSError when one of the names is a folder.
    """
    calls = [path for s in scenarios for path in (_call_file(folder, s), *_earlier_files(folder, s).values())]
    names = [folder / RUN_FILE, *(folder / name for name in reports), *calls]
    blocked = next((path for path in names if path.is_dir()), None)
    if blocked is not None:
        raise IsADirectoryError(blocked)
    info = _read_info(folder)
    if info is None:
        taken = next((path for path in names if path.exists()), None)
        if taken == folder / RUN_FILE:
            raise FolderError(f"{RUN_FILE} there is broken or not from this command")
        if taken is not None:
            raise FolderError(f"{taken.name} is there, but no {RUN_FILE} that says it is from this command")
    elif info.made_by != made_by:
        raise FolderError(f"the calls there are from `{info.made_by}`")
    return info


def refuse_other_calls(folder: Path, scenarios: Sequence[CallScenario], made_by: MadeBy) -> None:
    """Raises FolderError when the folder holds a call of this command that is not one of these. `run_calls` looks only
    at its own calls, so it would not see them."""
    own = {scenario.id for scenario in scenarios}
    for path in sorted((folder / CALLS_DIR).glob("*.json")):
        name = path.name.split(".")[0]
        if name in own:
            continue
        try:
            call = SavedCall.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, RecursionError):
            continue  # not one of ours
        if call.made_by == made_by and call.scenario_id == name:
            raise FolderError("it holds calls of another stories file")


# ---------- one call ----------


def _unreachable(exchange: Exchange) -> bool:
    return exchange.failure is not None and not exchange.connected


def _read_answer(exchange: Exchange) -> tuple[TurnResponse | None, str, str]:
    """The bot's answer, or None, what was wrong with it, and the words that could still be read."""
    if not exchange.is_2xx:
        return None, why_no_reply(exchange), ""
    body, problems = read_turn(exchange.body)
    if problems:
        said = body.get("agent_utterance") if isinstance(body, dict) else None
        # half an emoji cannot be saved as text
        words = said.encode("utf-16", "surrogatepass").decode("utf-16", "replace") if isinstance(said, str) else ""
        return None, " ".join(problem.what for problem in problems), words
    return TurnResponse.model_validate(body), "", ""


def make_call(
    client: AgentClient,
    scenario: CallScenario,
    conversation_id: str,
    started_at: str,
    other_customer: str = "",
    so_far: Callable[[SavedCall], None] = lambda call: None,
    play: Play = Play(),
) -> SavedCall:
    """One whole call. Never raises for anything the bot does. `so_far` gets the unfinished call after every answer."""
    history: list[HistoryTurn] = []
    turns: list[SavedTurn] = []

    def done(state: CallState, stop_reason: StopReason, note: str = "") -> SavedCall:
        return SavedCall(
            made_by=play.made_by,
            scenario_id=scenario.id,
            scenario_version=scenario.version,
            state=state,
            stop_reason=stop_reason,
            started_at=started_at,
            note=note,
            turns=list(turns),
        )

    try:
        caller = play.new_caller(scenario, other_customer)
    except CallerError as e:
        return done(CallState.CALLER_FAILED, "caller_failed", str(e))
    if _unreachable(client.call("POST", "/reset", {"conversation_id": conversation_id})):
        return done(CallState.NOT_RUN, "no_connection")
    line = ""  # the bot speaks first, as on a real outbound call
    errors = 0
    for _ in range(MAX_BOT_TURNS):
        if turns:  # we may be stopped while we wait for the next answer
            so_far(done(CallState.NOT_RUN, "stopped"))
        request = TurnRequest(
            conversation_id=conversation_id, history=history, user_utterance=line, scenario_context=scenario.context()
        )
        exchange = client.call("POST", "/turn", request.model_dump())
        if _unreachable(exchange):
            return done(CallState.NOT_RUN, "no_connection")
        latency = round(exchange.elapsed * 1000, 3)
        answer, problem, words = _read_answer(exchange)
        if answer is None:
            turns.append(SavedTurn(speaker="bot", text=words, latency_ms=latency, problem=problem))
            errors += 1
            late = exchange.failure is FailureKind.TIMEOUT
            if late:  # the bot may still be working on it: tell it to stop, whatever it answers
                client.call("POST", "/reset", {"conversation_id": conversation_id})
            if late or play.whole_only or errors == MAX_ERRORS:
                return done(CallState.AGENT_ERROR, "agent_errors")
            continue  # the caller says the same line again
        errors = 0
        text = answer.agent_utterance
        turns.append(SavedTurn(speaker="bot", text=text, latency_ms=latency, tool_calls=answer.tool_calls))
        if answer.end_call:
            return done(CallState.OK, "end_call")
        if line:
            history.append(HistoryTurn(role="user", text=line))
        history.append(HistoryTurn(role="agent", text=text))
        if isinstance(caller, SeesSaves):
            caller.sees(answer.tool_calls)
        said = caller.answer(text)
        if said is None:
            return done(CallState.OK, "hangup")
        if isinstance(said, Changed):
            line = said.heard
            turns.append(SavedTurn(speaker="caller", text=said.said, heard=said.heard))
        elif isinstance(said, CutIn):
            line = said.said
            turns[-1] = turns[-1].model_copy(update={"heard": said.heard})
            history[-1] = HistoryTurn(role="agent", text=said.heard)
            turns.append(SavedTurn(speaker="caller", text=line))
        else:
            line = said
            turns.append(SavedTurn(speaker="caller", text=line))
    return done(CallState.OK, "turn_limit")


# ---------- all calls ----------


def _ask_model(client: AgentClient) -> tuple[bool, str | None]:
    """Can we reach the bot, and which language model does it say it uses?"""
    exchange = client.call("GET", "/healthz")
    if not exchange.is_2xx:
        return not _unreachable(exchange), None
    try:
        body = decode_body(exchange.body)
    except BadBodyError:
        return True, None
    model = body.get("model") if isinstance(body, dict) else None
    return True, model.encode("ascii", "replace").decode()[:80] if isinstance(model, str) and model.strip() else None


def _ask_expected(client: AgentClient, expected: str | None) -> tuple[bool, str | None]:
    """As `_ask_model`. Raises WrongModelError when the bot can be reached and runs another model than expected."""
    reachable, model = _ask_model(client)
    if expected is None:
        return reachable, model
    if reachable and model != expected:
        raise WrongModelError(model or "")
    return reachable, expected


def _print_of(scenarios: Sequence[CallScenario]) -> str:
    return fingerprint([[s.context(), repr(s)] for s in scenarios])


def saved_run(folder: Path, scenarios: Sequence[CallScenario], play: Play) -> Run | None:
    """The saved calls, without asking a bot; None when there is no run. Raises SettingsChangedError when they were
    made with another model, other scenarios or other lines, and FolderError or OSError as `check_folder` does."""
    info = check_folder(folder, scenarios, play.made_by)
    if info is None:
        return None
    new = {"model": play.model, "scenarios": _print_of(scenarios), "caller": play.caller_version}
    old = info.settings.model_dump()
    changed = [name for key, name in _SETTING_NAMES.items() if key in new and old[key] != new[key]]
    if changed:
        raise SettingsChangedError(changed)
    return _read_run(folder, info, scenarios)


def _clear(folder: Path, scenarios: Sequence[CallScenario]) -> None:
    """Remove the calls of an old run: only files that we can read as our own. run.json stays until it is written over,
    so that the folder is still known as ours when we are stopped halfway."""
    for scenario in scenarios:
        for path in (_call_file(folder, scenario), *_earlier_files(folder, scenario).values()):
            if _parse_call(path, scenario) is not None:
                path.unlink()


def run_calls(
    client: AgentClient,
    scenarios: Sequence[CallScenario],
    bot: BotSettings,
    folder: Path,
    *,
    fresh: bool = False,
    new_id: Callable[[], str],
    now: Callable[[], datetime],
    before_call: Callable[[int, CallScenario], None] = lambda number, scenario: None,
    after_call: Callable[[SavedCall], None] = lambda call: None,
    play: Play = Play(),
) -> Run:
    """Make every call that is not finished yet; stop at the first one that cannot reach the bot. When all are finished
    the bot is left alone: it does not even have to run.

    Raises SettingsChangedError, FolderError, or OSError when the folder cannot be used, and WrongModelError.
    """
    found = check_folder(folder, scenarios, play.made_by)
    (folder / CALLS_DIR).mkdir(parents=True, exist_ok=True)
    info = None if fresh else found
    saved = None if info is None else _read_run(folder, info, scenarios)
    complete = saved is not None and all(play.finished(saved, scenario) for scenario in scenarios)
    reachable, model = (False, play.model) if complete else _ask_expected(client, play.model)
    settings = RunSettings(
        address=client.address.shown,
        timeout=client.timeout,
        model=model,
        bot_settings=bot.fingerprint(),
        scenarios=_print_of(scenarios),
        caller=play.caller_version,
    )
    if saved is not None and (saved.earlier or any(c.turns or c.state in FINISHED for c in saved.calls.values())):
        run = saved
        old, new = run.info.settings.model_dump(), settings.model_dump()
        # Not knowing the model, then or now, does not make it another one.
        skip = {"model"} if old["model"] is None or new["model"] is None else set()
        changed = [name for key, name in _SETTING_NAMES.items() if key not in skip and old[key] != new[key]]
        if changed:
            raise SettingsChangedError(changed)
    else:
        _clear(folder, scenarios)
        started = now().isoformat(timespec="seconds")
        run = Run(RunInfo(made_by=play.made_by, synthetic=True, started_at=started, settings=settings), {})
        _write(folder / RUN_FILE, run.info)
    other = bot.other_customers[0].customer_name if bot.other_customers else ""
    todo = list(enumerate(scenarios, start=1))
    if play.whole_only:  # a call that broke before goes last: one that always breaks must not keep the others waiting
        todo.sort(key=lambda one: len(run.earlier.get(one[1].id, ())) + (one[1].id in run.calls))
    made = 0
    for number, scenario in todo:
        for _ in range(MAX_TRIES if play.whole_only else 1):
            if play.finished(run, scenario) or not reachable or made == play.max_calls:
                break
            if made and play.model is not None:  # the bot may have been started again with another model
                reachable, _model = _ask_expected(client, play.model)
                if not reachable:
                    break
            made += 1
            before_call(number, scenario)
            kept = False

            def save(call: SavedCall, scenario: CallScenario = scenario) -> None:
                nonlocal kept
                if not kept:
                    _keep_last_try(folder, scenario, run)
                    kept = True
                run.calls[scenario.id] = call
                _write(_call_file(folder, scenario), call)

            call = make_call(client, scenario, new_id(), now().isoformat(timespec="seconds"), other, save, play)
            reachable = call.state is not CallState.NOT_RUN
            # a try that never got through does not replace a half-made call
            if call.turns or scenario.id not in run.calls:
                save(call)
            after_call(call)
    return run
