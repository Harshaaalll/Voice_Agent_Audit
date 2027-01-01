"""The page you can speak to (D-030): its words, its security headers, and its script, run by node with made-up browser
objects (talk_page_sim.js). No microphone, no sound, no speech program. All sentences are synthetic.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import math
import random
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any

import pytest
from practice_bot_sim import ScriptedModel, _running, call

from vaa_reference_agent import hearing, page
from vaa_reference_agent import server as srv
from vaa_reference_agent.hearing import Hearing, check_sound
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

SIM = Path(__file__).with_name("talk_page_sim.js")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed: the page's script cannot be run")
ME = "Arjun Mehta"
PAGES = {
    "laptop": page.chat_page("fake:1b", ME, 90, speak=True),
    "google": page.google_chat_page("gemini-x", ME, 90, speak=True),
}


def run_node(task: str, which: str = "laptop", **data: Any) -> dict[str, Any]:
    assert NODE is not None
    sent = json.dumps({"html": PAGES[which], "task": task, **data})
    done = subprocess.run([NODE, str(SIM)], input=sent, capture_output=True, encoding="utf-8", timeout=100)
    assert done.returncode == 0, done.stderr
    out: dict[str, Any] = json.loads(done.stdout)
    return out


# ---------- words and headers ----------


@pytest.mark.parametrize("name", ["fake:1b", "gemini:fake-1"])
def test_page_is_locked_down_and_may_use_the_microphone(name: str, tmp_path: Path):
    model = ScriptedModel()
    model.name = name
    server = srv.make_server("127.0.0.1", 0, LLMAgent(model), Hearing("python", tmp_path))
    with _running(server):
        _, headers, raw = call(int(server.server_address[1]), "GET", "/")
    html, policy = raw.decode(), headers["content-security-policy"]
    assert headers["permissions-policy"] == "microphone=(self)"
    assert re.sub(r"'sha256-[^']+'", "HASH", policy) == (
        "default-src 'none'; style-src HASH; script-src HASH HASH; connect-src 'self'; img-src data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    for tag in ("style", "script"):
        (text,) = re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.S)
        assert base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() in policy
    assert not re.search(r"https?:|//[a-z]|<img|<iframe|@import|url\(|innerHTML|insertAdjacent|document\.write", html)
    assert not re.search(r"<\w[^>]*\s(on\w+|style)=", html)
    assert not re.search("localStorage|sessionStorage|indexedDB|cookie|SpeechRecognition|TALK_", html)
    assert re.findall(r"fetch\('(\w+)'", html) == ["hear", "turn", "reset"]


def test_page_says_where_the_voice_and_the_text_go():
    assert "Fictional customer and loan. Your voice stays on this computer. This version" in PAGES["laptop"]
    google = "Fictional customer and loan. Your voice stays on this computer. The text you send goes to Google. This"
    assert google in PAGES["google"] and "Google" not in PAGES["laptop"]


def test_page_words():
    for html in PAGES.values():
        for words in (
            ">Tap to speak<",
            "'Listening, tap to stop'",
            "'Writing down what you said...'",
            ">I heard (you can correct it)<",
            ">Say it again<",
            ">or type a message<",
            'role="switch" autocomplete="off" checked>Read answers aloud<',
            "'You corrected '",
        ):
            assert words in html, words
        labels = re.findall(r'<label for="([^"]+)"', html)
        assert labels == ["heard-text", "message"]
        ids = re.findall(r'\sid="([^"]+)"', html)
        assert len(ids) == len(set(ids)) and set(labels) < set(ids)


# ---------- the page at work ----------

STATES = ("asking", "listening", "decoding", "writing", "heard", "problem")
NAMES = (
    "the whole way",
    "sent as it was heard",
    "two words corrected",
    "an empty field is not sent",
    "say it again",
    "stops by itself after 30 seconds",
    "less movement",
    "no level display",
    "the microphone is pulled out",
    "the recorder reports an error",
    "no microphone",
    "permission refused",
    "microphone in use",
    "the recorder cannot start",
    "not at localhost",
    "a browser without support",
    "too short",
    "too short to be read at all",
    "a recording that cannot be read",
    "nothing understood",
    "the helper does not run",
    "the helper is too slow",
    "the server is gone",
    "the server refuses",
    "no speaking while the bot answers, failed, or after the call",
    "typing works as before",
    "the switch",
    "reading stops for the person, for New call and when the page is left",
    "only online voices",
    "no speech in the browser",
    "voices that come late",
    "voices that come very late",
    "nothing old is announced",
    "voices that come after the person spoke",
    *(f"New call while {state}" for state in STATES),
    *(f"leaving the page while {state}" for state in STATES),
    *(f"typing a message while {state}" for state in STATES if state != "heard"),
)


@functools.cache
def scenarios(which: str) -> dict[str, Any]:
    return run_node("scenarios", which)


@needs_node
@pytest.mark.parametrize("which", PAGES)
@pytest.mark.parametrize("name", NAMES)
def test_scenario(name: str, which: str):
    assert scenarios(which)[name] == "ok"


@needs_node
def test_no_scenario_is_left_out():
    assert set(scenarios("laptop")) == set(NAMES)


# ---------- small functions ----------

WORDS = [
    "I",
    "can",
    "pay",
    "fifteen",
    "fifty",
    "thousand",
    "rupees",
    "on",
    "Friday",
    "Monday",
    "the",
    "8th",
    "of",
    "January",
    "at",
    "half",
    "past",
    "nine",
    "please",
    "call",
    "me",
    "back",
    "tomorrow",
    "lakh",
    "$10,000",
    "5-5",
    "don't",
    "kal",
    "dunga",
    "पंद्रह",
    "हज़ार",
    "रुपये",
    "Zoë",
    "4:15",
]
MARKS = (
    "",
    "",
    "",
    ",",
    ".",
    "!",
    "?",
    ";",
    ":",
    '"',
    "'",
    ")",
    "...",
    "\u2019",
    "\u201d",
    "\u2026",
    "\u0964",
    "\u0965,",
)
DASHES = ("-", "--", "\u2013", "\u2014", "\u2212", "-.")
PAIRS = 1200


def distance(before: list[str], after: list[str]) -> int:
    """Words to change, add or take out, counted from the definition."""

    @functools.cache
    def left(i: int, j: int) -> int:
        if i == len(before) or j == len(after):
            return len(before) - i + len(after) - j
        if before[i] == after[j]:
            return left(i + 1, j + 1)
        return 1 + min(left(i + 1, j + 1), left(i + 1, j), left(i, j + 1))

    return left(0, 0)


def make_pairs(seed: int = 30) -> dict[tuple[str, str], int]:
    """Made-up sentences before and after a correction, with the number of corrected words."""
    rng = random.Random(seed)
    made: dict[tuple[str, str], int] = {}

    def dress(words: list[str]) -> str:
        """Other capitals, punctuation, dashes on their own, apostrophes and spaces: none of it counts."""
        shown = []
        for word in words:
            word = rng.choice((word, word.upper(), word.capitalize())).replace("'", rng.choice("'\u2019\u2018"))
            shown.append(rng.choice(("", "", "(", '"', "\u201c", "\u2018")) + word + rng.choice(MARKS))
            if rng.random() < 0.1:
                shown.append(rng.choice(DASHES))
        return rng.choice(("", " ")) + rng.choice((" ", "  ", "\n")).join(shown)

    while len(made) < PAIRS:
        words = [rng.choice(WORDS) for _ in range(rng.randint(0, 14))]
        new = list(words)
        if len(made) % 2:  # known by construction: every new word is found nowhere else
            count = rng.randint(0, 5)
            for number in range(count):
                at = rng.randint(0, len(new))
                if at < len(new) and new[at] in words and rng.random() < 0.5:
                    new[at] = f"new{number}x"
                else:
                    new.insert(at, f"new{number}x")
            made.setdefault((dress(words), dress(new)), count)
        else:
            for _ in range(rng.randint(0, 6)):
                at = rng.randint(0, len(new))
                new[at : at + rng.randint(0, 2)] = [rng.choice(WORDS) for _ in range(rng.randint(0, 2))]
            # from the words as they were before `dress`, so nothing here repeats the page's own rules
            made.setdefault((dress(words), dress(new)), distance(words, new))
    return made


@needs_node
def test_small_functions():
    rng = random.Random(31)
    pairs = make_pairs()
    assert len(pairs) == PAIRS and len(set(pairs.values())) > 8
    rates = (8000, 16_000, 22_050, 32_000, 44_100, 48_000, 96_000)
    lengths = [(rng.randrange(0, rate * 40), rate) for rate in rates for _ in range(40)]
    sounds = [[rng.uniform(-1.3, 1.3) for _ in range(rng.randrange(3200, 3300))] for _ in range(20)]
    sounds += [[1, -1, 0, 2, -2, 0.5, -0.5, 1e-9]]

    def voice(lang: str, own: bool = True, default: bool = False) -> dict[str, Any]:
        return {"lang": lang, "localService": own, "default": default}

    american, indian, british = voice("en-US"), voice("en-IN"), voice("en-GB", default=True)
    voices: dict[int, list[list[dict[str, Any]]]] = {  # with the place of the right one
        0: [[american], [indian, british], [voice("EN_in")], [voice("en")], [american, american]],
        1: [[american, indian], [american, british], [voice("en-IN", own=False), american], [voice("hi-IN"), british]],
        2: [[american, british, indian], [voice("en-US", own=False, default=True), voice("fr-FR"), british]],
        -1: [[], [voice("en-IN", own=False)], [voice("hi-IN")], [voice("eng-US")], [{"lang": "en-IN"}]],
    }
    asked = [(place, group) for place, groups in voices.items() for group in groups]
    out = run_node(
        "pure",
        pairs=list(pairs),
        lengths=lengths,
        sounds=sounds,
        voices=[group for _, group in asked],
    )
    wrong = [pair for pair, got in zip(pairs, out["corrected"], strict=True) if got != pairs[pair]]
    assert wrong == []
    for (samples, rate), got in zip(lengths, out["lengths"], strict=True):
        assert got == min((samples * 32_000 + rate) // (2 * rate), 480_000)  # the nearest whole number, halves up
    for samples_in, got in zip(sounds, out["wavs"], strict=True):
        data = bytes.fromhex(got)
        kept = struct.unpack(f"<{len(samples_in)}f", struct.pack(f"<{len(samples_in)}f", *samples_in))
        want = [math.floor(max(-1.0, min(1.0, value)) * 32767 + 0.5) for value in kept]
        assert list(struct.unpack(f"<{len(want)}h", data[44:])) == want
        if len(want) >= 3200:
            check_sound(data)
    assert out["voices"] == [place for place, _ in asked]
    assert out["limits"] == [hearing.RATE, hearing.SHORTEST, hearing.LONGEST]
