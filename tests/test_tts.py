import builtins
import json
import sys
import wave

import pytest

from voice_agent_audit import tts
from voice_agent_audit.cli import main


def _read(path):
    with wave.open(str(path), "rb") as w:
        return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()


def test_wav_header_and_duration(tmp_path):
    s, sr = tts.MockTTS().synthesize("hello world" * 5)
    p = tmp_path / "a.wav"
    tts.write_wav(p, s, sr)
    ch, width, rate, n = _read(p)
    assert (ch, width, rate) == (1, 2, sr)
    assert n == len(s)
    assert abs(n / rate - 55 * tts.MockTTS.SEC_PER_CHAR) < 0.01


def test_deterministic():
    a = tts.MockTTS().synthesize("Namaste ji")
    b = tts.MockTTS().synthesize("Namaste ji")
    assert a == b
    assert tts.MockTTS().synthesize("Namaste ji")[0] != tts.MockTTS().synthesize("Namaste jo")[0]


def test_empty_long_devanagari(tmp_path):
    s, sr = tts.MockTTS().synthesize("")
    assert len(s) == 0
    tts.write_wav(tmp_path / "e.wav", s, sr)
    assert _read(tmp_path / "e.wav")[3] == 0
    s, sr = tts.MockTTS().synthesize("x" * 100000)
    assert len(s) / sr == tts.MockTTS.MAX_SECONDS
    s, sr = tts.MockTTS().synthesize("नमस्ते, मैं बोल रहा हूँ")
    assert len(s) > 0


def test_write_wav_clips(tmp_path):
    tts.write_wav(tmp_path / "c.wav", [5.0, -5.0, 0.0], 8000)
    assert _read(tmp_path / "c.wav")[3] == 3


def test_get_tts(monkeypatch):
    monkeypatch.delenv("VAA_TTS", raising=False)
    assert tts.get_tts().is_mock
    with pytest.raises(ValueError, match="unknown TTS backend"):
        tts.get_tts("espeak")
    monkeypatch.setenv("VAA_TTS", "nope")
    with pytest.raises(ValueError, match="nope"):
        tts.get_tts()


def test_omnivoice_missing_gives_helpful_error(monkeypatch):
    real = builtins.__import__

    def fake(name, *a, **k):
        if name.split(".")[0] in ("omnivoice", "torch"):
            raise ImportError(f"No module named {name!r}")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    monkeypatch.delitem(sys.modules, "omnivoice", raising=False)
    with pytest.raises(ImportError, match=r'pip install -e "\.\[tts\]"'):
        tts.OmniVoiceTTS()


def test_import_does_not_pull_omnivoice():
    assert "omnivoice" not in sys.modules


def test_tts_check_cli_writes_mock_report(tmp_path, monkeypatch, capsys):
    import socket

    def no_net(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VAA_TTS", raising=False)
    main(["tts-check", "--n", "3", "--out", str(tmp_path / "w")])
    rep = json.loads((tmp_path / "results" / "tts_report.json").read_text(encoding="utf-8"))
    assert rep["is_mock"] is True and rep["backend"] == "mock" and rep["n"] == 3
    assert {ln["script"] for ln in rep["lines"]} == {"roman", "devanagari"}
    assert all(ln["audio_seconds"] > 0 and ln["rtf"] is not None for ln in rep["lines"])
    assert len(list((tmp_path / "w").glob("*.wav"))) == 3
    assert "MOCK" in capsys.readouterr().out


def test_tts_check_cli_unknown_backend_exits(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VAA_TTS", "bogus")
    with pytest.raises(SystemExit):
        main(["tts-check"])


def test_write_wav_rejects_nan_and_bad_sr(tmp_path):
    with pytest.raises(ValueError):
        tts.write_wav(tmp_path / "n.wav", [float("nan")], 16000)
    with pytest.raises(ValueError):
        tts.write_wav(tmp_path / "s.wav", [0.1], 0)


def test_stale_wav_removed_on_error(tmp_path):
    class Boom:
        name, is_mock = "boom", False

        def synthesize(self, t):
            raise RuntimeError("x")
    tts.tts_check(tts.MockTTS(), 1, tmp_path / "o", tmp_path / "r.json")
    assert list((tmp_path / "o").glob("*.wav"))
    tts.tts_check(Boom(), 1, tmp_path / "o", tmp_path / "r.json")
    assert not list((tmp_path / "o").glob("*.wav"))


def test_cli_backend_startup_failure_is_clean(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def boom(name=None):
        raise OSError("network down\nsecond line")
    monkeypatch.setattr(tts, "get_tts", boom)
    with pytest.raises(SystemExit) as e:
        main(["tts-check"])
    assert "network down" in str(e.value) and "\n" not in str(e.value)
    assert not (tmp_path / "results").exists()


def _prep(tmp_path, monkeypatch, content):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VAA_TTS", raising=False)
    (tmp_path / "results").mkdir()
    rp = tmp_path / "results" / "tts_report.json"
    rp.write_bytes(content)
    return rp


def test_mock_refuses_to_clobber_real_report(tmp_path, monkeypatch):
    real = b'{"backend": "omnivoice", "is_mock": false}'
    rp = _prep(tmp_path, monkeypatch, real)
    with pytest.raises(SystemExit) as e:
        main(["tts-check", "--n", "1"])
    assert "tts_report.json" in str(e.value) and "--force" in str(e.value) and "\n" not in str(e.value)
    assert rp.read_bytes() == real
    assert not (tmp_path / "results" / "tts").exists()


def test_force_overwrites_real_report(tmp_path, monkeypatch):
    rp = _prep(tmp_path, monkeypatch, b'{"backend": "omnivoice", "is_mock": false}')
    main(["tts-check", "--n", "1", "--force"])
    assert json.loads(rp.read_text(encoding="utf-8"))["is_mock"] is True


def test_mock_over_mock_and_corrupt_are_overwritten(tmp_path, monkeypatch):
    rp = _prep(tmp_path, monkeypatch, b'{"backend": "mock", "is_mock": true}')
    main(["tts-check", "--n", "1"])
    assert json.loads(rp.read_text(encoding="utf-8"))["n"] == 1
    rp.write_bytes(b"{not json")
    main(["tts-check", "--n", "2"])
    assert json.loads(rp.read_text(encoding="utf-8"))["n"] == 2
