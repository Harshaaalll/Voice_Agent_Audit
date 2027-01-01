"""Let a speech program write down what it hears in the WAV files of speak_hearing_cases.py, clear and as on a phone.

Usage:  python scripts/hear_hearing_cases.py FOLDER RESULTS.jsonl --model MODEL_FOLDER
        [--part 1/2] [--limit N] [--threads 4]

It needs its own Python environment, with faster-whisper. The model is read from MODEL_FOLDER; nothing is downloaded and
nothing leaves the computer. Every sentence is heard twice:

- clear: the file as it is.
- phone: 300 to 3,400 Hz, white noise 12 dB below the voice, 8-bit mu-law. The noise follows from the id of the
  sentence, so any order gives the same sound.

One row is added to RESULTS.jsonl for each sentence and sound, so the run can be stopped (Ctrl+C) and started again. It
refuses to go on in a file that was made with other settings or other sentences. `--part 1/2` takes every second
sentence and writes RESULTS-part1of2.jsonl, so that two can run at once.
Nothing is scored here: see report_hearing.py. Exit code: 0 done, 1 sentences without a sound file, 2 wrong use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

CASES = Path(__file__).resolve().parents[1] / "evals" / "hearing" / "cases-v1.jsonl"
RATE = 16_000
SOUNDS = ("clear", "phone")
LISTEN = {"language": "en", "beam_size": 5, "condition_on_previous_text": False, "without_timestamps": True}
"""No prompt, and nothing carried over from the sentence before."""
PHONE = "300 to 3,400 Hz, white noise 12 dB below the voice, 8-bit mu-law"

Json = dict[str, Any]
Listen = Callable[[Any], str]


class HearingError(Exception):
    """The run cannot start or go on. The message says why."""


def load_cases(path: Path = CASES) -> list[Json]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sound_name(case: Json) -> str:
    """The same as in speak_hearing_cases.py: both run without this project, so they share no module."""
    return f"{case['id']}-{hashlib.sha256(f'{case["voice"]}|{case["text"]}'.encode()).hexdigest()[:8]}.wav"


def text_sha256(case: Json) -> str:
    return hashlib.sha256(case["text"].encode()).hexdigest()


# ---------- sound ----------


def read_wav(path: Path) -> Any:
    """Samples from -1 to 1. Raises HearingError."""
    import numpy as np

    try:
        with wave.open(str(path), "rb") as file:
            if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (RATE, 1, 2) or not file.getnframes():
                raise HearingError(f"{path.name} is no 16 kHz mono sound with 16 bits")
            data = file.readframes(file.getnframes())
            if len(data) != 2 * file.getnframes():
                raise HearingError(f"{path.name} is cut off: delete it and let it be spoken again")
            return np.frombuffer(data, np.int16).astype(np.float32) / 32768
    except (wave.Error, EOFError, OSError) as e:
        raise HearingError(f"{path.name} cannot be read: {e}") from e


def phone(samples: Any, case_id: str) -> Any:
    """The same sound as over a phone line."""
    import numpy as np

    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(case_id.encode()).digest()[:8], "big"))
    spectrum = np.fft.rfft(samples)
    hertz = np.fft.rfftfreq(len(samples), 1 / RATE)
    spectrum[(hertz < 300) | (hertz > 3400)] = 0
    sound = np.fft.irfft(spectrum, len(samples))
    loudness = np.sqrt((sound**2).mean())
    sound = sound + rng.normal(0, loudness / 10 ** (12 / 20), len(sound))
    sound = sound / (np.abs(sound).max() + 1e-9) * 0.8
    squeezed = np.sign(sound) * np.log1p(255 * np.abs(sound)) / np.log(256)
    squeezed = np.round(squeezed * 127) / 127
    return (np.sign(squeezed) * (256 ** np.abs(squeezed) - 1) / 255).astype(np.float32)


# ---------- the speech program ----------


def load_model(folder: Path, threads: int) -> tuple[Listen, Json]:
    """What listens, and the settings that must stay the same in one run. Raises HearingError."""
    weights = folder / "model.bin"
    if not weights.is_file():
        raise HearingError("the model folder has no model.bin")
    try:
        import ctranslate2
        import faster_whisper
        import numpy as np
    except ImportError as e:
        raise HearingError(f"the package {e.name} is missing: run this in the environment with faster-whisper") from e
    with weights.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    model = faster_whisper.WhisperModel(
        str(folder), device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True
    )

    def listen(samples: Any) -> str:
        segments, _ = model.transcribe(samples, **LISTEN)
        return "".join(segment.text for segment in segments).strip()

    versions = {"faster-whisper": faster_whisper.__version__, "ctranslate2": ctranslate2.__version__}
    settings = {
        "tool": "faster-whisper",
        "model": folder.resolve().name.removeprefix("model-"),
        "model_sha256": digest,
        "device": "cpu",
        "compute_type": "int8",
        **LISTEN,
        "phone": PHONE,
        "versions": {**versions, "numpy": np.__version__},
    }
    return listen, settings


# ---------- the results file ----------


def part_file(results: Path, part: tuple[int, int]) -> Path:
    return results if part == (1, 1) else results.with_stem(f"{results.stem}-part{part[0]}of{part[1]}")


def read_done(path: Path, cases: Sequence[Json], settings: Json) -> set[tuple[str, str]]:
    """What is in the file already. A last line that was cut off is taken out, but only of a file whose other lines are
    rows of this run. Raises HearingError."""
    if not path.exists():
        return set()
    data = path.read_bytes()
    whole = data[: data.rfind(b"\n") + 1]
    if data and not whole:
        raise HearingError(f"{path.name} holds no complete row, so it may be another file: move or delete it")
    known = {case["id"]: text_sha256(case) for case in cases}
    done: set[tuple[str, str]] = set()
    for number, line in enumerate(whole.splitlines(), start=1):
        try:
            row = json.loads(line)
            key, digest, made_with = (row["id"], row["sound"]), row["text_sha256"], row["settings"]
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            raise HearingError(f"{path.name}, line {number}: this is no row of this test") from e
        if not all(isinstance(part, str) for part in key):
            raise HearingError(f"{path.name}, line {number}: this is no row of this test")
        if known.get(key[0]) != digest or key[1] not in SOUNDS:
            raise HearingError(f"{path.name}, line {number}: made for other sentences or another part")
        if made_with != settings:
            raise HearingError(f"{path.name}, line {number}: made with another model or other settings")
        if key in done:
            raise HearingError(f"{path.name}, line {number}: {key[0]} {key[1]} is there twice")
        done.add(key)
    if whole != data:
        with path.open("r+b") as file:
            file.truncate(len(whole))
    return done


def hear(cases: Sequence[Json], folder: Path, path: Path, listen: Listen, extra: Json) -> None:
    """Adds the rows that are not there. `cases`: each with the sounds that are still to be heard."""
    with path.open("ab") as out:
        for number, case in enumerate(cases, start=1):
            samples = read_wav(folder / sound_name(case))
            for sound in case["left"]:
                heard_samples = phone(samples, case["id"]) if sound == "phone" else samples
                start = time.perf_counter()
                heard = listen(heard_samples)
                seconds = round(time.perf_counter() - start, 2)
                row = {"id": case["id"], "sound": sound, "heard": heard, "seconds": seconds}
                row |= {"text_sha256": text_sha256(case), **extra}
                out.write(json.dumps(row, ensure_ascii=False).encode(errors="backslashreplace") + b"\n")
                out.flush()
            if number % 25 == 0 or number == len(cases):
                print(f"{number} of {len(cases)}", flush=True)


# ---------- the command ----------


def part_of(text: str) -> tuple[int, int]:
    number, _, count = text.partition("/")
    if not (number.isdecimal() and count.isdecimal() and 1 <= int(number) <= int(count)):
        raise argparse.ArgumentTypeError("write it like 1/2")
    return int(number), int(count)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Let a speech program hear the sentences of the hearing test.")
    parser.add_argument("folder", type=Path, help="the WAV files")
    parser.add_argument("results", type=Path, metavar="RESULTS.jsonl")
    parser.add_argument("--model", type=Path, required=True, metavar="MODEL_FOLDER", help="a faster-whisper model")
    parser.add_argument("--part", type=part_of, default=(1, 1), metavar="I/N", help="one part of the work: 1/2")
    parser.add_argument("--limit", type=int, metavar="N", help="hear at most N more sentences")
    parser.add_argument("--threads", type=int, default=4)
    options = parser.parse_args(argv)
    if options.threads < 1 or (options.limit is not None and options.limit < 1):
        parser.error("--limit and --threads must be 1 or more")
    part: tuple[int, int] = options.part
    cases = load_cases()[part[0] - 1 :: part[1]]
    path = part_file(options.results, part)
    try:
        listen, settings = load_model(options.model, options.threads)
        done = read_done(path, cases, settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        todo = [{**case, "left": [sound for sound in SOUNDS if (case["id"], sound) not in done]} for case in cases]
        todo = [case for case in todo if case["left"]]
        ready = [case for case in todo if (options.folder / sound_name(case)).exists()]
        print(f"{len(cases)} sentences, {len(cases) - len(todo)} done, {len(todo) - len(ready)} without a sound file")
        hear(ready[: options.limit], options.folder, path, listen, {"threads": options.threads, "settings": settings})
    except HearingError as e:
        parser.error(str(e))
    except KeyboardInterrupt:
        print("stopped; the same command goes on from here")
        return 1
    return 1 if len(ready) < len(todo) else 0


if __name__ == "__main__":
    sys.exit(main())
