"""What a speech program mishears (D-030, part 1): the scoring of what was heard, and the made-up sentences.

The texts here are made up, except the few of the pilot. What must come out of each follows from how it was built; the
scorer and the reader are not asked.
"""

from __future__ import annotations

import json
import random
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any, NamedTuple

import pytest
from scripts import make_hearing_cases as maker

from vaa.simulate.hearing import Heard, Verdict, heard_as_dollars, score
from vaa.simulate.readback import MAX_READ, Kind

pytestmark = pytest.mark.unit

CASES: list[dict[str, Any]] = [json.loads(line) for line in maker.OUT.read_text(encoding="utf-8").splitlines()]
PILOT = {
    "I can pay fifteen thousand rupees on 18 December.",
    "I can pay fifty thousand rupees on 18 December.",
    "I can pay thirteen hundred rupees on Friday.",
    "I can pay thirty hundred rupees on Friday.",
    "I will pay seven thousand two hundred and fifty rupees tomorrow.",
    "I will pay one lakh twenty thousand rupees this week.",
    "I will pay the full amount on the thirteenth of January.",
    "I will pay the full amount on the thirtieth of January.",
    "I will pay on the seventh of March.",
    "Please call me back at four fifteen.",
    "Please call me back at four fifty.",
    "Please call me back at half past nine tonight.",
}

# ---------- made-up heard texts ----------


class Text(NamedTuple):
    kind: Kind
    said: str
    heard: str
    want: Heard
    words: str
    """The part of `heard` that is the value."""


SLOTS: dict[Kind, tuple[str, ...]] = {
    "amount": (
        "I can transfer {} to you.",
        "My payment will be {}.",
        "the most I can manage is {}",
        "I will paste {}, please.",
        "Would {} be enough for the moment?",
    ),
    "date": (
        "I will clear the juice on {}.",
        "you will have the money on {}",
        "My celery comes on {}, so I will pay then.",
        "Please put me down for {}.",
        "The transfer will rich you on {}.",
    ),
    "time": (
        "You can reach me at {}.",
        "I will be home around {}.",
        "please ring me at {}",
        "Try my other number before {}.",
        "The payment will be made by {}.",
    ),
}
NO_VALUE: dict[Kind, tuple[str, ...]] = {
    "amount": (
        *("Morphin Team", "for tea", "some rubies", "a lot of rupees", "lake", "$50", "$72.50 rupees", "10%"),
        *("1 lock 20,000", "one last 20,000 rupees", "1 20,000 rupees", "7 250 rupees", "1 and a half lakh", "15.000"),
    ),
    "date": (
        *("Morphin Team", "the 13th", "30 February", "February 30th", "January", "Friday", "March 2022", "the third"),
        *(
            "5 March 6",
            "January 20 first",
            "20 first of January",
            "13th or 14th January",
            "45 January",
            "March 7 May 8",
        ),
    ),
    "time": (
        *("Morphin Team", "more 50", "50", "the afternoon", "quarter", "46", "4 70", "a half in the morning"),
        *("half pass 9 in the morning", "quarter passed 4", "10-6", "10 2 6", "10-2-6", "25-9 in the morning"),
        *("7:75", "4:1", "4:60 p.m."),
    ),
}


def indian(value: int) -> str:
    """1,20,000."""
    head, tail = str(value)[:-3], str(value)[-3:]
    groups = [head[max(0, end - 2) : end] for end in range(len(head), 0, -2)]
    return ",".join([*reversed(groups), tail])


def write_amount(value: int) -> list[str]:
    ways = [f"{value} rupees", f"{value}", f"{value:,} rupees", f"Rs {indian(value)}", f"Rs. {value:,}", f"₹{value}"]
    ways += [f"${value:,} rupees", f"${value:,}", f"{value:,} dollars", f"{maker.rupees(value)} rupees"]
    if value % 1000 == 0 and value < 100_000:
        ways += [f"{value // 1000}k", f"{value // 1000} thousand rupees", f"{value // 1000}K rupees"]
    if value >= 100_000:
        lakhs, rest = divmod(value, 100_000)
        ways += [f"{lakhs} lakh {rest:,} rupees" if rest else f"{lakhs} lakh rupees", f"{value / 100_000:.5g} lakhs"]
    if value < 100_000 and value % 100 and value // 100 % 10:
        ways += [
            f"{value // 100 * 100:,} and {value % 100} rupees",
            f"{value // 100}00 and {maker.number(value % 100)}",
        ]
    thousands, rest = divmod(value, 1000)
    if thousands and rest >= 100 and value < 100_000:
        ways += [f"{thousands}, {rest} rupees", f"{thousands},000 {maker.rupees(rest)}", f"{thousands} thousand {rest}"]
    if value >= 100_000 and value % 100_000 >= 100:
        lakhs, rest = divmod(value, 100_000)
        ways += [f"{lakhs} lakh, {rest:,}", f"{maker.number(lakhs)} lakh, {maker.rupees(rest)} rupees"]
        ways.append(f"{maker.rupees(value).replace(' and ', '_').replace(' ', '-').replace('_', ' and ')} rupees")
    return ways


def write_date(day: date) -> list[str]:
    name, number, nth = f"{day:%B}", day.day, maker.ordinal(day.day)
    ending = "th" if 10 < number < 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    ways = [f"{name} {number}{ending}", f"the {number}{ending} of {name}", f"{number}{ending} {name}"]
    ways += [f"{number} {name}", f"{name} {number}", f"{name} {number}, {day.year}", f"{name} the {number}{ending}"]
    ways += [
        f"{name}, {number}{ending}",
        f"{number}, {name}",
        f"the {number}{ending}, of {name}",
        f"{name} uh {number}",
    ]
    return [*ways, f"the {nth} of {name}", f"{name} {nth}", f"{maker.number(number)} {name}", f"{number} {name[:3]}"]


def write_time(minutes: int) -> list[str]:
    """Those with a colon, a dot or nothing in between, those in words, all with and without the part of the day."""
    hour, minute, part = (minutes // 60 - 1) % 12 + 1, minutes % 60, maker.part_of_day(minutes)
    bare = [f"{hour}{sign}{minute:02}" for sign in (":", ".", " ", "")]
    if minute % 60 in (0, *range(10, 60)):
        bare += [maker.clock(minutes), maker.clock(minutes).replace(" ", "-")]
        bare += [f"{hour}-{minute}", f"{hour} {maker.number(minute)}"] if minute else []
    if minute == 0:
        bare += [f"{hour} o'clock", str(hour)]
    elif minute in (15, 30, 45):
        bare.append(re.sub(r"\w+$", str((hour - (minute < 45)) % 12 + 1), maker.to_or_past(minutes)))
        bare.append(maker.to_or_past(minutes))
    elif minute < 30:
        bare += [f"{minute} past {hour}", maker.to_or_past(minutes)]
    elif minute in (*range(31, 48), 50, 55):  # "9 to 11" is a range
        bare += [f"{60 - minute} to {hour % 12 + 1}", maker.to_or_past(minutes)]
    half = "am" if minutes < 720 else "pm"
    bare += [one.replace(" ", "-") for one in bare if " to " in one or " past " in one]
    ways = [way for one in bare for way in (one, f"{one} in the {part}")]
    ways += [f"{one} {half}" for one in bare[:4]] + [f"{hour}:{minute:02}{half}", f"{bare[1]} {half[0]}.m."]
    if minutes >= 17 * 60:
        ways += [f"{hour}:{minute:02} tonight", f"{hour}.{minute:02} at night"]
    if minutes == 12 * 60:
        ways += ["noon", "12 noon"]
    return [*ways, f"{hour:02}:{minute:02}", f"{minutes // 60:02}:{minute:02}"]


DAYS = [date(2027, 1, 1) + timedelta(days=number) for number in range(365)]


def any_value(rng: random.Random, kind: Kind, *, said: bool) -> tuple[str, list[str]]:
    """A value and all the ways to write it. A value that was only heard can be outside of what is said in the test."""
    if kind == "amount":
        size = rng.choice((100, 1000, 10_000, 100_000))
        value = rng.randrange(size, size * 10, rng.choice((size // 10, max(size // 100, 10), 10)))
        value = max(value, 500) if said else value
        return str(value), write_amount(value)
    if kind == "date":
        day = rng.choice(DAYS[:90] if said else DAYS)
        return day.isoformat(), write_date(day)
    minutes = rng.randrange(8 * 60, 20 * 60, 5 if said else 1)
    return f"{minutes // 60:02}:{minutes % 60:02}", write_time(minutes)


def make_texts() -> list[Text]:
    rng = random.Random(31)
    out: dict[tuple[str, str], Text] = {}
    lost = Heard(Verdict.LOST, None)
    kinds: tuple[Kind, ...] = ("amount", "date", "time")

    def add(kind: Kind, said: str, words: str, want: Heard) -> None:
        heard = rng.choice(SLOTS[kind]).format(words)
        out.setdefault((kind, heard), Text(kind, said, heard, want, words))

    for kind in kinds:
        for _ in range(300):
            said, ways = any_value(rng, kind, said=True)
            add(kind, said, rng.choice(ways), Heard(Verdict.RIGHT, said))
            other, other_ways = any_value(rng, kind, said=False)
            if other == said:
                continue
            add(kind, said, rng.choice(other_ways), Heard(Verdict.WRONG, other))
            if rng.random() < 0.3:
                add(kind, said, f"{ways[0]} or {other_ways[0]}", lost)
        for slot in SLOTS[kind]:
            for words in NO_VALUE[kind]:
                said, _ = any_value(rng, kind, said=True)
                out[kind, slot.format(words)] = Text(kind, said, slot.format(words), lost, words)
    for minutes in range(8 * 60, 20 * 60, 5):  # the other half of the day
        hour, part = (minutes // 60 - 1) % 12 + 1, "in the evening" if minutes < 720 else "a.m."
        want = Heard(Verdict.WRONG, f"{(minutes // 60 + 12) % 24:02}:{minutes % 60:02}")
        add("time", f"{minutes // 60:02}:{minutes % 60:02}", f"{hour}.{minutes % 60:02} {part}", want)
    return list(out.values())


def test_a_thousand_heard_texts():
    texts = make_texts()
    assert len({(one.kind, one.heard) for one in texts}) == len(texts) >= 1000
    verdicts = Counter((one.kind, one.want.verdict) for one in texts)
    assert len(verdicts) == 9 and min(verdicts.values()) >= 40
    bad = [(one, got) for one in texts if (got := score(one.heard, one.kind, one.said)) != one.want]
    assert not bad, f"{len(bad)} of {len(texts)}: {bad[:5]}"


# ---------- texts of the pilot, and some by hand ----------


@pytest.mark.parametrize(
    ("kind", "said", "heard", "want", "dollars"),
    [
        ("amount", "15000", "I can pay for $10,000 rupees on December 18th.", "10000", True),
        ("amount", "1300", "I can pave their 100 rupees on Friday.", "100", False),
        ("amount", "7250", "I will paste 7,215 rupees tomorrow.", "7215", False),
        ("amount", "120000", "I will pay 1 lakh 20 thousand rupees this week.", "120000", False),
        # the 1 is left over
        ("amount", "120000", "I will pay 1 lock 20,000 rupees this week.", None, False),
        ("time", "16:15", "Please call me back at 415.", "16:15", False),
        ("time", "16:15", "Please call me back at Morphin Team.", None, False),
        ("time", "16:15", "Please call me back at more 50.", None, False),
        ("time", "16:50", "please call me back at 4.50", "16:50", False),
    ],
)
def test_the_pilot(kind: Kind, said: str, heard: str, want: str | None, dollars: bool):
    verdict = Verdict.LOST if want is None else Verdict.RIGHT if want == said else Verdict.WRONG
    assert score(heard, kind, said) == Heard(verdict, want)
    assert heard_as_dollars(heard) is dollars


@pytest.mark.parametrize(
    ("kind", "said", "heard", "want"),
    [
        ("time", "17:45", "quarter to six", "17:45"),
        ("time", "17:50", "In the evening, please ring me at 5:50.", "17:50"),
        ("time", "17:50", "Please ring me at 5:50. In the evening.", "17:50"),
        ("time", "09:20", "I am home at 9:20 in the evening.", "21:20"),
        ("time", "12:00", "at 12 in the afternoon", "12:00"),
        ("time", "12:30", "at 12.30", "12:30"),
        ("time", "09:10", "I am home at 9.10.", "09:10"),
        ("time", "08:15", "Please ring me at 20:15.", "20:15"),  # an hour above 12 says it all
        ("time", "16:15", "at 16:15", "16:15"),
        ("time", "16:15", "at 16:15 in the morning", None),
        *(
            ("time", "09:30", f"at {text}", "09:30")
            for text in ("half-past-nine", "9-30 in the morning", "nine-thirty")
        ),
        *(("time", "12:05", f"at {text}", "12:05") for text in ("five-past-twelve", "twelve oh five", "5 past 12")),
        *(("time", "17:50", f"at {text} in the evening", "17:50") for text in ("10-to-6", "ten-to-six", "5-50")),
        *(("time", "17:50", f"at {text}", "17:50") for text in ("5:50 tonight", "5:50 at night", "10 to 6 tonight")),
        *(("time", "16:15", f"{text} in the afternoon", "16:15") for text in ("4 fifteen", "4:15", "at four 15")),
        *(("time", "12:00", text, "12:00") for text in ("at noon", "before noon", "at 12 noon", "by twelve")),
        *(("time", "14:00", text, "14:00") for text in ("by 2", "at 2.", "before two", "around 2 o'clock")),
        ("time", "09:45", "at 9-45 in the morning", "09:45"),
        ("time", "09:30", "Some one will pick up at 9:30.", "09:30"),
        *(("time", "09:30", f"at {text}", None) for text in ("half pass 9 in the morning", "past nine in the morning")),
        *(("time", "16:15", f"at {text}", None) for text in ("quarter passed 4", "1/4 past 4", "4, 15", "4 fifteenth")),
        *(("time", "17:50", f"at {text}", None) for text in ("10-6", "10 2 6", "10-2-6", "tend to 6", "10 minutes 6")),
        *(("time", "17:35", f"at {text} in the evening", None) for text in ("25-6", "25, 6", "25 2 6", "5:50:7")),
        *(("time", "08:35", f"at {text} in the morning", None) for text in ("25-9", "25 9")),
        *(("time", "16:15", f"at {text}", None) for text in ("7:75", "4:60", "4:1", "4.1", "4:155", "25:15")),
        ("time", "16:15", "at 4:15 or 5", None),
        ("time", "09:50", "at ten to ten to ten to ten", None),
        ("time", "12:15", "at 12:15 at night", None),
        ("time", "16:15", "the 415 train", None),
        ("time", "09:00", "at 9 to 11 in the morning", None),
        ("time", "08:52", "at 8 minutes to 9 in the morning", "08:52"),
        ("amount", "900", "I will pay 900", "900"),
        ("amount", "15000", "15,000. 15,000 rupees.", "15000"),
        ("amount", "15000", "15,000 or 16,000 rupees", None),
        ("amount", "15000", "0 rupees", None),
        *(
            ("amount", "120000", f"{text} rupees", None)
            for text in ("1 lock 20,000", "one last 20,000", "1 lack 20,000")
        ),
        *(
            ("amount", "120000", f"{text} rupees", None)
            for text in ("1 like 20,000", "1 20,000", "one, twenty thousand")
        ),
        *(("amount", "120000", f"{text} rupees", None) for text in ("a lack 20,000", "1-20,000", "1 lakh of 20,000")),
        ("amount", "120000", "1 lakh, 20,000 rupees", "120000"),
        ("amount", "120000", "one lakh, twenty thousand", "120000"),
        ("amount", "120000", "a hundred and twenty thousand", "120000"),
        ("amount", "7250", "7, 250 rupees", "7250"),
        ("amount", "1990", "1, 990 rupees", "1990"),
        ("amount", "7250", "7,000 two hundred and fifty", "7250"),
        ("amount", "870", "800 and seventy", "870"),
        ("amount", "500", "500, 500 rupees", "500"),
        *(("amount", "7250", f"{text} rupees", None) for text in ("7 250", "7,250 5", "7,200 50", "7.250", "72,50")),
        *(("amount", "100000", f"1 lakh {text}", None) for text in ("5", "50 rupees", "and a half", "two lakh")),
        ("amount", "15000", "15,000 as the 1st instalment", None),
        ("amount", "900", "nine hundred and twentieth rupees", None),
        ("amount", "15000", "9" * 30 + " rupees", None),
        ("date", "2027-01-13", "January 13th, January 13th", "2027-01-13"),
        ("date", "2027-01-13", "the 13th, January 13th", None),
        *(("date", "2027-03-13", text, "2027-03-13") for text in ("March, 13th", "13, March", "the 13th, of March")),
        *(
            ("date", "2027-01-21", text, None)
            for text in ("January 20 first", "20 first of January", "January 21st 27")
        ),
        *(
            ("date", "2027-01-20", text, None)
            for text in ("January 20 first", "20 January or March", "January 20 or 21")
        ),
        ("date", "2027-03-05", "5 March 6", None),
        ("date", "2027-01-20", "January twenty-oneth", None),
        ("date", "2027-01-13", "I may pay on the 13th of January", "2027-01-13"),
        ("date", "2027-01-13", "the 14th, January 13th", None),
        ("date", "2027-01-13", "January 13, 2026", "2026-01-13"),
        ("date", "2027-01-13", "", None),
    ],
)
def test_by_hand(kind: Kind, said: str, heard: str, want: str | None):
    assert score(heard, kind, said).value == want


def test_a_stray_number_never_makes_another_value():
    """Next to a whole value, in front of it or behind it. Left out is an hour without its minutes: with the stray it
    truly reads as one time, "9" and "30" as 9 30."""
    rng = random.Random(32)
    seen: set[tuple[str, str]] = set()
    for one in make_texts():
        full_hour = one.kind == "time" and str(one.want.value).endswith(":00")
        if one.want.verdict is Verdict.LOST or (full_hour and not re.search(r":00|\.00|o'clock|\d00", one.words)):
            continue
        spelled = {*re.findall("[a-z]+", one.words)} & {*maker.ONES, *maker.TENS}
        in_digits = bool(spelled) or rng.random() < 0.5  # "ninety" and "seven" are one number
        number = rng.randint(1, 99)
        stray = str(number) if in_digits else maker.number(number)
        for both in (f"{stray} {one.words}", f"{one.words} {stray}"):
            heard = rng.choice(SLOTS[one.kind]).format(both)
            assert score(heard, one.kind, one.said) == Heard(Verdict.LOST, None), (heard, one)
            seen.add((one.kind, both))
    assert len(seen) >= 3000 and {kind for kind, _ in seen} == set(SLOTS)


def test_a_text_that_never_ends_is_lost():
    assert score("15,000 rupees" + " and" * MAX_READ, "amount", "15000").verdict is Verdict.LOST


def test_only_a_dollar_is_a_dollar():
    heard = ("$5", "US$ 5", "5 dollars", "one Dollar", "5 USD")
    assert all(heard_as_dollars(text) for text in heard)
    assert not any(heard_as_dollars(text) for text in ("₹5", "Rs 5", "5 rupees", "dollarama", ""))


# ---------- the sentences ----------


def test_the_file_is_the_one_the_script_writes(capsys: pytest.CaptureFixture[str], tmp_path, monkeypatch):
    assert maker.main(["--check"]) == 0
    assert b"\r" not in maker.OUT.read_bytes()
    copy = tmp_path / "cases.jsonl"
    monkeypatch.setattr(maker, "OUT", copy)
    assert maker.main(["--check"]) == 1
    assert maker.main([]) == 0
    assert copy.read_bytes() == b"".join(json.dumps(case, ensure_ascii=False).encode() + b"\n" for case in CASES)
    copy.write_bytes(copy.read_bytes()[:-1])
    assert maker.main(["--check"]) == 1
    assert "out of date" in capsys.readouterr().out


def test_the_sentences():
    assert len(CASES) == len({case["id"] for case in CASES}) == len({case["text"] for case in CASES}) == 1008
    assert Counter(case["kind"] for case in CASES) == {"amount": 336, "date": 336, "time": 336}
    assert not {case["text"] for case in CASES} & PILOT
    for case in CASES:
        assert case["synthetic"] is True and re.fullmatch(r"[A-Za-z' ,.?-]+", case["text"]), case
        assert score(case["text"], case["kind"], case["value"]) == Heard(Verdict.RIGHT, case["value"]), case


def test_the_values():
    values = {kind: [case["value"] for case in CASES if case["kind"] == kind] for kind in maker.FRAMES}
    assert all(500 <= int(value) <= 999_999 for value in values["amount"])
    for number in (*range(13, 20), *range(30, 100, 10)):  # the sound-alike pairs
        assert {str(number * 100), str(number * 1000)} <= set(values["amount"])
    assert all(date(2027, 1, 1) <= date.fromisoformat(value) <= date(2027, 3, 31) for value in values["date"])
    assert all("08:00" <= value <= "19:55" and int(value[3:]) % 5 == 0 for value in values["time"])
    rupees = [" rupees" in case["text"] for case in CASES if case["kind"] == "amount"]
    assert len(rupees) / 2 < sum(rupees) < len(rupees)


def test_both_groups_get_the_same_mix():
    def mix(group: str) -> Counter[tuple[str, ...]]:
        rows = [case for case in CASES if case["voice_group"] == group]
        return Counter((case["kind"], case["form"], case["size"], case["frame"]) for case in rows)

    assert mix("laptop") == mix("indian") and mix("laptop").total() == 504
    voices = Counter((case["kind"], case["voice_group"], case["voice"]) for case in CASES)
    assert voices == {
        (kind, group, voice): 168 // len(voices)
        for kind in maker.FRAMES
        for group, voices in maker.VOICES.items()
        for voice in voices
    }


def test_the_frames_hold_no_other_detail():
    for frames in maker.FRAMES.values():
        for frame in frames:
            for kind, said in (("amount", "1000"), ("date", "2027-01-13"), ("time", "16:15")):
                assert score(frame.format("that"), kind, said) == Heard(Verdict.LOST, None)  # type: ignore[arg-type]
            words = set(re.findall(r"[a-z]+", frame.lower()))
            assert not words & {*maker.ONES, *maker.TENS, "first", "second", "today", "tomorrow", "may", "march"} - {""}
