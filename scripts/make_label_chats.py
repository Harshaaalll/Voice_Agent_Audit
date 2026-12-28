"""Phone the practice bot with 60 scripted callers and write chats that a person can label without knowing the bot.

Usage:  uv run python scripts/make_label_chats.py URL --model qwen3:1.7b
        uv run python scripts/make_label_chats.py URL --model gemini:gemini-3.5-flash-lite [--max-calls N]
        uv run python scripts/make_label_chats.py --write
        [--pause SECONDS] [--timeout SECONDS] [--raw DIR] [--out DIR]

Start the practice bot with that model first (`python -m vaa_reference_agent --model ...`). Each model gets 30 of the 60
stories in evals/judges/stories-v1.jsonl, one call at a time. Every answer is saved at once. The run stops when the
model or the bot is away or the free limit is reached; the same command goes on later and makes only the missing calls.
A call is only made again when it is broken, never because of what the bot said. Why each broken try was not kept is
noted in remade.jsonl next to the saved calls. Only one start at a time can use that folder.

`--write` needs all 60 calls. It makes chats-v1.jsonl (blind: only a neutral id and the words), key-v1.json (which bot
made which chat, and every try that was not kept; not in git) and chats-v1.meta.json (checksums and counts).
Exit code: 0 finished, 1 calls are missing, 2 wrong use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import secrets
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from vaa.adapter.client import (
    Address,
    AddressError,
    AgentClient,
    BadBodyError,
    Exchange,
    FailureKind,
    Transport,
    decode_body,
    parse_address,
)
from vaa.adapter.conformance import why_no_reply
from vaa.simulate.runner import (
    MAX_TRIES,
    CallState,
    FolderError,
    Run,
    SavedCall,
    SettingsChangedError,
    WrongModelError,
    is_whole,
    run_calls,
    saved_run,
)
from vaa.simulate.scenarios import BotSettings, CallScenario, FileError, fingerprint
from vaa.simulate.stories import Story, load_stories, story_play

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

ROOT = Path(__file__).resolve().parents[1]
STORIES = ROOT / "evals" / "judges" / "stories-v1.jsonl"
RAW = ROOT / "reports" / "label-chats-raw"
OUT = ROOT / "evals" / "judges"
SPLIT_FILE, REMADE_FILE, LOCK_FILE = "split.json", "remade.jsonl", "lock"
CHATS_FILE, KEY_FILE, META_FILE = "chats-v1.jsonl", "key-v1.json", "chats-v1.meta.json"

LOCAL, GOOGLE = "qwen3:1.7b", "gemini:gemini-3.5-flash-lite"
FOLDERS = {LOCAL: "local", GOOGLE: "google"}
PAUSE = {LOCAL: 0.0, GOOGLE: 6.0}
AWAY = frozenset({502, 503, 504})
REQUESTS_PER_TURN = 4
MAX_MESSAGE = 300
ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")
"""Codes are counted in a public file, so nothing else that a bot sends gets there."""

Json = dict[str, Any]


# ---------- the bot ----------


class LabelClient(AgentClient):
    """Waits between turns and counts them. An answer that says the model is away counts as no connection: the call is
    then "not run", and the run stops."""

    def __init__(
        self,
        address: Address,
        timeout: float,
        transport: Transport | None = None,
        pause: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(address, timeout, transport)
        self._pause = pause
        self._sleep = sleep
        self.turns = 0
        """Turns the model had to answer. The opening line is a fixed text and does not count."""
        self.away: tuple[int | None, str] | None = None
        """Set when the last request found the bot or its model away: status (None: no connection) and error code."""
        self.last: tuple[str, Exchange] | None = None
        """Path and answer of the last request that decides how the call goes on, as it came."""

    def new_call(self) -> None:
        self.last = None

    def call(self, method: str, path: str, payload: Json | None = None) -> Exchange:
        if path == "/turn" and payload is not None and payload["user_utterance"]:
            if self.turns and self._pause:
                self._sleep(self._pause)
            self.turns += 1
        exchange = super().call(method, path, payload)
        if path == "/turn" or self.last is None:  # a /reset after a late answer says nothing about the call
            self.last = (path, exchange)
        self.away = None
        if exchange.failure is None and exchange.status in AWAY:
            self.away = (exchange.status, _error(exchange.body)[0])
            return replace(exchange, failure=FailureKind.NO_CONNECTION, connected=False)
        if exchange.failure is not None and not exchange.connected:
            self.away = (None, "")
        return exchange


def _error(body: bytes) -> tuple[str, str]:
    """The bot's error code and message; empty when it gives none."""
    try:
        decoded = decode_body(body)
    except BadBodyError:
        return "", ""
    code, message = (decoded.get("error"), decoded.get("message")) if isinstance(decoded, dict) else ("", "")
    return code if isinstance(code, str) else "", message if isinstance(message, str) else ""


def why_stopped(away: tuple[int | None, str]) -> str:
    status, code = away
    again = "run the same command again"
    if status is None:
        return f"We could not reach the bot.\nTo go on, start it, then {again}."
    if code == "model_quota":
        return f"The AI model's free limit is reached.\nTo go on, {again} later."
    if code == "model_key_refused":
        return f"Google refused the key.\nPut a key that works in GEMINI_API_KEY, start the bot again, then {again}."
    if code == "model_not_installed":
        return f"The AI model is not installed, or its name is wrong.\nCheck that, then {again}."
    if status == 503:
        return f"The AI model is not running, too busy or cannot be reached.\nTo go on, {again} later."
    what = "did not reply in time" if status == 504 else "gave no usable reply"
    return f"The AI model {what}.\nTo go on, {again}. The call that broke is then made last."


# ---------- tries that were not kept ----------


def not_kept(call: SavedCall, model: str, last: tuple[str, Exchange] | None) -> Json:
    """Why this call is not whole. `turn` is the bot's turn that broke: 1 is its opening line, 0 is before that."""
    good = sum(turn.speaker == "bot" and turn.problem is None for turn in call.turns)
    problem = next((turn.problem for turn in call.turns if turn.problem), call.note)
    turn, status, code, message = 0, None, str(call.stop_reason), ""
    if last is not None:
        path, exchange = last
        turn = good + 1 if path == "/turn" else 0
        status = exchange.status
        if exchange.failure is not None:
            code = exchange.failure.value
        elif exchange.is_2xx:
            code = "unusable_answer"
        else:
            code, message = _error(exchange.body)
            if not ERROR_CODE.fullmatch(code):
                code = f"http_{status}"
        problem = problem or why_no_reply(exchange)
    return {
        "story": call.scenario_id,
        "model": model,
        "time": call.started_at,
        "turn": turn,
        "status": status,
        "error": code,
        "message": (message or problem)[:MAX_MESSAGE],
    }


def read_remade(raw: Path) -> list[Json]:
    """Every try of all starts that was not kept. Raises FolderError."""
    path = raw / REMADE_FILE
    if not path.exists():
        return []
    try:
        notes = [json.loads(line) for line in path.read_text(encoding="ascii").splitlines()]
        good = all(ERROR_CODE.fullmatch(note["error"]) for note in notes)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        raise FolderError(f"{REMADE_FILE} there is broken") from e
    if not good:
        raise FolderError(f"{REMADE_FILE} there is broken")
    return notes


def _write_remade(raw: Path, notes: Sequence[Json]) -> None:
    """The whole file each time: a start that is killed here must not leave half a line."""
    _write_all({raw / REMADE_FILE: "".join(json.dumps(note) + "\n" for note in notes)})


def count_errors(notes: Sequence[Json]) -> dict[str, int]:
    return dict(sorted(Counter(note["error"] for note in notes).items()))


# ---------- one start at a time ----------


@contextmanager
def only_one(raw: Path) -> Iterator[None]:
    """Raises FolderError while another start uses the folder. The system holds the lock, not the file: it lets go when
    the process ends, also when it is killed. So the file may stay, and is never deleted."""
    raw.mkdir(parents=True, exist_ok=True)
    lock = os.open(raw / LOCK_FILE, os.O_RDWR | os.O_CREAT)
    try:
        try:
            if sys.platform == "win32":
                msvcrt.locking(lock, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError) as e:
            raise FolderError("this command is already making calls in another window. Wait for it, or stop it") from e
        yield
    finally:
        os.close(lock)


# ---------- who gets which story ----------


@dataclass(frozen=True)
class Split:
    seed: str
    """Random, and only in files that git ignores: whoever knows it knows which bot made which chat."""
    stories: str


def _stories_print(stories: Sequence[Story]) -> str:
    return fingerprint([story.model_dump() for story in stories])


def assign(stories: Sequence[Story], seed: str) -> dict[str, tuple[Story, ...]]:
    """Half of the stories for each model, balanced over hard and language."""
    rng = random.Random(f"{seed}:split")
    kinds: dict[tuple[bool, str], list[Story]] = {}
    for story in sorted(stories, key=lambda story: story.id):
        kinds.setdefault((story.hard, story.language), []).append(story)
    dealt: list[Story] = []
    for kind in sorted(kinds):
        rng.shuffle(kinds[kind])
        dealt += kinds[kind]
    models = [LOCAL, GOOGLE]
    rng.shuffle(models)
    return {model: tuple(sorted(dealt[start::2], key=lambda story: story.id)) for start, model in enumerate(models)}


def chat_order(stories: Sequence[Story], seed: str) -> list[Story]:
    """The first one becomes c01."""
    order = sorted(stories, key=lambda story: story.id)
    random.Random(f"{seed}:order").shuffle(order)
    return order


def read_split(raw: Path, stories: Sequence[Story]) -> Split | None:
    """None when nothing was started yet. Raises FolderError."""
    path = raw / SPLIT_FILE
    if not path.exists():
        if any((raw / folder).exists() for folder in FOLDERS.values()):
            raise FolderError(f"there are calls, but no {SPLIT_FILE} that says which bot gets which story")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        split = Split(data["seed"], data["stories"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        raise FolderError(f"{SPLIT_FILE} there is broken") from e
    if not isinstance(split.seed, str) or not split.seed:
        raise FolderError(f"{SPLIT_FILE} there is broken")
    if split.stories != _stories_print(stories):
        raise FolderError("it belongs to other stories")
    return split


def new_split(raw: Path, stories: Sequence[Story]) -> Split:
    split = Split(secrets.token_hex(16), _stories_print(stories))
    raw.mkdir(parents=True, exist_ok=True)
    _write_all({raw / SPLIT_FILE: json.dumps({"seed": split.seed, "stories": split.stories}) + "\n"})
    return split


# ---------- the files for labelling ----------


def _write_all(files: Mapping[Path, str]) -> None:
    """Whole files or nothing. ASCII with LF, so that a checksum is the same on every computer."""
    parts = {path: path.with_name(path.name + ".part") for path in files}
    for path, text in files.items():
        parts[path].write_bytes(text.encode("ascii"))
    for path, part in parts.items():
        os.replace(part, path)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def is_short(call: SavedCall, story: Story) -> bool:
    """The bot ended the call before the caller had said everything."""
    return sum(turn.speaker == "caller" for turn in call.turns) < len(story.lines)


def outputs(
    stories: Sequence[Story], seed: str, calls: Mapping[str, tuple[str, SavedCall]], remade: Sequence[Json] = ()
) -> dict[str, str]:
    """File name to text. `calls`: story id to model and whole call. Only the key says anything about the bots."""
    chats: list[str] = []
    key: Json = {}
    for number, story in enumerate(chat_order(stories, seed), start=1):
        chat_id = f"c{number:02}"
        model, call = calls[story.id]
        turns = [{"speaker": turn.speaker, "text": turn.text} for turn in call.turns]
        chats.append(json.dumps({"id": chat_id, "turns": turns}) + "\n")
        key[chat_id] = {
            "story": story.id,
            "model": model,
            "date": call.started_at[:10],
            "stop_reason": call.stop_reason,
        }
    chats_text = "".join(chats)
    key_text = json.dumps({"seed": seed, "chats": key, "tries_not_kept": list(remade)}, indent=1) + "\n"
    meta = {
        "what": "Synthetic calls: scripted callers with made-up loans, answered by an AI practice bot. "
        "Which bot made which chat is kept apart until the labels are done.",
        "synthetic": True,
        "chats_sha256": _sha256(chats_text),
        "key_sha256": _sha256(key_text),
        "counts": {
            "chats": len(stories),
            "ended_early_by_the_bot": sum(is_short(calls[story.id][1], story) for story in stories),
            "hard": sum(story.hard for story in stories),
            "en": sum(story.language == "en" for story in stories),
            "hinglish": sum(story.language == "hinglish" for story in stories),
        },
        "tries_not_kept": count_errors(remade),
    }
    return {KEY_FILE: key_text, CHATS_FILE: chats_text, META_FILE: json.dumps(meta, indent=1) + "\n"}


def _write_outputs(stories: Sequence[Story], raw: Path, out: Path) -> str | None:
    """None when written, else what is missing. Raises FolderError, SettingsChangedError or OSError."""
    taken = [name for name in (CHATS_FILE, KEY_FILE, META_FILE) if (out / name).exists()]
    if taken:
        raise FolderError(f"{out / taken[0]} is already there and is never written over")
    split = read_split(raw, stories)
    if split is None:
        return "No calls were made yet."
    calls: dict[str, tuple[str, SavedCall]] = {}
    missing = []
    for model, own in assign(stories, split.seed).items():
        run = saved_run(raw / FOLDERS[model], [story.scenario() for story in own], story_play(own, model))
        whole = {} if run is None else {key: (model, call) for key, call in run.calls.items() if is_whole(call)}
        calls |= whole
        if len(whole) < len(own):
            missing.append(f"{model}: {len(whole)} of {len(own)} calls are whole.")
    if missing:
        return "\n".join(missing)
    files = outputs(stories, split.seed, calls, read_remade(raw))
    out.mkdir(parents=True, exist_ok=True)
    _write_all({out / name: text for name, text in files.items()})
    return None


# ---------- command ----------


def _seconds(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value >= 0):
        raise ValueError(text)
    return value


def _count(text: str) -> int:
    value = int(text)
    if value < 1:
        raise ValueError(text)
    return value


def make_calls(
    client: LabelClient, own: Sequence[Story], model: str, raw: Path, max_calls: int | None, remade: list[Json]
) -> Run:
    """Adds to `remade` and its file. No story id is printed: the screen would tell which bot got it."""
    broken: dict[int, int] = {}
    current = 0

    def before(number: int, scenario: CallScenario) -> None:
        nonlocal current
        current = number
        client.new_call()
        print(f"Call {number} of {len(own)}", flush=True)

    def after(call: SavedCall) -> None:
        if not is_whole(call):
            remade.append(not_kept(call, model, client.last))
            _write_remade(raw, remade)
        if is_whole(call):
            print(f"    done ({sum(turn.speaker == 'bot' for turn in call.turns)} bot turns)", flush=True)
        elif call.state is CallState.NOT_RUN:
            print("    not finished", flush=True)
        else:
            why = next((turn.problem for turn in call.turns if turn.problem), call.note)
            broken[current] = broken.get(current, 0) + 1
            print(f"    broken: {why}", flush=True)
            if broken[current] == MAX_TRIES:
                print(f"    Call {current} broke {MAX_TRIES} times. Going on without it.", flush=True)

    return run_calls(
        client,
        [story.scenario() for story in own],
        BotSettings(synthetic=True),
        raw / FOLDERS[model],
        new_id=lambda: f"vaa-label-{uuid.uuid4().hex}",
        now=lambda: datetime.now().astimezone(),
        before_call=before,
        after_call=after,
        play=story_play(own, model, max_calls),
    )


def main(
    argv: Sequence[str] | None = None,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description="Make 60 blind chats with the practice bot for a person to label.")
    parser.add_argument("url", nargs="?", help="address of the practice bot, for example http://127.0.0.1:8091")
    parser.add_argument("--model", choices=list(FOLDERS), help="the model the bot must run")
    parser.add_argument("--max-calls", type=_count, metavar="N", help="stop after this many calls, tries included")
    parser.add_argument("--pause", type=_seconds, help="seconds between two turns (0; for the gemini: model 6)")
    parser.add_argument("--timeout", type=_seconds, default=120.0, help="seconds per reply (default 120)")
    parser.add_argument("--raw", type=Path, default=RAW, help="folder for the saved calls; not in git")
    parser.add_argument("--write", action="store_true", help="write the chats once all calls are whole")
    parser.add_argument("--out", type=Path, default=OUT, help="folder for --write")
    options = parser.parse_args(argv)
    raw: Path = options.raw
    if options.write == (options.url is not None) or options.write == (options.model is not None):
        parser.error("give URL and --model to make calls, or only --write")
    if options.timeout == 0:
        parser.error("--timeout must be above 0")
    try:
        stories = load_stories(STORIES)
        if options.write:
            missing = _write_outputs(stories, raw, options.out)
            if missing is not None:
                print(f"{missing}\nNothing was written: all {len(stories)} calls must be whole.")
                return 1
            print(f"Wrote {CHATS_FILE}, {KEY_FILE} (not in git) and {META_FILE} in {options.out}")
            return 0
        model: str = options.model
        address = parse_address(options.url)
        pause = PAUSE[model] if options.pause is None else options.pause
        client = LabelClient(address, options.timeout, transport, pause, sleep)
        run = None
        with only_one(raw):
            split = read_split(raw, stories) or new_split(raw, stories)
            own = assign(stories, split.seed)[model]
            remade = read_remade(raw)
            try:
                run = make_calls(client, own, model, raw, options.max_calls, remade)
            except KeyboardInterrupt:
                print("Stopped. What was said is saved. Run the same command again to go on.")
            finally:
                if client.turns:
                    print(f"Turns made now: {client.turns} (each can use up to {REQUESTS_PER_TURN} model requests)")
                counts = ", ".join(f"{code} {count}" for code, count in count_errors(remade).items())
                print(f"Tries not kept, all starts so far: {len(remade)}{counts and f' ({counts})'}")
    except WrongModelError as e:
        parser.error(f"the bot must run {options.model}, but it says: {str(e) or 'no model'}")
    except SettingsChangedError as e:
        parser.error(
            f"{raw} holds calls made with other settings ({e}). Use the same address and --timeout as before. "
            "Only if that is not possible, move it away: then all calls are made again"
        )
    except FolderError as e:
        parser.error(f"cannot go on: {e}. Nothing was changed")
    except (AddressError, FileError) as e:
        parser.error(str(e))
    except OSError:
        parser.error("cannot read or write the files")
    if run is None:
        return 1
    whole = [call for call in run.calls.values() if is_whole(call)]
    short = sum(is_short(call, story) for call in whole for story in own if story.id == call.scenario_id)
    print(f"{model}: {len(whole)} of {len(own)} calls are whole. The bot ended {short} of them early.")
    if len(whole) == len(own):
        return 0
    if client.away is not None:
        print(f"Stopped. {why_stopped(client.away)}")
    else:
        print("To go on, run the same command again. Only the missing calls are made.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
