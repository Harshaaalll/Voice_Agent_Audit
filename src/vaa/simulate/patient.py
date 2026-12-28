"""Phones a bot whose AI model may be away or out of its free limit: shared by `vaa test-readback` and
scripts/make_label_chats.py.

The run stops when the model or the bot is away, every try that was not kept is noted with its reason, and only one
start at a time can use a folder.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

from vaa.adapter.client import Address, AgentClient, BadBodyError, Exchange, FailureKind, Transport, decode_body
from vaa.adapter.conformance import why_no_reply
from vaa.simulate.runner import FolderError, SavedCall

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

REMADE_FILE, LOCK_FILE = "remade.jsonl", "lock"
AWAY = frozenset({502, 503, 504})
MAX_MESSAGE = 300
ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")
"""Codes are counted in a public file, so nothing else that a bot sends gets there."""

Json = dict[str, Any]


# ---------- the bot ----------


class PatientClient(AgentClient):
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


def write_remade(raw: Path, notes: Sequence[Json]) -> None:
    """The whole file each time: a start that is killed here must not leave half a line."""
    part = raw / f"{REMADE_FILE}.part"
    part.write_bytes("".join(json.dumps(note) + "\n" for note in notes).encode("ascii"))
    os.replace(part, raw / REMADE_FILE)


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
