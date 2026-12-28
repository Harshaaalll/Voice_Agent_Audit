"""Tester-added adversarial checks for the TTS slice. Mock backend only; no network; tmp_path outputs."""
import io
import json
import os
import struct
import subprocess
import sys
import tomllib
import wave
from pathlib import Path

import pytest

from vaa_legacy.tts import MockTTS, get_tts, tts_check, write_wav

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


def _read(p):
    r = wave.Wave_read(io.BytesIO(Path(p).read_bytes()))
    return r.getnchannels(), r.getsampwidth(), r.getframerate(), r.getnframes(), r.readframes(r.getnframes())


def _cli(tmp_path, args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VAA_")}
    env["PYTHONPATH"] = str(ROOT / "src")
    env.update(env_extra or {})
    code = "import sys; from vaa_legacy.cli import main; sys.exit(main(sys.argv[1:]))"
    return subprocess.run([PY, "-c", code, *args], cwd=tmp_path, env=env, capture_output=True)


def test_import_tts_pulls_no_numpy_torch():
    code = ("import sys, vaa_legacy, vaa_legacy.tts; "
            "print(sorted(m for m in ('numpy','torch','omnivoice') if m in sys.modules))")
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    r = subprocess.run([PY, "-c", code], env=env, capture_output=True)
    assert r.stdout.decode().strip() == "[]", r.stdout + r.stderr


@pytest.mark.parametrize("n,expect", [(0, 0), (-3, 0), (1, 1), (5, 5), (99, 5)])
def test_n_bounds(tmp_path, n, expect):
    rep = tts_check(MockTTS(), n, tmp_path / "o", tmp_path / "r.json")
    assert rep["n"] == expect == len(rep["lines"])
    assert len(list((tmp_path / "o").glob("*.wav"))) == expect


def test_nested_unicode_out_and_rerun_overwrites(tmp_path):
    out = tmp_path / "a" / "ब" / "c"
    r1 = tts_check(MockTTS(), 2, out, tmp_path / "r.json")
    b1 = [Path(x["wav"]).read_bytes() for x in r1["lines"]]
    r2 = tts_check(MockTTS(), 2, out, tmp_path / "r.json")
    assert b1 == [Path(x["wav"]).read_bytes() for x in r2["lines"]]
    assert len(list(out.glob("*.wav"))) == 2


def test_out_is_a_file_fails_loudly(tmp_path):
    f = tmp_path / "f"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(OSError):
        tts_check(MockTTS(), 1, f, tmp_path / "r.json")


def test_wav_roundtrip_exact(tmp_path):
    rep = tts_check(MockTTS(), 5, tmp_path / "o", tmp_path / "r.json")
    for ln in rep["lines"]:
        ch, sw, sr, nf, _ = _read(ln["wav"])
        assert (ch, sw, sr) == (1, 2, 16000)
        assert abs(nf / sr - ln["audio_seconds"]) < 0.001
        assert ln["rtf"] is None or ln["rtf"] >= 0


def test_report_labels_mock(tmp_path):
    rep = tts_check(MockTTS(), 1, tmp_path / "o", tmp_path / "r.json")
    on_disk = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert on_disk["is_mock"] is True and on_disk["backend"] == "mock" and "MOCK" in on_disk["note"]
    assert rep == on_disk


def test_mock_edge_texts():
    m = MockTTS()
    assert m.synthesize("")[0] == []
    assert len(m.synthesize("   ")[0]) > 0
    assert len(m.synthesize("\U0001F600" * 3)[0]) == int(16000 * 0.06 * 3)
    s, sr = m.synthesize("x" * 100_000)
    assert len(s) == 16000 * 30 and sr == 16000
    assert m.synthesize("hello") == m.synthesize("hello")
    assert m.synthesize("a" * 50)[0] != m.synthesize("b" * 50)[0]
    assert all(-1 <= v <= 1 for v in s[:1000])


def test_write_wav_clipping(tmp_path):
    p = tmp_path / "c.wav"
    write_wav(p, [2.0, -2.0, float("inf"), float("-inf"), 0.0], 8000)
    assert struct.unpack("<5h", _read(p)[4]) == (32767, -32767, 32767, -32767, 0)


def test_write_wav_empty_and_float_subclass(tmp_path):
    write_wav(tmp_path / "e.wav", [], 16000)
    assert _read(tmp_path / "e.wav")[3] == 0

    class F32(float):
        pass
    write_wav(tmp_path / "n.wav", [F32(0.5)] * 3, 16000.0)
    assert _read(tmp_path / "n.wav")[2:4] == (16000, 3)


def test_write_wav_nan_is_not_silently_loud(tmp_path):
    """NaN must raise or become silence; mapping it to full scale is a defect."""
    p = tmp_path / "nan.wav"
    try:
        write_wav(p, [float("nan")], 16000)
    except (ValueError, OverflowError):
        return
    assert struct.unpack("<h", _read(p)[4])[0] == 0


@pytest.mark.parametrize("sr", [0, -1])
def test_write_wav_bad_sample_rate_raises(tmp_path, sr):
    with pytest.raises(Exception):
        write_wav(tmp_path / "b.wav", [0.1], sr)


def test_write_wav_2d_rejected(tmp_path):
    with pytest.raises(Exception):
        write_wav(tmp_path / "d.wav", [[0.1, 0.2]], 16000)


class _Zero:
    name, is_mock = "zero", False

    def synthesize(self, t):
        return [], 16000


class _Boom:
    name, is_mock = "boom", False

    def synthesize(self, t):
        raise RuntimeError("nope")


def test_rtf_zero_audio_no_divide_error(tmp_path):
    rep = tts_check(_Zero(), 2, tmp_path / "o", tmp_path / "r.json")
    assert all(x["rtf"] is None and x["audio_seconds"] == 0 for x in rep["lines"])


def test_backend_error_recorded_and_not_labeled_mock(tmp_path):
    rep = tts_check(_Boom(), 2, tmp_path / "o", tmp_path / "r.json")
    assert rep["is_mock"] is False and all(x["error"] and x["wav"] is None for x in rep["lines"])
    assert not list((tmp_path / "o").glob("*.wav"))


def test_get_tts_selection(monkeypatch):
    monkeypatch.delenv("VAA_TTS", raising=False)
    assert get_tts().name == "mock"
    monkeypatch.setenv("VAA_TTS", " MOCK ")
    assert get_tts().is_mock
    monkeypatch.setenv("VAA_TTS", "elevenlabs")
    with pytest.raises(ValueError, match="elevenlabs"):
        get_tts()
    assert get_tts("mock").is_mock


def test_cli_default_mock_runs_in_tmp_cwd(tmp_path):
    r = _cli(tmp_path, ["tts-check", "--n", "2"])
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert "MOCK" in r.stdout.decode("utf-8", "replace")
    rep = json.loads((tmp_path / "results" / "tts_report.json").read_text(encoding="utf-8"))
    assert rep["is_mock"] is True and rep["n"] == 2
    assert len(list((tmp_path / "results" / "tts").glob("*.wav"))) == 2


def test_cli_unknown_backend_nonzero_and_no_report(tmp_path):
    r = _cli(tmp_path, ["tts-check"], {"VAA_TTS": "bogus"})
    assert r.returncode != 0 and b"bogus" in r.stderr
    assert not (tmp_path / "results").exists()


def test_cli_omnivoice_missing_does_not_clobber_report(tmp_path):
    res = tmp_path / "results"
    res.mkdir()
    sentinel = '{"backend": "omnivoice", "is_mock": false, "sentinel": 1}'
    (res / "tts_report.json").write_text(sentinel, encoding="utf-8")
    block = tmp_path / "blk"
    block.mkdir()
    (block / "sitecustomize.py").write_text(
        "import sys\nsys.modules['omnivoice']=None\nsys.modules['torch']=None\n", encoding="utf-8")
    r = _cli(tmp_path, ["tts-check"],
             {"VAA_TTS": "omnivoice", "PYTHONPATH": str(ROOT / "src") + os.pathsep + str(block)})
    assert r.returncode != 0
    assert b'pip install -e ".[tts]"' in r.stderr
    assert (res / "tts_report.json").read_text(encoding="utf-8") == sentinel


def test_cli_concurrent_runs_same_dir(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VAA_")}
    env["PYTHONPATH"] = str(ROOT / "src")
    code = "from vaa_legacy.cli import main; main(['tts-check'])"
    ps = [subprocess.Popen([PY, "-c", code], cwd=tmp_path, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
          for _ in range(2)]
    outs = [p.communicate() for p in ps]
    assert [p.returncode for p in ps] == [0, 0], outs
    json.loads((tmp_path / "results" / "tts_report.json").read_text(encoding="utf-8"))
    for w in (tmp_path / "results" / "tts").glob("*.wav"):
        _read(w)


def test_pyproject_extras_and_dockerfile():
    d = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ex = d["project"]["optional-dependencies"]
    assert ex["tts"] == ["omnivoice"]
    for k, v in ex.items():
        if k != "tts":
            assert not any("omnivoice" in x or "torch" in x for x in v), k
    assert not any("omnivoice" in x for x in d["project"]["dependencies"])
    dock = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "tts" not in dock and "omnivoice" not in dock and '".[service,rag]"' in dock


@pytest.mark.skipif(not (ROOT / "results" / "tts_report.json").exists(), reason="no local tts report (gitignored)")
def test_readme_numbers_match_real_report():
    rep = json.loads((ROOT / "results" / "tts_report.json").read_text(encoding="utf-8"))
    if rep.get("is_mock"):
        pytest.skip("results/tts_report.json is a mock run")
    readme = (ROOT / "docs" / "LEGACY.md").read_text(encoding="utf-8")
    sec = readme[readme.index("## Optional: text-to-speech"):]
    rtfs = ", ".join("%.1f" % x["rtf"] for x in rep["lines"])
    assert rtfs in sec
    aud = [x["audio_seconds"] for x in rep["lines"]]
    wall = [x["wall_seconds"] for x in rep["lines"]]
    assert "%.1f to %.1f s" % (min(aud), max(aud)) in sec
    assert "%d to %d s" % (round(min(wall)), round(max(wall))) in sec
