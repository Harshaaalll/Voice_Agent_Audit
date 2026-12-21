"""Optional text-to-speech leg. The mock backend needs nothing; OmniVoice needs the `tts` extra.

Importing this module never imports torch or omnivoice.
"""
from __future__ import annotations
import io
import math
import os
import struct
import wave
from pathlib import Path
from typing import Protocol, Sequence


class TTSBackend(Protocol):
    name: str
    is_mock: bool

    def synthesize(self, text: str) -> tuple[Sequence[float], int]:
        """Return (mono float samples in [-1, 1], sample rate in Hz)."""
        ...


class MockTTS:
    """Deterministic placeholder: a quiet tone, ~0.06 s per character, capped at 30 s. Not speech."""
    name = "mock"
    is_mock = True
    sample_rate = 16000
    SEC_PER_CHAR = 0.06
    MAX_SECONDS = 30.0

    def synthesize(self, text: str):
        n = int(self.sample_rate * min(self.MAX_SECONDS, self.SEC_PER_CHAR * len(text)))
        # pitch depends on the text so different lines give different audio, still deterministic
        freq = 200.0 + (sum(ord(c) for c in text) % 200)
        w = 2 * math.pi * freq / self.sample_rate
        return [0.2 * math.sin(w * i) for i in range(n)], self.sample_rate


class OmniVoiceTTS:
    """OmniVoice (k2-fsa, Apache-2.0) diffusion TTS. CPU by default. Heavy imports happen here only."""
    name = "omnivoice"
    is_mock = False

    def __init__(self, model_id: str = "k2-fsa/OmniVoice", device: str = "cpu",
                 ref_audio: str | None = None, ref_text: str | None = None, **gen_kwargs):
        try:
            import torch
            from omnivoice import OmniVoice
        except ImportError as e:
            raise ImportError(
                'OmniVoice TTS needs the optional extra: pip install -e ".[tts]" '
                "(this installs omnivoice and torch; use the CPU torch wheel on machines without a GPU). "
                f"Original error: {e}"
            ) from e
        self.device = device
        self.ref_audio, self.ref_text = ref_audio, ref_text
        self.gen_kwargs = gen_kwargs
        dtype = torch.float32 if device == "cpu" else torch.float16
        self.model = OmniVoice.from_pretrained(model_id, device_map=device, dtype=dtype)
        self.sample_rate = 24000

    def synthesize(self, text: str):
        kw = dict(self.gen_kwargs)
        if self.ref_audio:
            kw["ref_audio"] = self.ref_audio
            if self.ref_text:
                kw["ref_text"] = self.ref_text
        kw["text"] = text
        audio = self.model.generate(**kw)  # list of np.ndarray (T,) at 24 kHz
        return [float(x) for x in audio[0]], self.sample_rate


def write_wav(path, samples, sr: int) -> None:
    """Write mono 16-bit PCM WAV using the stdlib."""
    if isinstance(sr, bool) or not isinstance(sr, (int, float)) or not math.isfinite(sr) or int(sr) <= 0:
        raise ValueError(f"sample rate must be a positive number, got {sr!r}")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    for x in samples:
        x = float(x)
        if math.isnan(x):
            raise ValueError("samples contain NaN")
        v = max(-1.0, min(1.0, x))  # +/-inf clip to full scale
        frames += struct.pack("<h", int(round(v * 32767)))
    buf = io.BytesIO()
    w = wave.Wave_write(buf)  # stdlib; avoids wave.open so the text-I/O encoding guard stays simple
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(int(sr))
    w.writeframes(bytes(frames))
    w.close()
    p.write_bytes(buf.getvalue())


def get_tts(name: str | None = None) -> TTSBackend:
    name = (name or os.environ.get("VAA_TTS", "mock")).strip().lower()
    if name == "mock":
        return MockTTS()
    if name == "omnivoice":
        return OmniVoiceTTS(
            device=os.environ.get("VAA_TTS_DEVICE", "cpu"),
            ref_audio=os.environ.get("VAA_TTS_REF_AUDIO") or None,
            ref_text=os.environ.get("VAA_TTS_REF_TEXT") or None,
        )
    raise ValueError(f"unknown TTS backend {name!r} (VAA_TTS must be 'mock' or 'omnivoice')")


# Synthetic agent-style reminder lines (no real data). Roman and Devanagari alternate so any --n >= 2 covers both.
SAMPLE_LINES = [
    ("roman", "Namaste, main Sunrise Finance se bol raha hoon. Aapki EMI ke 11000 rupaye 21 din se pending hain."),
    ("devanagari", "नमस्ते, मैं सनराइज़ फाइनेंस से बोल रहा हूँ। आपकी ईएमआई के ग्यारह हज़ार रुपये बकाया हैं।"),
    ("roman", "Kya aap kal tak payment kar paayenge? Main aapka promise note kar leta hoon."),
    ("devanagari", "क्या आप कल तक भुगतान कर पाएँगे? मैं आपका वादा दर्ज कर लेता हूँ।"),
    ("roman", "Koi baat nahi, main kal shaam ko dobara call karunga. Dhanyavaad."),
]


def tts_check(backend: TTSBackend, n: int = 5, out_dir="results/tts",
              report_path="results/tts_report.json") -> dict:
    """Synthesize the first n sample lines, write WAVs and a JSON report. No ASR / WER here."""
    import json
    import time
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    items = []
    for i, (script, text) in enumerate(SAMPLE_LINES[: max(0, n)]):
        t0 = time.perf_counter()
        error = None
        samples, sr = [], 0
        try:
            samples, sr = backend.synthesize(text)
        except Exception as e:  # record per-line failures honestly instead of aborting the run
            error = f"{type(e).__name__}: {e}"
        wall = time.perf_counter() - t0
        audio_s = len(samples) / sr if sr else 0.0
        wav = out / f"line{i:02d}_{script}.wav"
        if error:
            wav.unlink(missing_ok=True)  # no stale audio from an earlier run
        else:
            write_wav(wav, samples, sr)
        items.append({
            "index": i, "script": script, "chars": len(text),
            "audio_seconds": round(audio_s, 3), "wall_seconds": round(wall, 3),
            "rtf": round(wall / audio_s, 3) if audio_s > 0 else None,
            "wav": None if error else str(wav), "error": error,
        })
    report = {
        "backend": backend.name, "is_mock": bool(backend.is_mock),
        "note": ("MOCK backend: tones, timings are meaningless" if backend.is_mock else
                 "real backend; intelligibility, Hinglish quality and ASR round-trip WER not measured"),
        "n": len(items), "lines": items,
    }
    rp = Path(report_path)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
