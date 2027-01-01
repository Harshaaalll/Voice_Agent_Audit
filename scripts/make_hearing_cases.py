"""Write evals/hearing/cases-v1.jsonl: made-up sentences with one amount, date or time each, for a computer voice.

Usage:  uv run python scripts/make_hearing_cases.py [--check]     (--check: only say whether the file is up to date)

Everything here is SYNTHETIC. Nobody said these sentences. They are spoken and heard again to count what a speech
program mishears (`speak_hearing_cases.py`, `hear_hearing_cases.py`, `report_hearing.py`).

The two voice groups get their sentences side by side: the same wording, size and frame, another value. So the groups
differ in the voices and not in how hard their sentences are. Seeded: the same code writes the same bytes. The rows are
in a mixed order, so that the first few are of every kind.

A row has `text` (what is said, in words only), `value` (rupees, YYYY-MM-DD or HH:MM), and what proves the balance:
`form` (the wording, named by an example), `size` (of the amount; the month of a date, the part of the day of a time)
and `frame` (the number of the sentence around it in `FRAMES`).
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple

OUT = Path(__file__).resolve().parents[1] / "evals" / "hearing" / "cases-v1.jsonl"
SEED = 30
VOICES = {
    "laptop": ("Microsoft David", "Microsoft Mark", "Microsoft Zira"),
    "indian": ("en-IN-NeerjaNeural", "en-IN-PrabhatNeural"),
}

Json = dict[str, Any]

FRAMES = {
    "amount": (
        "I can transfer {} rupees to you.",
        "My payment will be {} rupees.",
        "The most I can manage is {} rupees.",
        "Would {} rupees be enough for the moment?",
        "I have already sent {} rupees from my bank.",
        "Please write down that I will pay {} rupees.",
        "I agree to pay {} as the instalment.",
        "Let us settle it for {}, please.",
    ),
    "date": (
        "I will clear the dues on {}.",
        "You will have the money on {}.",
        "My salary comes on {}, so I will pay then.",
        "Please put me down for {}.",
        "Can I settle this on {}?",
        "I promise to pay by {}.",
        "The transfer will reach you on {}.",
        "Please remind me on {}.",
    ),
    "time": (
        "You can reach me at {}.",
        "Please ring me at {}.",
        "I will be home around {}.",
        "Try my other number before {}.",
        "I finish work at {}.",
        "The payment will be made by {}.",
        "Can your colleague call at {}?",
        "Someone will pick up the phone around {}.",
    ),
}
"""They hold no other number, date or time. Most of those for an amount say "rupees"."""

# ---------- values in words ----------

ONES = (
    *("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"),
    *("thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"),
)
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
ORDINALS = {1: "first", 2: "second", 3: "third", 5: "fifth", 8: "eighth", 9: "ninth", 12: "twelfth", 20: "twentieth"}
ORDINALS |= {30: "thirtieth"}
MONTHS = ("January", "February", "March")


def number(value: int) -> str:
    """1 to 99."""
    if value < 20:
        return ONES[value]
    return TENS[value // 10] + (f"-{ONES[value % 10]}" if value % 10 else "")


def ordinal(value: int) -> str:
    if value in ORDINALS:
        return ORDINALS[value]
    if value > 20:
        return f"{TENS[value // 10]}-{ORDINALS.get(value % 10, ONES[value % 10] + 'th')}"
    return ONES[value] + "th"


def rupees(value: int) -> str:
    """ "seven thousand two hundred and fifty"."""
    lakhs, rest = divmod(value, 100_000)
    thousands, rest = divmod(rest, 1000)
    hundreds, rest = divmod(rest, 100)
    parts = [(lakhs, "lakh"), (thousands, "thousand"), (hundreds, "hundred")]
    words = [f"{number(count)} {unit}" for count, unit in parts if count]
    if rest:
        words.append(f"and {number(rest)}" if words else number(rest))
    return " ".join(words)


def in_hundreds(value: int) -> str:
    return f"{number(value // 100)} hundred"


def part_of_day(minutes: int) -> str:
    return "morning" if minutes < 12 * 60 else "afternoon" if minutes < 17 * 60 else "evening"


def hour_word(minutes: int) -> str:
    return ONES[(minutes // 60 - 1) % 12 + 1]


def to_or_past(minutes: int) -> str:
    """ "ten past six", "quarter to six"."""
    minute = minutes % 60
    counted = {15: "quarter", 30: "half"}.get(min(minute, 60 - minute), number(min(minute, 60 - minute)))
    return f"{counted} past {hour_word(minutes)}" if minute <= 30 else f"{counted} to {hour_word(minutes + 60)}"


def clock(minutes: int) -> str:
    """ "four fifteen", "ten o'clock"."""
    return f"{hour_word(minutes)} {number(minutes % 60) or "o'clock"}"


# ---------- the plan: which wording and size, how often in each group ----------


class Cell(NamedTuple):
    kind: str
    form: str
    size: str
    times: int
    """How many sentences in each voice group."""
    values: Sequence[tuple[str, str]]
    """(value, how it is said)"""


def amount_cell(form: str, size: str, count: int, values: Iterable[int], say: Callable[[int], str] = rupees) -> Cell:
    return Cell("amount", form, size, count, [(str(value), say(value)) for value in values])


SMALL, MIDDLE, BIG = "under 10,000", "10,000 to 99,999", "1 lakh and more"
TEENS, TIES = range(13, 20), range(30, 100, 10)
PLAIN = [n for n in range(10, 100) if n not in TEENS and n not in TIES]


def amount_cells() -> list[Cell]:
    return [
        # the sound-alike pairs: thirteen or thirty ... nineteen or ninety
        amount_cell("teen thousand", MIDDLE, 14, (n * 1000 for n in TEENS)),
        amount_cell("-ty thousand", MIDDLE, 14, (n * 1000 for n in TIES)),
        amount_cell("teen hundred", SMALL, 7, (n * 100 for n in TEENS), in_hundreds),
        amount_cell("-ty hundred", SMALL, 7, (n * 100 for n in TIES), in_hundreds),
        amount_cell("hundred", SMALL, 10, (n * 100 for n in (5, 6, 7, 8, 9, 11, 12)), in_hundreds),
        amount_cell("hundred and", SMALL, 16, (n for n in range(510, 1000, 10) if n % 100)),
        amount_cell("thousand", SMALL, 8, range(1000, 10_000, 1000)),
        amount_cell("thousand", MIDDLE, 14, (n * 1000 for n in PLAIN)),
        amount_cell("thousand and hundred", SMALL, 20, (n for n in range(1100, 10_000, 50) if n % 1000 > 50)),
        amount_cell("thousand and hundred", MIDDLE, 18, (n for n in range(10_100, 100_000, 50) if n % 1000 > 50)),
        amount_cell("lakh", BIG, 8, range(100_000, 1_000_000, 100_000)),
        amount_cell("lakh and thousand", BIG, 20, (n for n in range(101_000, 1_000_000, 1000) if n % 100_000)),
        amount_cell("lakh and thousand", BIG, 12, (n for n in range(101_100, 1_000_000, 100) if n % 1000)),
    ]


def date_cells() -> list[Cell]:
    days = [date(2027, 1, 1) + timedelta(days=n) for n in range(90)]
    forms: dict[str, Callable[[date], str]] = {
        "the thirteenth of January": lambda day: f"the {ordinal(day.day)} of {MONTHS[day.month - 1]}",
        "January thirteenth": lambda day: f"{MONTHS[day.month - 1]} {ordinal(day.day)}",
        "thirteen January": lambda day: f"{number(day.day)} {MONTHS[day.month - 1]}",
    }
    return [
        Cell("date", form, name, count, [(day.isoformat(), say(day)) for day in days if day.month == month])
        for form, say in forms.items()
        for month, name, count in zip((1, 2, 3), MONTHS, (20, 16, 20), strict=True)
    ]


def time_cells() -> list[Cell]:
    every = range(8 * 60, 20 * 60, 5)
    forms: dict[str, tuple[Callable[[int], bool], Callable[[int], str], tuple[int, int, int]]] = {
        "four fifteen": (lambda minute: minute >= 10, clock, (26, 32, 20)),
        "ten o'clock": (lambda minute: minute == 0, clock, (5, 6, 4)),
        "half past nine": (lambda minute: minute == 30, to_or_past, (5, 6, 4)),
        "quarter to six": (lambda minute: minute in (15, 45), to_or_past, (8, 10, 6)),
        "ten past six": (lambda minute: minute % 15 > 0, to_or_past, (12, 15, 9)),
    }
    return [
        Cell(
            "time",
            form,
            part,
            count,
            [
                (f"{one // 60:02}:{one % 60:02}", f"{say(one)} in the {part}")
                for one in every
                if fits(one % 60) and part_of_day(one) == part
            ],
        )
        for form, (fits, say, counts) in forms.items()
        for part, count in zip(("morning", "afternoon", "evening"), counts, strict=True)
    ]


# ---------- the cases ----------


def fill(rng: random.Random, cell: Cell) -> list[Json]:
    """Slot by slot one case for each group, in the same frame. No value comes back before all others were used, unless
    it would make the same sentence again."""
    deck: list[tuple[str, str]] = []
    used: set[str] = set()
    rows: list[Json] = []
    frames = FRAMES[cell.kind]
    for slot in range(cell.times):
        frame = slot % len(frames)
        for group in VOICES:
            if all(frames[frame].format(words) in used for _, words in deck):
                deck += rng.sample(cell.values, len(cell.values))
            pick = next(one for one in deck if frames[frame].format(one[1]) not in used)
            deck.remove(pick)
            value, words = pick
            text = frames[frame].format(words)
            used.add(text)
            row = {"kind": cell.kind, "voice_group": group, "voice": "", "text": text, "value": value}
            rows.append({**row, "form": cell.form, "size": cell.size, "frame": frame + 1})
    return rows


def give_voices(rng: random.Random, rows: list[Json]) -> None:
    """Equal shares in each kind and group, and as equal as can be in each wording."""
    for group, voices in VOICES.items():
        own = [row for row in rows if row["voice_group"] == group]
        for start in range(0, len(own), len(voices)):
            for row, voice in zip(own[start:], rng.sample(voices, len(voices)), strict=False):
                row["voice"] = voice


def make_cases() -> list[Json]:
    rng = random.Random(SEED)
    out: list[Json] = []
    for cells in (amount_cells(), date_cells(), time_cells()):
        rows = [row for cell in cells for row in fill(rng, cell)]
        give_voices(rng, rows)
        out += rows
    rng.shuffle(out)
    return [{"id": f"h{number:04}", "synthetic": True, **row} for number, row in enumerate(out, start=1)]


def main(argv: list[str]) -> int:
    cases = make_cases()
    data = "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases).encode()
    if "--check" in argv:
        same = OUT.exists() and OUT.read_bytes() == data
        print("up to date" if same else "out of date")
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"{len(cases)} synthetic sentences, {len({case['text'] for case in cases})} different")
    for key in ("kind", "voice_group", "voice"):
        print(f"  {key}:", dict(Counter(case[key] for case in cases)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
