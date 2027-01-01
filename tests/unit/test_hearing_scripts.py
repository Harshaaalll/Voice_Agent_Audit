"""Speaking, hearing and reporting (D-030, part 1), with a made-up voice and a made-up speech program: no sound package,
no network, nothing is spoken."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from scripts import hear_hearing_cases as ears
from scripts import report_hearing as report
from scripts import speak_hearing_cases as mouth

pytestmark = pytest.mark.unit

ALL = ears.load_cases()
FEW = ALL[:12]
SETTINGS: dict[str, Any] = {"tool": "made-up", "model": "none", "beam_size": 5}


@pytest.fixture(autouse=True)
def few_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    for script in (mouth, ears, report):
        monkeypatch.setattr(script, "load_cases", lambda: [dict(case) for case in FEW])


def test_the_three_scripts_agree():
    assert mouth.CASES == ears.CASES == report.CASES
    assert [mouth.sound_name(case) for case in ALL] == [ears.sound_name(case) for case in ALL]
    assert len({ears.sound_name(case) for case in ALL}) == len(ALL)
    assert tuple(report.SOUNDS) == ears.SOUNDS and ears.RATE == mouth.RATE
    other = {**ALL[0], "text": "Another sentence."}
    assert ears.sound_name(other) != ears.sound_name(ALL[0])
    assert ears.sound_name({**ALL[0], "voice": "another"}) != ears.sound_name(ALL[0])


@pytest.mark.parametrize("script", [mouth, ears])
def test_audio_packages_are_imported_only_when_needed(script: Any):
    top = ast.parse(Path(script.__file__).read_text(encoding="utf-8")).body
    names = {alias.name for node in top if isinstance(node, ast.Import) for alias in node.names}
    names |= {str(node.module) for node in top if isinstance(node, ast.ImportFrom)}
    assert not {name.split(".")[0] for name in names} & {"faster_whisper", "edge_tts", "numpy", "av", "aiohttp", "vaa"}


# ---------- speaking ----------


class Voice:
    """Fails as often as told, and leaves half a file when it does."""

    def __init__(self, fails: dict[str, int] | None = None) -> None:
        self.fails = dict(fails or {})
        self.asked: list[str] = []

    def __call__(self, text: str, voice: str, file: Path) -> None:
        self.asked.append(text)
        file.write_bytes(b"half")
        if self.fails.get(text, 0):
            self.fails[text] -= 1
            raise mouth.SpeechError("the connection was closed")
        file.write_bytes(f"{voice}: {text}".encode())


def test_three_tries_with_a_growing_wait(tmp_path: Path):
    waits: list[float] = []
    voice = Voice({FEW[0]["text"]: 2, FEW[1]["text"]: 3})
    mouth.speak_online(FEW[:3], tmp_path, voice, waits.append)
    assert [voice.asked.count(case["text"]) for case in FEW[:3]] == [3, 3, 1]
    assert waits == [*mouth.WAITS, mouth.PAUSE, *mouth.WAITS, mouth.PAUSE, mouth.PAUSE]
    assert 0 < mouth.WAITS[0] < mouth.WAITS[1]
    names = [mouth.sound_name(case) for case in FEW]
    assert (tmp_path / names[0]).read_bytes() == f"{FEW[0]['voice']}: {FEW[0]['text']}".encode()
    assert not (tmp_path / names[1]).exists() and (tmp_path / names[2]).exists()


def test_it_stops_when_three_in_a_row_fail(tmp_path: Path):
    voice = Voice({case["text"]: 9 for case in (*FEW[:2], *FEW[3:])})
    with pytest.raises(mouth.SpeechError, match="3 sentences in a row failed"):
        mouth.speak_online(FEW, tmp_path, voice, lambda _: None)
    assert len(set(voice.asked)) == 6
    assert [file.name for file in tmp_path.glob("*.wav")] == [mouth.sound_name(FEW[2])]


def test_an_unexpected_error_is_a_failed_try(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    def odd(text: str, voice: str, file: Path) -> None:
        raise ValueError("odd answer")

    with pytest.raises(mouth.SpeechError, match="3 sentences in a row"):
        mouth.speak_online(FEW, tmp_path, odd, lambda _: None)
    assert capsys.readouterr().out.count("ValueError: odd answer") == 9


def test_the_online_service_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    voice = Voice()
    spoken: list[str] = []

    def laptop(cases: list[dict[str, Any]], folder: Path) -> None:
        for case in cases:
            spoken.append(case["text"])
            (folder / mouth.sound_name(case)).write_bytes(b"sound")

    monkeypatch.setattr(mouth, "online_voice", lambda: voice)
    monkeypatch.setattr(mouth, "speak_on_laptop", laptop)
    monkeypatch.setattr(mouth, "PAUSE", 0)
    groups = {group: [case["text"] for case in FEW if case["voice_group"] == group] for group in ("laptop", "indian")}
    assert mouth.main([str(tmp_path), "--limit", "2"]) == 0
    assert spoken == groups["laptop"][:2] and not voice.asked
    assert "Microsoft" not in capsys.readouterr().out
    assert mouth.main([str(tmp_path), "--group", "all"]) == 0
    assert spoken == groups["laptop"] and voice.asked == groups["indian"]
    assert "go to Microsoft's online voice service" in capsys.readouterr().out
    assert mouth.main([str(tmp_path), "--group", "all"]) == 0  # nothing is spoken twice
    assert spoken == groups["laptop"] and voice.asked == groups["indian"]
    assert "Microsoft" not in capsys.readouterr().out


def test_missing_sounds_are_said(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def no_package() -> mouth.Say:
        raise mouth.SpeechError("the package edge_tts is missing")

    monkeypatch.setattr(mouth, "online_voice", no_package)
    assert mouth.main([str(tmp_path), "--group", "indian"]) == 1
    out = capsys.readouterr().out
    assert "stopped: the package edge_tts is missing" in out and "indian: 0 of" in out


@pytest.mark.parametrize("argv", [[str(mouth.ROOT / "sound")], ["OUT", "--limit", "0"], ["OUT", "--group", "x"], []])
def test_speak_refuses(argv: list[str], tmp_path: Path):
    with pytest.raises(SystemExit) as stop:
        mouth.main([str(tmp_path) if word == "OUT" else word for word in argv])
    assert stop.value.code == 2 and not (mouth.ROOT / "sound").exists()


def test_powershell_gets_the_sentences_in_a_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    seen: dict[str, Any] = {}

    def run(command: list[str], *, env: dict[str, str], check: bool) -> subprocess.CompletedProcess[str]:
        seen["command"] = command
        seen["jobs"] = [json.loads(line) for line in Path(env["HEARING_JOBS"]).read_text("utf-8").splitlines()]
        return subprocess.CompletedProcess(command, seen.get("code", 0))

    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", run)
    mouth.speak_on_laptop(FEW, tmp_path)
    assert [(job["text"], job["voice"]) for job in seen["jobs"]] == [(case["text"], case["voice"]) for case in FEW]
    assert all(job["part"] == job["file"] + ".part" for job in seen["jobs"])
    assert not any(case["text"] in word for word in seen["command"] for case in FEW)
    seen["code"] = 3
    with pytest.raises(mouth.SpeechError, match="code 3"):
        mouth.speak_on_laptop(FEW, tmp_path)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(mouth.SpeechError, match="PowerShell 7"):
        mouth.speak_on_laptop(FEW, tmp_path)


# ---------- hearing ----------


class Ears:
    """A made-up speech program: it hears "<file name>", and "phone <file name>" for the phone sound."""

    def __init__(self) -> None:
        self.settings: dict[str, Any] = dict(SETTINGS)
        self.heard: list[str] = []
        self.stop_after = -1

    def load(self, folder: Path, threads: int) -> tuple[Callable[[Any], str], dict[str, Any]]:
        return self.listen, dict(self.settings)

    def listen(self, samples: Any) -> str:
        if len(self.heard) == self.stop_after:
            raise KeyboardInterrupt
        self.heard.append(samples)
        return str(samples)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Ears:
    ear = Ears()
    monkeypatch.setattr(ears, "load_model", ear.load)
    monkeypatch.setattr(ears, "read_wav", lambda path: path.name)
    monkeypatch.setattr(ears, "phone", lambda samples, case_id: f"phone {samples}")
    return ear


@pytest.fixture
def sounds(tmp_path: Path) -> Path:
    folder = tmp_path / "wav"
    folder.mkdir()
    for case in FEW:
        (folder / ears.sound_name(case)).write_bytes(b"")
    return folder


def hear(sounds: Path, *more: str) -> int:
    return ears.main([str(sounds), str(sounds.parent / "out.jsonl"), "--model", "m", *more])


def rows_of(file: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


WANT = {(case["id"], sound) for case in FEW for sound in ears.SOUNDS}


def keys(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    assert len({(row["id"], row["sound"]) for row in rows}) == len(rows)
    return {(row["id"], row["sound"]) for row in rows}


def test_a_stopped_run_goes_on(fake: Ears, sounds: Path):
    out = sounds.parent / "out.jsonl"
    assert hear(sounds, "--limit", "2") == 0 and len(rows_of(out)) == 4
    fake.stop_after = 9
    assert hear(sounds) == 1 and len(rows_of(out)) == 9
    fake.stop_after = -1
    assert hear(sounds) == 0
    rows = rows_of(out)
    assert keys(rows) == WANT and len(fake.heard) == len(WANT)
    names = {case["id"]: ears.sound_name(case) for case in FEW}
    assert all(row["heard"] == ("phone " if row["sound"] == "phone" else "") + names[row["id"]] for row in rows)
    assert set(rows[0]) == {"id", "sound", "heard", "seconds", "text_sha256", "threads", "settings"}
    before = out.read_bytes()
    assert hear(sounds) == 0 and out.read_bytes() == before


@pytest.mark.parametrize("cut", [1, 2, 30, 200])
def test_a_cut_last_line_is_heard_again(fake: Ears, sounds: Path, cut: int):
    out = sounds.parent / "out.jsonl"
    hear(sounds, "--limit", "4")
    out.write_bytes(out.read_bytes()[:-cut])
    assert hear(sounds) == 0
    assert keys(rows_of(out)) == WANT and len(fake.heard) == len(WANT) + 1


def test_two_parts(fake: Ears, sounds: Path):
    assert hear(sounds, "--part", "1/2") == hear(sounds, "--part", "2/2") == 0
    one, two = (rows_of(sounds.parent / f"out-part{number}of2.jsonl") for number in (1, 2))
    assert keys(one) | keys(two) == WANT and not keys(one) & keys(two)
    assert not (sounds.parent / "out.jsonl").exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda row: {**row, "settings": {**row["settings"], "beam_size": 1}}, "other settings"),
        (lambda row: {**row, "text_sha256": "0" * 64}, "other sentences"),
        (lambda row: {**row, "id": "h9999"}, "other sentences"),
        (lambda row: {**row, "sound": "radio"}, "other sentences"),
        (lambda row: [row], "no row"),
        (lambda row: {**row, "id": [row["id"]]}, "no row"),
        (lambda row: {**row, "sound": {"clear": 1}}, "no row"),
        (lambda row: {**row, "id": None}, "no row"),
        (lambda row: {"id": row["id"]}, "no row"),
    ],
)
def test_it_does_not_go_on_in_another_file(
    fake: Ears, sounds: Path, change: Callable[[Any], Any], message: str, capsys: pytest.CaptureFixture[str]
):
    out = sounds.parent / "out.jsonl"
    hear(sounds, "--limit", "2")
    rows = rows_of(out)
    rows[1] = change(rows[1])
    out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    before = out.read_bytes()
    with pytest.raises(SystemExit) as stop:
        hear(sounds)
    assert stop.value.code == 2 and message in capsys.readouterr().err and out.read_bytes() == before


@pytest.mark.parametrize(
    "text",
    [
        "my notes, without a line end",
        "first note\nsecond note",
        '{"id": "h0001"}\n{"id"',
        "\n",
        "[" * 100_000 + "\n",
        '{"id": "h0001", "sound": "clear", "hea',
    ],
)
def test_a_file_that_is_not_ours_is_left_alone(fake: Ears, sounds: Path, text: str, capsys: pytest.CaptureFixture[str]):
    out = sounds.parent / "out.jsonl"
    out.write_bytes(text.encode())
    with pytest.raises(SystemExit) as stop:
        hear(sounds)
    assert stop.value.code == 2 and out.read_bytes() == text.encode() and "out.jsonl" in capsys.readouterr().err


def test_a_cut_line_stays_when_the_run_is_another_one(fake: Ears, sounds: Path):
    out = sounds.parent / "out.jsonl"
    hear(sounds, "--limit", "2")
    out.write_bytes(out.read_bytes()[:-9])
    before = out.read_bytes()
    fake.settings["model"] = "another"
    with pytest.raises(SystemExit):
        hear(sounds)
    assert out.read_bytes() == before


def test_an_empty_file_is_a_new_one(fake: Ears, sounds: Path):
    (sounds.parent / "out.jsonl").write_bytes(b"")
    assert hear(sounds) == 0 and keys(rows_of(sounds.parent / "out.jsonl")) == WANT


def test_a_broken_character_is_kept(fake: Ears, sounds: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ears, "read_wav", lambda path: "half \ud83d")
    assert hear(sounds, "--limit", "1") == 0 == hear(sounds, "--limit", "1")
    assert rows_of(sounds.parent / "out.jsonl")[0]["heard"] == "half \ud83d"


def test_it_does_not_go_on_with_another_model_or_twice(fake: Ears, sounds: Path, capsys: pytest.CaptureFixture[str]):
    out = sounds.parent / "out.jsonl"
    hear(sounds, "--limit", "2")
    fake.settings["model"] = "another"
    with pytest.raises(SystemExit):
        hear(sounds)
    fake.settings["model"] = SETTINGS["model"]
    out.write_bytes(out.read_bytes() + out.read_bytes().splitlines(keepends=True)[0])
    with pytest.raises(SystemExit):
        hear(sounds)
    err = capsys.readouterr().err
    assert "another model" in err and "there twice" in err


def test_sentences_without_sound_are_said(fake: Ears, sounds: Path, capsys: pytest.CaptureFixture[str]):
    (sounds / ears.sound_name(FEW[0])).unlink()
    assert hear(sounds) == 1
    assert "1 without a sound file" in capsys.readouterr().out
    assert keys(rows_of(sounds.parent / "out.jsonl")) == {key for key in WANT if key[0] != FEW[0]["id"]}


@pytest.mark.parametrize("more", [["--part", "3/2"], ["--part", "0/2"], ["--part", "2"], ["--limit", "0"]])
def test_hear_refuses(fake: Ears, sounds: Path, more: list[str]):
    with pytest.raises(SystemExit) as stop:
        hear(sounds, *more)
    assert stop.value.code == 2 and not fake.heard


def test_a_folder_without_a_model(sounds: Path, capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        hear(sounds)
    assert "no model.bin" in capsys.readouterr().err


def _wav(file: Path, rate: int = ears.RATE) -> bytes:
    with wave.open(str(file), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\1\2" * 500)
    return file.read_bytes()


def test_a_broken_sound_file_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    class Numbers:
        int16 = float32 = None

        @staticmethod
        def frombuffer(data: bytes, kind: Any) -> Any:
            raise AssertionError("a broken file was read")

    monkeypatch.setitem(sys.modules, "numpy", Numbers())  # numpy is no package of this project
    file = tmp_path / "x.wav"
    whole = _wav(file)
    for data in (
        whole[:-1],
        whole[:-2],
        whole[:-501],
        whole[:45],
        whole[:44],
        whole[:30],
        whole[:12],
        b"",
        b"hello" * 50,
    ):
        file.write_bytes(data)
        with pytest.raises(ears.HearingError, match=r"x\.wav"):
            ears.read_wav(file)
    _wav(file, rate=8000)
    with pytest.raises(ears.HearingError, match="no 16 kHz"):
        ears.read_wav(file)
    with pytest.raises(ears.HearingError, match=r"missing\.wav"):
        ears.read_wav(tmp_path / "missing.wav")


def test_the_phone_sound():
    np = pytest.importorskip("numpy")
    seconds = np.arange(ears.RATE) / ears.RATE
    voice = (0.3 * np.sin(2 * np.pi * 1000 * seconds)).astype(np.float32)
    hum = (0.3 * np.sin(2 * np.pi * 100 * seconds)).astype(np.float32)
    one = ears.phone(voice + hum, "h0001")
    assert one.dtype == np.float32 and len(one) == len(voice) and np.abs(one).max() <= 1
    assert (one == ears.phone(voice + hum, "h0001")).all() and (one != ears.phone(voice + hum, "h0002")).any()
    power = np.abs(np.fft.rfft(one)) ** 2
    assert power[100] < power[1000] / 1000  # the hum is gone
    signal = power[1000]
    assert 11 < 10 * np.log10(signal / (power.sum() - signal)) < 13


# ---------- the report ----------


def results(tmp_path: Path, change: Callable[[list[dict[str, Any]]], Any] = lambda rows: None) -> Path:
    """Clear: every sentence heard as it was said. Phone: nothing, but for a wrong value in the first amount."""
    rows: list[dict[str, Any]] = [
        {
            **{"id": case["id"], "sound": sound, "heard": case["text"] if sound == "clear" else "Morphin Team"},
            **{"seconds": 1.0, "text_sha256": ears.text_sha256(case), "threads": 4, "settings": SETTINGS},
        }
        for case in FEW
        for sound in ears.SOUNDS
    ]
    rows[1]["heard"] = "My payment will be $90,000 rupees."
    change(rows)
    file = tmp_path / "results.jsonl"
    file.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return file


def test_the_report(tmp_path: Path):
    file = results(tmp_path, lambda rows: rows.reverse())
    assert FEW[0]["kind"] == "amount" and FEW[0]["value"] == "1900"
    assert report.main([str(file), "--out", str(tmp_path / "out")]) == 0
    page = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert page.startswith("# What a speech program mishears\n") and "%" not in page
    assert "| Clear | 12 of 12 | 0 of 12 | 0 of 12 |" in page
    assert "| Phone | 0 of 12 | 1 of 12 | 11 of 12 |" in page
    amounts = sum(case["kind"] == "amount" for case in FEW)
    assert f"| Phone, amounts | 0 of {amounts} | 1 of {amounts} | {amounts - 1} of {amounts} |" in page
    laptop = sum(case["voice_group"] == "laptop" for case in FEW)
    assert f"| Phone, American voices | 0 of {laptop} | 1 of {laptop} | {laptop - 1} of {laptop} |" in page
    assert f"- Clear: 0 of {amounts} amounts\n- Phone: 1 of {amounts} amounts\n" in page
    assert "| ₹1,900 | ₹90,000 | 1 of 2 |" in page
    scored = rows_of(tmp_path / "out" / "scored.jsonl")
    assert [(row["id"], row["sound"]) for row in scored] == [(case["id"], s) for case in FEW for s in ears.SOUNDS]
    assert scored[1] == {
        **{"id": FEW[0]["id"], "sound": "phone", "text": FEW[0]["text"], "value": "1900"},
        **{"heard": "My payment will be $90,000 rupees.", "verdict": "wrong", "read": "90000"},
    }
    assert scored[3]["verdict"] == "lost" and scored[3]["read"] is None


def _refused(file: Path, *more: str) -> bool:
    out = file.parent / "refused"
    try:
        return report.main([str(file), *more, "--out", str(out)]) != 0
    except SystemExit as stop:
        assert not out.exists()
        return stop.code == 2


def test_an_unfinished_run_only_with_partial(tmp_path: Path):
    file = results(tmp_path, lambda rows: rows.pop())
    assert _refused(file)
    assert report.main([str(file), "--partial", "--out", str(tmp_path / "out")]) == 0
    first = (tmp_path / "out" / "report.md").read_text(encoding="utf-8").splitlines()[0]
    assert "Not finished: only 23 of 24 results" in first
    page = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "12 different sentences: 12 were heard as clear sound, and 11 as on a phone line" in page
    file = results(tmp_path)
    file.write_bytes(file.read_bytes()[:-20])
    assert _refused(file)
    assert report.main([str(file), "--partial", "--out", str(tmp_path / "out")]) == 0


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows.append(rows[0]),
        lambda rows: rows[0].update(id="h9999"),
        lambda rows: rows[0].update(text_sha256="0" * 64),
        lambda rows: rows[0].update(sound="radio"),
        lambda rows: rows[0].update(heard=None),
        lambda rows: rows[0].update(id=["h0001"]),
        lambda rows: rows[0].update(sound=["clear"]),
        lambda rows: rows[0].update(id=None),
        lambda rows: rows[0].update(settings={"model": "another"}),
        lambda rows: rows[0].pop("settings"),
        lambda rows: rows.clear(),
    ],
)
def test_results_that_cannot_be_used(change: Callable[[list[dict[str, Any]]], Any], tmp_path: Path):
    file = results(tmp_path, change)
    assert _refused(file) and _refused(file, "--partial")


def test_odd_text_does_not_break_the_report(tmp_path: Path):
    def change(rows: list[dict[str, Any]]) -> None:
        rows[2]["heard"] = "half \ud83d | [a](b)"
        for row in rows:
            row["settings"] = {"tool": "a|b\n# x \ud83d", "model": "<b>"}

    file = results(tmp_path, change)
    assert report.main([str(file), "--out", str(tmp_path / "out")]) == 0
    assert rows_of(tmp_path / "out" / "scored.jsonl")[2]["heard"] == "half \ud83d | [a](b)"
    page = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "\n# x" not in page and "<b>" not in page


def test_the_same_file_twice(tmp_path: Path):
    file = results(tmp_path)
    assert _refused(file, str(file)) and _refused(file, str(file), "--partial")
    assert _refused(tmp_path / "missing.jsonl")
