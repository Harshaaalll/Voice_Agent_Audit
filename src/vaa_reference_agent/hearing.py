"""Speaking to the practice bot, the server's side: checks a recording and has a helper process write it down.

The helper is listen_worker.py, run by another Python that has faster-whisper: this package needs nothing new.
A recording is only held in memory: it is never written to a file, logged or sent to anything but the helper.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
from http import HTTPStatus
from pathlib import Path
from typing import Any

from vaa_reference_agent.contract import MAX_TEXT, RequestError
from vaa_reference_agent.gemini import KEY_VARIABLE
from vaa_reference_agent.llm import ConfigError, ModelError

RATE = 16_000
SHORTEST, LONGEST = 0.2, 30.0
"""Seconds of sound."""
MAX_SOUND = int(LONGEST * RATE) * 2 + 4096
"""Bytes of a WAV file; 4,096 of them for its header and for extra parts."""
HEAR_TIMEOUT = 30.0
START_TIMEOUT = 60.0
"""Seconds to load the model, before the first recording."""
MAX_LINE = 64 * 1024
WORKER = Path(__file__).with_name("listen_worker.py")
MODEL_FILES = ("model.bin", "config.json", "tokenizer.json")
"""Without the last one the speech library would look for it on the internet."""
_PROBE = "import sys, importlib.util as u; sys.exit(u.find_spec('faster_whisper') is None)"
_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows only

_FORMAT = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + RATE.to_bytes(4, "little")
_FORMAT += (RATE * 2).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
"""The `fmt ` part of a WAV file: PCM, mono, 16,000 a second, 32,000 bytes a second, 2 bytes each, 16 bit."""
_FORMATS = (_FORMAT, _FORMAT + bytes(2))
"""Some programs add two zero bytes: "nothing more follows"."""


def check_sound(data: bytes) -> None:
    """Raises RequestError unless `data` is exactly one whole WAV file, 16 kHz, mono, 16 bit, 0.2 to 30 seconds."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise RequestError("the sound must be a WAV file")
    if int.from_bytes(data[4:8], "little") != len(data) - 8:
        raise RequestError("the WAV file is cut off or its length is wrong")
    at = 12
    found: dict[bytes, int] = {}  # the parts we need, with their length
    while at < len(data):
        name, length = data[at : at + 4], int.from_bytes(data[at + 4 : at + 8], "little")
        end = at + 8 + length
        if at + 8 > len(data) or end + length % 2 > len(data):  # parts with an odd length have one byte more
            raise RequestError("the WAV file is cut off or its length is wrong")
        if name in (b"fmt ", b"data"):
            if name in found or (name == b"data" and not found):
                raise RequestError("the WAV file has its parts twice or in the wrong order")
            if name == b"fmt " and data[at + 8 : end] not in _FORMATS:
                raise RequestError("the sound must be 16 kHz, mono, 16 bit")
            found[name] = length
        at = end + length % 2
    if b"data" not in found:
        raise RequestError("the WAV file has no sound")
    length = found[b"data"]
    if length % 2 or not SHORTEST * RATE * 2 <= length <= LONGEST * RATE * 2:
        raise RequestError(f"the sound must be {SHORTEST:g} to {LONGEST:g} seconds long")


def _not_running() -> ModelError:
    return ModelError(HTTPStatus.SERVICE_UNAVAILABLE, "speech_not_running", "The speech program is not running.")


def _too_slow() -> ModelError:
    return ModelError(HTTPStatus.GATEWAY_TIMEOUT, "speech_timeout", "Writing down what was said took too long.")


def _tidy(text: str) -> str:
    """On one line, and no longer than a message may be."""
    return " ".join(text.encode("utf-8", "replace").decode("utf-8").split())[:MAX_TEXT].rstrip()


class Hearing:
    """One helper process, started at the first recording and again after it failed. It hears one at a time."""

    def __init__(
        self,
        python: str | Path,
        model: str | Path,
        timeout: float = HEAR_TIMEOUT,
        start_timeout: float = START_TIMEOUT,
        worker: Path = WORKER,
    ) -> None:
        # -I: this package's folder and the user's PYTHONPATH must not hide modules of the speech library
        self._command = [str(python), "-I", str(worker), str(model)]
        self._timeout = timeout
        self._start_timeout = start_timeout
        self._turn = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._closed = False
        self._number = 0  # of the last recording

    def write_down(self, sound: bytes) -> str:
        """What was said in a WAV file that passed check_sound; "" when nothing was understood. Raises ModelError."""
        if not self._turn.acquire(timeout=self._start_timeout + self._timeout):
            raise _too_slow()
        try:
            process = self._running()
            self._number = (self._number + 1) % 2**32
            head = self._number.to_bytes(4, "big") + len(sound).to_bytes(4, "big")
            answer = self._ask(process, head + sound, self._timeout)
            text = answer.get("text")
            # another number: it wrote too much before, and this is the text of an older recording
            if answer.get("number") != self._number or not isinstance(text, str):
                raise _not_running()
            return _tidy(text)
        except ModelError:
            self._stop()  # the next recording gets a new one
            raise
        finally:
            self._turn.release()

    def close(self) -> None:
        """Ends the helper, also while it is busy. It is not started again."""
        self._closed = True
        process = self._process
        if process is not None:
            process.kill()  # who waits for its answer now gives up
        with self._turn:
            self._stop()

    def _running(self) -> subprocess.Popen[bytes]:
        if self._process is not None and self._process.poll() is None:
            return self._process
        self._stop()
        if self._closed:
            raise _not_running()
        try:
            self._process = process = subprocess.Popen(
                self._command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={name: value for name, value in os.environ.items() if name != KEY_VARIABLE},
                creationflags=_NO_WINDOW,
            )
        except OSError as e:
            raise _not_running() from e
        # closed meanwhile: whoever closed it may have missed this process
        if self._closed or self._ask(process, b"", self._start_timeout) != {"ready": True}:
            raise _not_running()
        return process

    def _ask(self, process: subprocess.Popen[bytes], data: bytes, seconds: float) -> dict[str, Any]:
        """Sends `data` and reads one line. Raises ModelError; the helper is then of no more use."""
        assert process.stdin is not None and process.stdout is not None
        late = threading.Event()

        def give_up() -> None:
            late.set()
            process.kill()  # ends the waiting below

        timer = threading.Timer(seconds, give_up)
        timer.daemon = True
        timer.start()
        answer: object = None
        try:
            process.stdin.write(data)
            process.stdin.flush()
            line = process.stdout.readline(MAX_LINE)
            if line.endswith(b"\n"):
                answer = json.loads(line)
        except (OSError, ValueError, RecursionError):
            pass  # it died or wrote something else
        finally:
            timer.cancel()
            timer.join()
        if late.is_set():
            raise _too_slow()
        if not isinstance(answer, dict):
            raise _not_running()
        return answer

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                with contextlib.suppress(OSError):  # what it did not read any more
                    pipe.close()


def has_speech_package(python: Path) -> bool:
    """Whether this Python starts and has faster-whisper. The package is not loaded: that takes seconds."""
    try:
        done = subprocess.run(
            [str(python), "-I", "-c", _PROBE],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def hearing_from(python: str, model: str) -> Hearing | None:
    """The settings `--speech-python` and `--speech-model`; None when both are empty. Raises ConfigError."""
    python, model = python.strip(), model.strip()
    if not python and not model:
        return None
    if not python or not model:
        raise ConfigError(
            "to speak to the bot, give both --speech-python PATH and --speech-model FOLDER "
            "(or AGENT_SPEECH_PYTHON and AGENT_SPEECH_MODEL)"
        )
    program, folder = Path(python).absolute(), Path(model).absolute()
    if not program.is_file():
        raise ConfigError("--speech-python (AGENT_SPEECH_PYTHON) must be the python file of the speech environment")
    missing = [name for name in MODEL_FILES if not (folder / name).is_file()]
    if missing:
        raise ConfigError(f"--speech-model (AGENT_SPEECH_MODEL) must be a model folder; it has no {missing[0]}")
    if not has_speech_package(program):
        raise ConfigError("the Python of --speech-python (AGENT_SPEECH_PYTHON) does not start or has no faster-whisper")
    return Hearing(program, folder)
