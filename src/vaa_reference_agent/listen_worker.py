"""The listening helper of the practice bot: writes down what is said in the sounds it is sent.

Usage:  SPEECH_PYTHON listen_worker.py MODEL_FOLDER

The bot starts it (see hearing.py) with another Python, the one that has faster-whisper, so this file imports nothing
from the bot. The model is read from MODEL_FOLDER; nothing is downloaded, and no sound or text is written to a file.

It talks over its own input and output:
- out, once the model is loaded: `{"ready": true}` and a line end;
- in: 4 bytes with the number of the sound, 4 bytes with its length (both big endian), then a WAV file of that length:
  16 kHz, mono, 16 bit;
- out, for each sound: `{"number": its number, "text": "..."}` and a line end.
It ends when its input ends, so also when the bot was killed.
"""

from __future__ import annotations

import io
import json
import os
import sys
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

RATE = 16_000
THREADS = 4
LISTEN = {"language": "en", "beam_size": 5, "condition_on_previous_text": False, "without_timestamps": True}
"""The same as in scripts/hear_hearing_cases.py: no prompt, and nothing carried over from the sentence before."""
SILENCE = 0.001
"""Loudness, from 0 to 1, that no sample reaches when the microphone is off. The model writes "you" for such a sound."""
SHORT_SILENCE = 0.01
"""The same for sounds under a second: the model writes words also for a short, very quiet noise."""


def load_model(folder: Path) -> Callable[[bytes], str]:
    os.environ["HF_HUB_OFFLINE"] = "1"  # before the import: the library may not ask the internet for anything
    import faster_whisper
    import numpy as np

    model = faster_whisper.WhisperModel(
        str(folder), device="cpu", compute_type="int8", cpu_threads=THREADS, local_files_only=True
    )

    def listen(sound: bytes) -> str:
        with wave.Wave_read(io.BytesIO(sound)) as file:
            data = file.readframes(file.getnframes())
        samples = np.frombuffer(data, np.int16).astype(np.float32) / 32768
        if np.abs(samples).max(initial=0) < (SILENCE if len(samples) >= RATE else SHORT_SILENCE):
            return ""
        segments, _ = model.transcribe(samples, **LISTEN)
        return "".join(segment.text for segment in segments).strip()

    return listen


def _answer(out: BinaryIO, data: dict[str, Any]) -> None:
    out.write(json.dumps(data).encode("ascii") + b"\n")
    out.flush()


def serve(listen: Callable[[bytes], str], sounds: BinaryIO, out: BinaryIO) -> None:
    """Answers one sound after the other until the input ends."""
    _answer(out, {"ready": True})
    while len(head := sounds.read(8)) == 8:
        number, length = int.from_bytes(head[:4], "big"), int.from_bytes(head[4:], "big")
        sound = sounds.read(length)
        if len(sound) != length:
            return
        _answer(out, {"number": number, "text": listen(sound)})


def main() -> None:
    # what a library prints must not end up between the answers
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    serve(load_model(Path(sys.argv[1])), sys.stdin.buffer, out)


if __name__ == "__main__":
    main()
