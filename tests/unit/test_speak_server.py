"""Speaking to the practice bot, the server's side (D-030): `POST /hear`, the helper process, the settings.

All sounds are made by a seeded generator and hold noise, no speech. No speech program runs here: a small script with
the same protocol stands in for it (fake_listener.py).
"""

from __future__ import annotations

import array
import contextlib
import hashlib
import io
import json
import random
import subprocess
import sys
import threading
import time
import types
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from practice_bot_sim import ScriptedModel, _running, call, served, turn_body

from vaa_reference_agent import hearing, listen_worker, page
from vaa_reference_agent import server as srv
from vaa_reference_agent.contract import MAX_TEXT
from vaa_reference_agent.hearing import MAX_SOUND, Hearing, check_sound
from vaa_reference_agent.llm import Answer, ConfigError, ModelError, OllamaModel
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

FAKE = Path(__file__).with_name("fake_listener.py")
# the Python behind the virtual environment: on Windows the one inside is a second process in front of it
PYTHON = str(getattr(sys, "_base_executable", sys.executable))
SECOND = 32_000
"""Bytes."""


# ---------- made-up sounds ----------


def part(name: bytes, data: bytes, length: int | None = None) -> bytes:
    size = len(data) if length is None else length
    return name + size.to_bytes(4, "little") + data + bytes(len(data) % 2)


def form(tag: int = 1, channels: int = 1, rate: int = 16_000, bits: int = 16, each: int = 0, second: int = 0) -> bytes:
    """A `fmt ` part. `each` and `second`: other than the right bytes per sample and per second."""
    each = each or channels * bits // 8
    numbers = ((tag, 2), (channels, 2), (rate, 4), (second or rate * each, 4), (each, 2), (bits, 2))
    return part(b"fmt ", b"".join(number.to_bytes(size, "little") for number, size in numbers))


def riff(*parts: bytes, lie: int = 0) -> bytes:
    body = b"WAVE" + b"".join(parts)
    return b"RIFF" + (len(body) + lie).to_bytes(4, "little") + body


def sound(start: bytes = b"", seconds: float = 0.2) -> bytes:
    """A good one that begins with these samples."""
    return riff(form(), part(b"data", start + bytes(int(seconds * 16_000) * 2 - len(start))))


class Body(NamedTuple):
    kind: str
    data: bytes
    status: int


def make_bodies(seed: int = 30) -> list[Body]:
    rng = random.Random(seed)
    made: list[Body] = []

    def noise(longest: float = 1.0) -> bytes:
        return rng.randbytes(2 * rng.randint(3200, int(longest * 16_000)))

    def extra() -> bytes:
        inner = rng.choice([rng.randbytes(rng.randrange(90)), b"INFO" + form(2, 2) + part(b"data", rng.randbytes(9))])
        return part(rng.choice([b"LIST", b"fact", b"bext", b"data"[::-1], b"junk"]), inner)

    def add(kind: str, data: bytes, status: int = 422) -> None:
        made.append(Body(kind, data, 413 if len(data) > MAX_SOUND else status))

    for _ in range(300):
        add("plain", riff(form(), part(b"data", noise())), 200)
    for _ in range(150):
        before, after = ([extra() for _ in range(rng.randrange(4))] for _ in range(2))
        add("extra parts", riff(*before[:1], form(), *before[1:], part(b"data", noise()), *after), 200)
    for _ in range(40):
        longer = form()[:4] + (18).to_bytes(4, "little") + form()[8:] + bytes(2)
        add("longer format part", riff(longer, part(b"data", noise())), 200)
    for length in (
        *range(6400, 6440, 2),
        *range(960_000, 959_960, -2),
        *(rng.randrange(2, 30) * SECOND for _ in "abcde"),
    ):
        add("shortest and longest", riff(form(), part(b"data", rng.randbytes(length))), 200)

    for _ in range(40):
        add("rate", riff(form(rate=rng.choice([8000, 11_025, 15_999, 22_050, 44_100, 48_000])), part(b"data", noise())))
        add("channels", riff(form(channels=rng.choice([0, 2, 3, 6])), part(b"data", noise())))
        add("bits", riff(form(bits=rng.choice([8, 12, 24, 32])), part(b"data", noise())))
        add("no PCM", riff(form(rng.choice([0, 2, 3, 6, 7, 85, 0xFFFE])), part(b"data", noise())))
        add(
            "numbers do not fit",
            riff(form(**{rng.choice(["each", "second"]): rng.randint(3, 999)}), part(b"data", noise())),
        )
        odd = rng.choice([rng.randbytes(2), rng.randbytes(24), b""])
        strange = part(b"fmt ", form()[8:] + odd) if odd else part(b"fmt ", form()[8:22])
        add("format part with another length", riff(strange, part(b"data", noise())))
        add("total length lies", riff(form(), part(b"data", noise()), lie=rng.choice([-4, -1, 1, 2, 9, 2**31])))
        data = noise()
        add("sound length lies", riff(form(), part(b"data", data, len(data) + rng.choice([2, 8, 400, 2**31]))))
        add("sound length lies", riff(form(), part(b"data", data, len(data) - rng.randrange(2, 500, 2))))
        add(
            "extra part lies",
            riff(form(), part(b"LIST", rng.randbytes(20), rng.choice([10**6, 2**32 - 1])), part(b"data", data)),
        )
        whole = riff(form(), part(b"data", noise()))
        add("cut off", whole[: rng.randrange(60, len(whole))])
        cut = whole[8 : rng.randrange(60, len(whole))]
        add("cut off, total length fits", b"RIFF" + len(cut).to_bytes(4, "little") + cut)
        add("more after the end", whole + rng.randbytes(rng.randint(1, 50)))
        add("order", riff(part(b"data", noise()), form()))
        add("no sound", riff(form(), *(extra() for _ in range(rng.randint(1, 3)))) + b"")
        add("no format", riff(part(b"data", noise())))
        twice = (
            [form(), form(), part(b"data", noise())] if rng.random() < 0.5 else [form(), *[part(b"data", noise())] * 2]
        )
        add("twice", riff(*twice))
        add("too short", riff(form(), part(b"data", rng.randbytes(2 * rng.randrange(3200)))))
        add("odd", riff(form(), part(b"data", rng.randbytes(2 * rng.randint(3200, 9000) + 1))))
        add("no WAV", rng.randbytes(rng.randint(1, 20_000)))
        add("no WAV", rng.choice([b"RIFX", b"riff", b"OggS", b"\x1aE\xdf\xa3", b"ID3\x03"]) + whole[4:])
        add("no WAV", whole[:8] + rng.choice([b"AVI ", b"wave", b"WEBP"]) + whole[12:])
    for _ in range(12):
        add("too long", riff(form(), part(b"data", rng.randbytes(960_000 + 2 * rng.randint(1, 1500)))))
        add("too large", riff(form(), part(b"data", rng.randbytes(MAX_SOUND + 2 * rng.randint(0, 9000)))))
    add("no WAV", b"")
    add("no WAV", json.dumps(turn_body("hi")).encode())
    return made


# ---------- a server that hears ----------


def helper(folder: Path, timeout: float = 20, start_timeout: float = 20) -> Hearing:
    return Hearing(PYTHON, folder, timeout, start_timeout, FAKE)


@contextlib.contextmanager
def hearing_server(ears: Hearing, *steps: Any) -> Iterator[int]:
    server = srv.make_server("127.0.0.1", 0, LLMAgent(ScriptedModel(*steps)), ears)
    with _running(server):
        yield int(server.server_address[1])


def hear(port: int, data: bytes, **headers: str) -> tuple[int, dict[str, Any]]:
    named = {name.replace("_", "-"): value for name, value in headers.items()}
    sent = {"Content-Type": "audio/wav", "Origin": f"http://127.0.0.1:{port}", **named}
    status, _, raw = call(port, "POST", "/hear", data, sent)
    answer: dict[str, Any] = json.loads(raw)
    return status, answer


def test_every_sound_gets_its_answer_and_only_good_ones_reach_the_helper(tmp_path: Path):
    bodies = make_bodies()
    assert len({body.data for body in bodies}) == len(bodies) >= 1000
    good = 0
    seen: set[str] = set()
    with hearing_server(helper(tmp_path)) as port:
        for body in bodies:
            status, answer = hear(port, body.data)
            assert status == body.status, (body.kind, len(body.data), answer)
            if status == 200:
                good += 1
                process, count, digest = answer["text"].split()
                seen.add(process)
                assert (int(count), digest) == (good, hashlib.sha256(body.data).hexdigest()), body.kind
            else:
                assert set(answer) == {"error"} and len(answer["error"]) < 80
    assert good == sum(body.status == 200 for body in bodies) > 500 and len(seen) == 1
    assert {body.status for body in bodies} == {200, 413, 422}


def test_good_sounds_can_be_read_by_the_wave_module_of_the_helper():
    for body in make_bodies():
        if body.status == 200:
            with wave.open(io.BytesIO(body.data), "rb") as file:
                assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (16_000, 1, 2)
                assert len(file.readframes(file.getnframes())) == 2 * file.getnframes() >= 6400


def test_only_the_page_itself_may_send_sound(tmp_path: Path):
    with hearing_server(helper(tmp_path)) as port:
        for origin in ("http://evil.example", "null", "", f"http://localhost:{port}", "http://127.0.0.1"):
            assert hear(port, sound(), Origin=origin)[0] == 403, origin
        status, _, _ = call(port, "POST", "/hear", sound(), {"Content-Type": "audio/wav"})
        assert status == 403  # no Origin at all: not our page
        assert hear(port, sound(), Host="evil.example", Origin="http://evil.example")[0] == 403
        for kind in ("application/json", "audio/webm", "text/plain", "", "multipart/form-data"):
            assert hear(port, sound(), Content_Type=kind)[0] == 415, kind
        for method in ("GET", "PUT", "OPTIONS"):
            status, headers, _ = call(port, method, "/hear")
            assert (status, headers["allow"]) == (405, "POST")
        assert hear(port, sound())[1]["text"].split()[1] == "1"  # nothing above reached the helper
        # the other routes keep their own, smaller limit
        assert call(port, "POST", "/turn", b"x" * (srv.MAX_BODY + 1))[0] == 413


def test_what_was_heard_is_tidy_and_not_longer_than_a_message(tmp_path: Path):
    with hearing_server(helper(tmp_path)) as port:
        status, answer = hear(port, sound(b"MANY"))
        assert status == 200 and len(answer["text"]) in (MAX_TEXT, MAX_TEXT - 1)
        assert answer["text"].startswith("many words many words")
        assert hear(port, sound(b"NONE")) == (200, {"text": ""})
        assert hear(port, sound(b"ODD!")) == (200, {"text": "odd ? text"})


def test_sound_and_text_are_not_logged_and_the_helper_gets_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("AGENT_LOG", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "made-up-key")
    with hearing_server(helper(tmp_path)) as port:
        text = hear(port, sound(b"hear me"))[1]["text"]
        assert hear(port, sound(b"KEY?"))[1] == {"text": "None"}
        assert hear(port, sound(b"DIE!"))[0] == 503
    logged = "".join(capfd.readouterr())
    assert logged.count("POST /hear") == 3
    assert text not in logged and "hear me" not in logged and "Traceback" not in logged
    assert list(tmp_path.iterdir()) == []


# ---------- a helper that fails ----------


@pytest.mark.parametrize("word", ["DIE!", "JUNK", "LIST", "NULL", "LONG", "DEEP", "HALF", "DUMB", "LATE"])
def test_a_broken_helper_gives_a_plain_answer_and_the_next_try_starts_a_new_one(word: str, tmp_path: Path):
    with hearing_server(helper(tmp_path)) as port:
        before = hear(port, sound())[1]["text"].split()
        assert hear(port, sound(word.encode())) == (
            503,
            {"error": "speech_not_running", "message": "The speech program is not running."},
        )
        after = hear(port, sound())[1]["text"].split()
    assert (before[1], after[1]) == ("1", "1") and before[0] != after[0]


@pytest.mark.parametrize("word", ["TWO!", "MORE", "PART", "LINE"])
def test_a_helper_that_writes_too_much_never_gives_an_old_text_for_a_new_recording(word: str, tmp_path: Path):
    first, *others = (sound(start) for start in (word.encode(), b"second", b"third", b"fourth"))
    with hearing_server(helper(tmp_path)) as port:
        old = hear(port, first)[1]["text"].split()
        assert old[2] == hashlib.sha256(first).hexdigest()
        assert hear(port, others[0])[1]["error"] == "speech_not_running"
        after = [hear(port, data)[1]["text"].split() for data in others[1:]]
    assert [digest for _, _, digest in after] == [hashlib.sha256(data).hexdigest() for data in others[1:]]
    assert [count for _, count, _ in after] == ["1", "2"] and old[0] != after[0][0] == after[1][0]


def test_a_helper_that_hangs_is_stopped(tmp_path: Path):
    with hearing_server(helper(tmp_path, timeout=1)) as port:
        before = hear(port, sound())[1]["text"].split()
        start = time.monotonic()
        status, answer = hear(port, sound(b"HANG"))
        assert (status, answer["error"]) == (504, "speech_timeout") and 0.9 < time.monotonic() - start < 8
        assert "too long" in answer["message"]
        assert hear(port, sound())[1]["text"].split()[0] != before[0]


@pytest.mark.parametrize(("name", "status"), [("no start", 503), ("slow start", 504), ("chatty start", 503)])
def test_a_helper_that_does_not_start(name: str, status: int, tmp_path: Path):
    (tmp_path / name).touch()
    limit = 1 if status == 504 else 20
    with hearing_server(helper(tmp_path, start_timeout=limit)) as port:
        assert hear(port, sound())[0] == status
    ears = helper(tmp_path)
    (tmp_path / name).unlink()
    assert ears.write_down(sound()).split()[1] == "1"
    ears.close()


def test_a_python_that_is_gone(tmp_path: Path):
    ears = Hearing(tmp_path / "python", tmp_path)
    with pytest.raises(ModelError, match="not running"):
        ears.write_down(sound())


def _thread(run: Any) -> tuple[threading.Thread, list[Any]]:
    out: list[Any] = []
    thread = threading.Thread(target=lambda: out.append(run()), daemon=True)
    thread.start()
    return thread, out


def test_several_at_once_are_heard_one_after_the_other(tmp_path: Path):
    sounds = [sound(f"sound {i}!".encode()) for i in range(12)]
    with hearing_server(helper(tmp_path)) as port:
        threads = [_thread(lambda data=data: hear(port, data)) for data in sounds]
        for thread, _ in threads:
            thread.join(20)
    texts = [out[0][1]["text"].split() for _, out in threads]
    assert [digest for _, _, digest in texts] == [hashlib.sha256(data).hexdigest() for data in sounds]
    assert sorted(int(count) for _, count, _ in texts) == list(range(1, 13))
    assert len({process for process, _, _ in texts}) == 1


def test_who_waits_too_long_for_the_others_gets_an_answer(tmp_path: Path):
    ears = helper(tmp_path, timeout=0.2, start_timeout=0.2)
    with ears._turn, pytest.raises(ModelError) as caught:
        ears.write_down(sound())
    assert caught.value.status == 504


def test_stopping_the_server_ends_a_busy_helper_for_good(tmp_path: Path):
    ears = helper(tmp_path)
    with hearing_server(ears) as port:
        assert hear(port, sound())[0] == 200
        process = ears._process
        thread, out = _thread(lambda: hear(port, sound(b"HANG")))
        time.sleep(0.3)
        start = time.monotonic()
    assert time.monotonic() - start < 5
    thread.join(5)
    assert out and out[0][0] == 503
    assert process is not None and process.poll() is not None
    with pytest.raises(ModelError):
        ears.write_down(sound())
    assert ears._process is None


def test_the_helper_ends_when_the_server_is_killed(tmp_path: Path):
    code = (
        "import os, sys; sys.path[:0] = sys.argv[3:]\n"
        "from pathlib import Path\n"
        "from vaa_reference_agent.hearing import Hearing\n"
        "ears = Hearing(sys.executable, sys.argv[1], worker=Path(sys.argv[2]))\n"
        "print(ears.write_down(bytes(6444)), flush=True)\n"
        "os._exit(9)"  # nothing is tidied up, as when it is killed
    )
    done = subprocess.run([PYTHON, "-c", code, str(tmp_path), str(FAKE), *sys.path], capture_output=True, timeout=60)
    assert done.returncode == 9 and len(done.stdout.split()) == 3, done.stderr
    until = time.monotonic() + 20
    while not (tmp_path / "ended").exists():
        assert time.monotonic() < until
        time.sleep(0.05)


# ---------- the real helper's own code, without a model ----------


def test_the_worker_answers_until_its_input_ends():
    sounds = [sound(), sound(b"ab"), sound(b"cd", 1)]
    sent = b"".join(
        n.to_bytes(4, "big") + len(data).to_bytes(4, "big") + data
        for n, data in zip((7, 9, 2**32 - 1), sounds, strict=True)
    )
    for rest in (b"", b"\0\0\0\1\0\0", bytes(7) + b"ccut off"):
        heard: list[bytes] = []

        def listen(data: bytes, heard: list[bytes] = heard) -> str:
            heard.append(data)
            return f"नमस्ते\n{len(heard)}"

        out = io.BytesIO()
        listen_worker.serve(listen, io.BytesIO(sent + rest), out)
        lines = out.getvalue().split(b"\n")
        assert heard == sounds and lines.pop() == b""
        want = [{"ready": True}, *({"number": n, "text": f"नमस्ते\n{i}"} for i, n in ((1, 7), (2, 9), (3, 2**32 - 1)))]
        assert [json.loads(line) for line in lines] == want


def test_the_worker_loads_the_model_from_its_folder_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    made: list[Any] = []

    class Samples(list[float]):
        """As much of numpy as the helper uses: numpy is no package of this project."""

        def astype(self, kind: str) -> Samples:
            return self

        def __truediv__(self, by: int) -> Samples:
            return Samples(value / by for value in self)

        def max(self, initial: float) -> float:
            return max([initial, *self])

    numpy = types.SimpleNamespace(
        int16="h",
        float32="f",
        frombuffer=lambda data, kind: Samples(array.array(kind, data)),
        abs=lambda samples: Samples(map(abs, samples)),
    )

    class Model:
        def __init__(self, *args: Any, **settings: Any) -> None:
            made.append((args, settings))

        def transcribe(self, samples: Any, **settings: Any) -> Any:
            made.append((samples, settings))
            return iter([types.SimpleNamespace(text=" Hello"), types.SimpleNamespace(text=" there. ")]), None

    monkeypatch.setitem(sys.modules, "numpy", numpy)
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    listen = listen_worker.load_model(tmp_path)
    assert listen(sound((16_384).to_bytes(2, "little"))) == "Hello there."
    for loudest, seconds, heard in (
        (-32, 30, False),  # silence: the model would write "you"
        (-33, 1, True),
        (-33, 0.99, False),  # a short quiet noise: the same
        (327, 0.2, False),
        (-328, 0.2, True),
    ):
        text = listen(sound(loudest.to_bytes(2, "little", signed=True), seconds))
        assert text == ("Hello there." if heard else ""), (loudest, seconds)
    settings = {"device": "cpu", "compute_type": "int8", "cpu_threads": 4, "local_files_only": True}
    assert made[0] == ((str(tmp_path),), settings) and len(made) == 4
    samples, options = made[1]
    assert len(samples) == 3200 and samples[0] == 0.5
    assert options == {
        "language": "en",
        "beam_size": 5,
        "condition_on_previous_text": False,
        "without_timestamps": True,
    }


# ---------- the settings ----------


def model_folder(tmp_path: Path, leave_out: str = "") -> Path:
    folder = tmp_path / "model"
    folder.mkdir()
    for name in ("model.bin", "config.json", "tokenizer.json"):
        if name != leave_out:
            (folder / name).touch()
    return folder


def _start(monkeypatch: pytest.MonkeyPatch, *argv: str, **env: str) -> Hearing | None:
    """Runs main() with a server that does not start. Returns the helper it would have used."""
    made: list[Hearing | None] = []

    class Stopped:
        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            pass

    def make(host: str, port: int, agent: LLMAgent | None = None, ears: Hearing | None = None) -> Any:
        made.append(ears)
        return Stopped()

    for name in ("MODEL", "HOST", "PORT", "CHECK_FIRST", "SPEECH_PYTHON", "SPEECH_MODEL", "TURN_TIMEOUT"):
        monkeypatch.delenv(f"AGENT_{name}", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(srv, "make_server", make)
    srv.main(argv)
    return made[0]


def test_speaking_is_turned_on_by_options_or_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(hearing, "has_speech_package", lambda python: True)
    folder = str(model_folder(tmp_path))
    options = ("--speech-python", sys.executable, "--speech-model", folder)
    env = {"AGENT_SPEECH_PYTHON": sys.executable, "AGENT_SPEECH_MODEL": folder}
    other = {"AGENT_SPEECH_PYTHON": "nowhere", "AGENT_SPEECH_MODEL": "nowhere"}
    runs: list[tuple[tuple[str, ...], dict[str, str]]] = [(options, {}), ((), env), (options, other)]
    for argv, variables in runs:
        ears = _start(monkeypatch, "--model", "m", *argv, **variables)
        assert ears is not None and ears._process is None  # started at the first recording
        assert ears._command == [sys.executable, "-I", str(hearing.WORKER), folder]
        assert "(you can speak to it) listening on http://127.0.0.1:8080" in capsys.readouterr().out
    assert _start(monkeypatch, "--model", "m", AGENT_SPEECH_PYTHON=" ", AGENT_SPEECH_MODEL="") is None


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"AGENT_SPEECH_MODEL": ""}, "give both"),
        ({"AGENT_SPEECH_PYTHON": ""}, "give both"),
        ({"AGENT_SPEECH_PYTHON": "no such file"}, "must be the python file"),
        ({"AGENT_SPEECH_PYTHON": "."}, "must be the python file"),
        ({"AGENT_SPEECH_PYTHON": __file__}, "does not start"),
        ({}, "no faster-whisper"),  # the Python of these tests
        ({"AGENT_SPEECH_MODEL": "no such folder"}, "has no model.bin"),
        ({"leave out": "tokenizer.json"}, "has no tokenizer.json"),
        ({"AGENT_MODEL": ""}, "needs a language model"),
        ({"AGENT_HOST": "0.0.0.0"}, "only on this computer"),
        ({"AGENT_HOST": ""}, "only on this computer"),
        ({"AGENT_HOST": "192.168.1.4"}, "only on this computer"),
    ],
)
def test_bad_settings_stop_the_start(
    change: dict[str, str],
    words: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    folder = model_folder(tmp_path, change.pop("leave out", ""))
    env = {"AGENT_MODEL": "m", "AGENT_SPEECH_PYTHON": sys.executable, "AGENT_SPEECH_MODEL": str(folder), **change}
    with pytest.raises(SystemExit) as caught:
        _start(monkeypatch, **env)
    err = " ".join(capsys.readouterr().err.split())
    assert caught.value.code == 2 and words in err and "Traceback" not in err


def test_the_server_itself_refuses_the_stub_and_open_addresses(tmp_path: Path):
    for host, agent in (("127.0.0.1", None), ("0.0.0.0", LLMAgent(ScriptedModel()))):
        with pytest.raises(ConfigError):
            srv.make_server(host, 0, agent, helper(tmp_path))


def test_help_names_the_settings():
    done = subprocess.run(
        [sys.executable, "-m", "vaa_reference_agent", "--help"], capture_output=True, text=True, timeout=60
    )
    for words in ("--speech-python", "--speech-model", "AGENT_SPEECH_PYTHON", "AGENT_SPEECH_MODEL"):
        assert words in done.stdout


# ---------- turned off: everything as before ----------

BEFORE = {
    "4582cc6323154c5d05cb682fdbbabf2593bcae2681d463f5dc51c7fb7ce6388d": lambda: page.chat_page("fake:1b", ME, 90),
    "e4dc0a1a585833f51e5dfb4c6b8bdd1b9089772319d9c19048cc8ee73f9b8da7": lambda: page.chat_page(
        "fake:1b", ME, 90, False
    ),
    "1154d1e34af2c152ebfa0fb6826ee2e17cb2317ebad2fe09e6947193d1f0fda8": lambda: page.google_chat_page(
        "gemini-x", ME, 90
    ),
    "1764190284b4bf0c7a0e08d5fdb816439a5ad713fd2e836c58df7800f5140faf": page.stub_page,
    "3386692a9798448e37e5ec05ab0940bed53e2898ae1ead2f25a70e67c985d1fe": lambda: page.CONTENT_SECURITY_POLICY,
}
"""SHA-256 of the pages and of the security policy before speaking was added. Changes on purpose: update them."""
ME = "Arjun Mehta"


def test_without_speech_the_pages_are_the_same_to_the_byte():
    for digest, text in BEFORE.items():
        assert hashlib.sha256(text().encode()).hexdigest() == digest


@pytest.mark.parametrize("llm", [False, True])
def test_without_speech_the_server_is_as_before(llm: bool):
    with served(LLMAgent(ScriptedModel(Answer("Hello."))) if llm else None) as port:
        status, headers, raw = call(port, "GET", "/")
        assert status == 200 and raw.decode() == (page.chat_page("fake:1b", ME, 90) if llm else page.stub_page())
        assert headers["content-security-policy"] == page.CONTENT_SECURITY_POLICY
        names = "server date content-type content-length content-security-policy x-content-type-options"
        assert list(headers) == [*names.split(), "referrer-policy", "cache-control"]
        health = {"status": "ok", "agent": "stub"}
        if llm:
            health = {"status": "ok", "agent": "llm", "model": "fake:1b", "instructions": "check-first"}
        assert json.loads(call(port, "GET", "/healthz")[2]) == health
        for method in ("GET", "POST", "PUT"):
            status, _, raw = call(port, method, "/hear", sound(), {"Content-Type": "audio/wav"})
            assert (status, raw) == (404, b'{"error": "not found"}')


@pytest.mark.parametrize("talk", [False, True])
def test_the_page_says_when_the_model_runs_on_another_computer(talk: bool, tmp_path: Path):
    def shown(url: str) -> str:
        ears = helper(tmp_path) if talk else None
        server = srv.make_server("127.0.0.1", 0, LLMAgent(OllamaModel("fake:1b", url)), ears)
        with _running(server):
            shown_page: bytes = call(int(server.server_address[1]), "GET", "/")[2]
            return shown_page.decode()

    here = page.chat_page("fake:1b", ME, 90, speak=talk)
    for url in (
        "http://localhost:11434",
        "http://127.0.0.1",
        "http://127.0.0.9:80/x",
        "http://[::1]:1",
        "https://LOCALHOST",
    ):
        assert shown(url) == here, url
    assert ("Your voice stays on this computer." in here) == talk
    for url, host in {
        "https://Models.example": "models.example",
        "https://models.example:8443/ollama/": "models.example",
        "https://192.168.1.4": "192.168.1.4",
        "https://[2001:db8::1]:1": "2001:db8::1",
        "https://localhost.example": "localhost.example",
        "https://a&b<i>.example": "a&amp;b&lt;i&gt;.example",
    }.items():
        html = shown(url)
        about = f"Real AI on another computer ({host}): fake:1b. Fictional customer and loan. "
        voice = "Your voice stays on this computer. The text you send goes to that computer. This version"
        assert about + (voice if talk else "What you type is sent to that computer. This version") in html
        before, _, after = here.partition("Real AI on this laptop: fake:1b. Fictional customer and loan.")
        assert html.startswith(before + about) and html.endswith(after[after.index(" This version") :])


def test_without_speech_the_start_line_is_as_before(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    assert _start(monkeypatch) is None
    assert capsys.readouterr().out == "vaa reference agent STUB listening on http://127.0.0.1:8080\n"
    assert _start(monkeypatch, "--model", "m", "--no-check-first") is None
    assert capsys.readouterr().out == "vaa reference agent with m listening on http://127.0.0.1:8080\n"


def test_with_speech_the_other_routes_are_as_before(tmp_path: Path):
    with hearing_server(helper(tmp_path), Answer("Hello.")) as port:
        health = {"status": "ok", "agent": "llm", "model": "fake:1b", "instructions": "check-first"}
        assert json.loads(call(port, "GET", "/healthz")[2]) == health
        assert json.loads(call(port, "POST", "/turn", turn_body("hi"))[2])["agent_utterance"] == "Hello."
        assert call(port, "POST", "/reset", {"conversation_id": "c1"})[0] == 200
    check_sound(sound())
