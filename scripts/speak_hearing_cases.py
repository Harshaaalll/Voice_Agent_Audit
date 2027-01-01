"""Let the computer say the sentences of evals/hearing/cases-v1.jsonl: one 16 kHz mono WAV for each.

Usage:  python scripts/speak_hearing_cases.py FOLDER [--group laptop|indian|all] [--limit N]

The `indian` voices need their own Python environment, with edge-tts and faster-whisper; `laptop` needs no package.
FOLDER must be outside this repository: sound is not published.

- laptop (the default): the American voices that come with Windows, through PowerShell 7. Nothing leaves the computer.
- indian: the Indian English voices of Microsoft's online service (edge-tts). The made-up sentences are SENT TO
  MICROSOFT, one at a time with a pause, three tries each. It stops when three sentences in a row fail.

It goes on where it stopped. A file gets its name only when it is complete, and the name follows from the voice and the
text, so the sound of a changed sentence is never used. Exit code: 0 all made, 1 some are missing, 2 wrong use.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "hearing" / "cases-v1.jsonl"
RATE = 16_000
PAUSE = 0.5
"""Seconds between two sentences. Four at once made the service close the connection."""
WAITS = (3.0, 10.0)
"""Seconds before the second and the third try."""
STOP_AFTER = 3

Json = dict[str, Any]
Say = Callable[[str, str, Path], None]
"""(text, voice, file to write). Raises whatever went wrong."""


class SpeechError(Exception):
    """No sound was made. The message says why."""


def load_cases(path: Path = CASES) -> list[Json]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sound_name(case: Json) -> str:
    """The same as in hear_hearing_cases.py: both run without this project, so they share no module."""
    return f"{case['id']}-{hashlib.sha256(f'{case["voice"]}|{case["text"]}'.encode()).hexdigest()[:8]}.wav"


# ---------- the voices of Windows ----------

SPEAK = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$installed = @($speaker.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name })
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
foreach ($line in Get-Content -Encoding utf8 -LiteralPath $env:HEARING_JOBS) {
  $job = ConvertFrom-Json $line
  $voice = @(($job.voice + ' Desktop'), $job.voice) | Where-Object { $installed -contains $_ } | Select-Object -First 1
  if (-not $voice) { Write-Output ('this voice is not installed: ' + $job.voice); exit 3 }
  $speaker.SelectVoice($voice)
  $speaker.SetOutputToWaveFile($job.part, $format)
  $speaker.Speak($job.text)
  $speaker.SetOutputToNull()
  Move-Item -Force -LiteralPath $job.part -Destination $job.file
}
"""
"""Fixed code. The sentences reach it in a file, never on the command line."""


def speak_on_laptop(cases: Sequence[Json], folder: Path) -> None:
    """All sentences in one process. Raises SpeechError."""
    program = shutil.which("pwsh")
    if program is None:
        raise SpeechError("the laptop voices need Windows with PowerShell 7 (pwsh)")
    with tempfile.TemporaryDirectory() as temporary:
        jobs = Path(temporary) / "jobs.jsonl"
        rows = []
        for case in cases:
            file = folder / sound_name(case)
            job = {"voice": case["voice"], "text": case["text"], "part": f"{file}.part", "file": str(file)}
            rows.append(json.dumps(job) + "\n")
        jobs.write_text("".join(rows), encoding="utf-8")
        command = [program, "-NoProfile", "-NonInteractive", "-Command", SPEAK]
        done = subprocess.run(command, env={**os.environ, "HEARING_JOBS": str(jobs)}, check=False)
    if done.returncode:
        raise SpeechError(f"PowerShell stopped with code {done.returncode}")


# ---------- the voices of the online service ----------


def online_voice() -> Say:
    """Raises SpeechError when a package is missing."""
    try:
        import edge_tts
        import numpy as np
        from faster_whisper.audio import decode_audio
    except ImportError as e:
        raise SpeechError(
            f"the package {e.name} is missing: run this in the environment with edge-tts and faster-whisper"
        ) from e

    async def sound_of(text: str, voice: str) -> bytes:
        chunks = edge_tts.Communicate(text, voice, max_retries=0).stream()
        return b"".join([chunk["data"] async for chunk in chunks if chunk["type"] == "audio"])

    def say(text: str, voice: str, file: Path) -> None:
        samples = decode_audio(io.BytesIO(asyncio.run(sound_of(text, voice))), sampling_rate=RATE)
        if not len(samples):
            raise SpeechError("the service sent no sound")
        with wave.open(str(file), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())

    return say


def speak_online(cases: Sequence[Json], folder: Path, say: Say, sleep: Callable[[float], None] = time.sleep) -> None:
    """One sentence at a time. Raises SpeechError after `STOP_AFTER` sentences in a row that failed."""
    failed_in_a_row = 0
    for number, case in enumerate(cases, start=1):
        file = folder / sound_name(case)
        part = Path(f"{file}.part")
        for wait in (*WAITS, None):
            try:
                say(case["text"], case["voice"], part)
            except Exception as e:  # noqa: BLE001 - whatever the service or its package does is a failed try
                print(f"{case['id']}: {type(e).__name__}: {str(e)[:120]}", flush=True)
                if wait is not None:
                    sleep(wait)
                    continue
                failed_in_a_row += 1
            else:
                part.replace(file)
                failed_in_a_row = 0
            break
        if failed_in_a_row == STOP_AFTER:
            raise SpeechError(f"{STOP_AFTER} sentences in a row failed. Start the same command later to go on.")
        if number % 25 == 0:
            print(f"{number} of {len(cases)}", flush=True)
        sleep(PAUSE)


# ---------- the command ----------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Let the computer say the sentences of the hearing test.")
    parser.add_argument("folder", type=Path, help="where the WAV files go; outside this repository")
    parser.add_argument("--group", choices=("laptop", "indian", "all"), default="laptop")
    parser.add_argument("--limit", type=int, metavar="N", help="only the first N sentences of each group")
    options = parser.parse_args(argv)
    folder: Path = options.folder.resolve()
    if folder.is_relative_to(ROOT):
        parser.error("the folder must be outside this repository")
    if options.limit is not None and options.limit < 1:
        parser.error("--limit must be 1 or more")
    folder.mkdir(parents=True, exist_ok=True)
    cases = load_cases()
    missing = 0
    for group in ("laptop", "indian") if options.group == "all" else (options.group,):
        own = [case for case in cases if case["voice_group"] == group][: options.limit]
        left = [case for case in own if not (folder / sound_name(case)).exists()]
        print(f"{group}: {len(own)} sentences, {len(own) - len(left)} are there already", flush=True)
        try:
            if left and group == "laptop":
                speak_on_laptop(left, folder)
            elif left:
                say = online_voice()
                print(
                    f"{len(left)} made-up sentences now go to Microsoft's online voice service, one by one.", flush=True
                )
                speak_online(left, folder, say)
        except SpeechError as e:
            print(f"stopped: {e}", flush=True)
        without = sum(not (folder / sound_name(case)).exists() for case in own)
        print(f"{group}: {len(own) - without} of {len(own)} sentences have a sound file", flush=True)
        missing += without
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
