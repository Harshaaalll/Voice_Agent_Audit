"""What a speech program heard of one spoken detail (an amount, a date or a time): the said value, another one, or none.

Plain code, no language model and no sound: it gets the text that the speech program wrote. Every sentence of the test
holds one detail and no other number (`evals/hearing/`). So there is one rule: a value counts only when everything in
the text that looks like a part of a value was used to read it. "1 lock 20,000 rupees" is not 20,000, because the 1 is
left over: it is lost. A value that was heard by half is never counted as a wrong one.

The word lists and the clean-up of the text come from the reader of the bot's words (`readback.py`), which is used as it
is. Its own search cannot be used here: it has to find a value among other numbers, and passes over what it cannot read.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from fractions import Fraction

from vaa.simulate import readback
from vaa.simulate.readback import MAX_READ, Kind

SCORER_VERSION = "hearing-v2"
"""Change it with every change of what is read: published counts were made with it."""


class Verdict(StrEnum):
    RIGHT = "right"
    WRONG = "wrong"
    """Exactly one value was heard, nothing of it is left over, and it is another one."""
    LOST = "lost"
    """No value, more than one, or something that looks like a part of a value and was not used."""


@dataclass(frozen=True, slots=True)
class Heard:
    verdict: Verdict
    value: str | None
    """The value that was read: whole rupees ("15000"), a date (YYYY-MM-DD) or a time (HH:MM). None when lost."""


_DOLLARS = re.compile(r"\$|\b(?:dollars?|usd)\b", re.IGNORECASE)


def heard_as_dollars(text: str) -> bool:
    return _DOLLARS.search(text) is not None


# ---------- words ----------

_Tokens = Sequence[str]
_ValueAt = Callable[[_Tokens, int], tuple[str, int] | None]
"""The value that starts at this token, and where it ends."""

_UNITS = {
    "thousand": 1000,
    **dict.fromkeys(("lakh", "lakhs", "lac", "lacs"), 100_000),
    **dict.fromkeys(("crore", "crores"), 10_000_000),
}
_LOOKS_LIKE_A_PART = {
    *(*readback._ENGLISH, *readback._ORDINALS, *_UNITS),
    *("hundred", "hundreds", "thousands", "million", "billion", "half", "quarter", "midnight", "oclock"),
    *("lack", "lacks", "lock", "locks", "luck", "lake"),  # a lakh that was not understood
} - {"second"}
_FILLERS = frozenset({"uh", "um", "er", "ah", "hmm"})
_HYPHEN = re.compile(r"(?<=[a-z])-(?=\w)|(?<=\w)-(?=[a-z])")
_SOMEONE = re.compile(r"\b(some|any|every|no) one\b")


def _tokens(text: str) -> list[str]:
    text = _SOMEONE.sub(r"\1one", _HYPHEN.sub(" ", text))
    return [token for token in readback._TOKEN.findall(text) if token not in _FILLERS]


def _left_over(token: str) -> bool:
    odd = token[-2:] in ("st", "nd", "rd", "th") and token[:-2] in readback._ENGLISH  # oneth
    return token in _LOOKS_LIKE_A_PART or odd or any(c.isnumeric() for c in token)


def _values(tokens: _Tokens, value_at: _ValueAt, left_over: Callable[[str], bool] = _left_over) -> set[str]:
    """All values, or none when a part is left over."""
    values: set[str] = set()
    i = 0
    while i < len(tokens):
        found = value_at(tokens, i)
        if found is not None:
            value, i = found
            values.add(value)
        elif left_over(tokens[i]):
            return set()
        else:
            i += 1
    return values


def _at(tokens: _Tokens, i: int) -> str:
    return tokens[i] if 0 <= i < len(tokens) else ""


def _in_words(tokens: _Tokens, i: int) -> tuple[int, int] | None:
    """1 to 99: "fifteen", "twenty five"."""
    tens = readback._TENS.get(_at(tokens, i))
    if tens is None:
        number = readback._ENGLISH.get(_at(tokens, i), 0)
        return (number, i + 1) if number else None
    unit = readback._ENGLISH.get(_at(tokens, i + 1), 0)
    return (tens + unit, i + 2) if 1 <= unit <= 9 else (tens, i + 1)


def _below_100(tokens: _Tokens, i: int) -> tuple[int, int] | None:
    """In words, or one or two digits."""
    if re.fullmatch(r"\d\d?", _at(tokens, i), re.ASCII):
        return int(tokens[i]), i + 1
    return _in_words(tokens, i)


# ---------- amounts ----------

_APART = re.compile(r"(?<![\w.,-])(\d{1,3}), (\d{3})(?![\w:-]|[.,]\d)", re.ASCII)  # 7, 250
_DIGITS = re.compile(r"(\d{1,10}|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d\d)*,\d{3})(?:\.(\d{1,5}))?", re.ASCII)


class _Part:
    """One part of an amount: "20,000", "1.2 lakh", "seven hundred and fifty thousand"."""

    def __init__(self, value: Fraction, end: int, room: int) -> None:
        self.value = value
        self.end = end
        self.room = room
        """What comes after it must be smaller: 1000 in "20,000"."""


def _part(tokens: _Tokens, i: int) -> _Part | None:
    word = _at(tokens, i)
    digits = _DIGITS.fullmatch(word)
    words = _in_words(tokens, i)
    room = 1
    if digits is not None:
        point = digits[2] or ""
        value, end = Fraction(word.replace(",", "")), i + 1
        if point in ("", "00"):
            room = next((room for room in (100_000, 1000, 100) if value and value % room == 0), 1)
        elif _at(tokens, end) not in _UNITS and _at(tokens, end) != "k":  # 7.250
            return None
    elif words is not None:
        value, end = Fraction(words[0]), words[1]
    elif word == "a" and (_at(tokens, i + 1) == "hundred" or _at(tokens, i + 1) in _UNITS):
        value, end = Fraction(1), i + 1
    else:
        return None
    if _at(tokens, end) == "hundred" and value < 100:
        value, end, room = value * 100, end + 1, 100
        joined = _at(tokens, end) == "and"
        rest = _below_100(tokens, end + 1) if joined else None if digits is not None else _in_words(tokens, end)
        if rest is not None and _at(tokens, rest[1]) != "hundred":
            value, end, room = value + rest[0], rest[1], 1
    unit = _UNITS.get(_at(tokens, end), 1000 if _at(tokens, end) == "k" and digits is not None else None)
    if unit is not None:
        value, end, room = value * unit, end + 1, unit if value == int(value) else 1
    return _Part(value, end, room)


def _amount_at(tokens: _Tokens, i: int) -> tuple[str, int] | None:
    """ "1 lakh, 20 thousand five hundred", "7,200 and 50". A small number that only stands behind it does not belong to
    it: "1 lakh 5"."""
    first = _part(tokens, i)
    if first is None:
        return None
    total, end, room = first.value, first.end, first.room
    while room > 1:
        start = end + (_at(tokens, end) == ",")
        joined = _at(tokens, start) == "and"
        more = _part(tokens, start + joined)
        if more is None or not (1 if joined else 100) <= more.value < room:
            break
        total, end, room = total + more.value, more.end, more.room
    if total != int(total) or not 100 <= total < 10**10:  # "15 rupees" may stand for 15 thousand
        return None
    return str(int(total)), end


def _amounts(text: str, said: str) -> set[str]:
    together = _APART.sub(lambda m: m[0] if m[1] == m[2] else f"{m[1]},{m[2]}", text)
    tokens = _tokens(together)
    without_dates: list[str] = []
    i = 0
    while i < len(tokens):  # "15,000 rupees on December 18th"
        day = _day_at(tokens, i)
        if day is None:
            without_dates.append(tokens[i])
        i = i + 1 if day is None else day[1]
    return _values(without_dates, _amount_at)


# ---------- dates ----------

_MONTHS = {name: month for name, month in readback._MONTHS.items() if name.isascii()}


def _day_number(tokens: _Tokens, i: int) -> tuple[int, int] | None:
    """ "13", "13th", "thirteen", "thirteenth", "twenty first"."""
    word = _at(tokens, i)
    if word in readback._ORDINALS:
        return readback._ORDINALS[word], i + 1
    unit = readback._ORDINALS.get(_at(tokens, i + 1), 0)
    if word in readback._TENS and 1 <= unit <= 9:
        return readback._TENS[word] + unit, i + 2
    number = _below_100(tokens, i)
    if number is not None and word[:1].isdigit() and _at(tokens, i + 1) in ("st", "nd", "rd", "th"):
        return number[0], i + 2
    return number


def _day_at(tokens: _Tokens, i: int) -> tuple[tuple[int, int, int | None], int] | None:
    """(day, month, year), and where it ends: "the 13th of January", "Jan. 13, 2027", "March, 13th"."""
    month = _MONTHS.get(_at(tokens, i))
    if month is None:
        number = _day_number(tokens, i)
        if number is None:
            return None
        day, at = number
        at += _at(tokens, at) == ","
        at += _at(tokens, at) == "of"
        month, end = _MONTHS.get(_at(tokens, at)), at + 1
        if month is None:
            return None
    else:
        at = i + 1 + (_at(tokens, i + 1) == ".")
        at += _at(tokens, at) == ","
        number = _day_number(tokens, at + (_at(tokens, at) == "the"))
        if number is None:
            return None
        day, end = number
    at = end + (_at(tokens, end) in (",", "of"))
    if readback._YEAR.fullmatch(_at(tokens, at)):
        return (day, month, int(tokens[at])), at + 1
    return (day, month, None), end


def _dates(text: str, said: str) -> set[str]:
    """A date without its year is one of the said year. Without its month it is no date."""
    spoken = date.fromisoformat(said)
    text, in_digits = readback._numeric_dates(text, [spoken])  # 13/01/2027
    left = iter([(one.day, one.month or 0, one.year) for one in in_digits])

    def date_at(tokens: _Tokens, i: int) -> tuple[str, int] | None:
        found = (next(left), i + 1) if tokens[i] == readback.DATE else _day_at(tokens, i)
        if found is None:
            return None
        (day, month, year), end = found
        try:
            return date(year or spoken.year, month, day).isoformat(), end
        except ValueError:  # 30 February: its parts are left over
            return None

    def left_over(token: str) -> bool:
        return _left_over(token) or token in ("second", readback.DATE) or (token in _MONTHS and token != "may")

    return _values(_tokens(text), date_at, left_over)


# ---------- times ----------

_DASH_TIME = re.compile(r"(?<![\w.,:-])(0?[1-9]|1[0-2])-([1-5]\d)(?![\d:-]|[.,]\d)", re.ASCII)  # 9-45
_NO_COLON = re.compile(r"(\d\d?)\.?([0-5]\d)", re.ASCII)  # 415, 4.15
_BEFORE_A_TIME = frozenset({"at", "by", "around", "before", "@"})
_MINUTES = frozenset({"minutes", "minute", "mins", "min"})
_PARTS = {word: part for word, part in readback._PARTS_OF_DAY.items() if word.isascii()}
_OPENS = 8 * 60
"""All said times are from 08:00 to 19:55, so without a part of the day every clock time stands for one time."""


def _hour(tokens: _Tokens, i: int) -> tuple[int, int] | None:
    number = _below_100(tokens, i)
    return number if number is not None and 1 <= number[0] <= 12 else None


def _to_or_past(tokens: _Tokens, i: int) -> tuple[int, int] | None:
    """ "ten past six", "25 minutes to 6 o'clock" -> minutes since midnight or noon. "9 to 11" and "from 5 to 6" can be
    two hours."""
    word = _at(tokens, i)
    count = {"quarter": (15, i + 1), "half": (30, i + 1)}.get(word) or _below_100(tokens, i)
    if count is None or not 1 <= count[0] <= 59 or _at(tokens, i - 1) in ("from", "between", "to", "past"):
        return None
    minutes, at = count
    counted = _at(tokens, at) in _MINUTES
    at += counted
    way, hour = _at(tokens, at), _hour(tokens, at + 1)
    if way not in ("to", "past") or hour is None or (word == "half" and way == "to"):
        return None
    if way == "to" and minutes <= 12 and minutes not in (5, 10) and not counted:
        return None
    return hour[0] % 12 * 60 + (minutes if way == "past" else -minutes), hour[1]


def _hour_and_minutes(tokens: _Tokens, i: int) -> tuple[int, int, int] | None:
    """ "4:15", "4 15", "415", "four fifteen", "4 fifteen", "seven oh five", "9": hour, minutes, end. Those without a
    colon only where a time is named: after "at", or before "in the morning"."""
    word, after = _at(tokens, i), _at(tokens, i + 1)
    if after == ":" and re.fullmatch(r"\d\d?", word, re.ASCII):
        minutes = _at(tokens, i + 2)
        end = i + 3 + 2 * (_at(tokens, i + 3) == ":" and _at(tokens, i + 4) == "00")
        good = int(word) < 24 and re.fullmatch(r"[0-5]\d", minutes, re.ASCII) is not None
        return (int(word), int(minutes), end) if good else None
    no_colon = _NO_COLON.fullmatch(word)
    if no_colon is not None:
        good = 1 <= int(no_colon[1]) < 24 and _named(tokens, i, i + 1)
        return (int(no_colon[1]), int(no_colon[2]), i + 1) if good else None
    hour = _hour(tokens, i)
    if hour is None:
        return None
    rest = _below_100(tokens, hour[1])
    if _at(tokens, hour[1]) in ("oh", "o"):
        rest = _below_100(tokens, hour[1] + 1)
        rest = rest if rest is not None and rest[0] <= 9 else None
    elif rest is not None and not (10 <= rest[0] <= 59 or re.fullmatch(r"0\d", _at(tokens, hour[1]), re.ASCII)):
        rest = None
    if rest is not None and _at(tokens, rest[1]) != "oclock":
        return (hour[0], rest[0], rest[1]) if _named(tokens, i, rest[1]) else None
    alone = _at(tokens, i - 1) not in ("to", "past", "pass", "passed", "till", "until", "after")  # "tend to 6"
    return (hour[0], 0, hour[1]) if alone and _named(tokens, i, hour[1]) else None


def _named(tokens: _Tokens, start: int, end: int) -> bool:
    before = start - 1
    while _at(tokens, before) in (",", "about"):
        before -= 1
    following = next((token for token in tokens[end : end + 4] if token in _PARTS or _left_over(token)), "")
    return _at(tokens, before) in _BEFORE_A_TIME or following in _PARTS or following == "oclock"


def _clock_at(tokens: _Tokens, i: int) -> tuple[str, int] | None:
    counted = _to_or_past(tokens, i)
    if counted is not None:
        minutes, end = counted
        found = ((minutes % 720) // 60 or 12, minutes % 60, end)
    else:
        time = _hour_and_minutes(tokens, i)
        if time is None:
            return None
        found = time
    return f"{found[0]:02}:{found[1]:02}", found[2] + (_at(tokens, found[2]) == "oclock")


def _on_the_day(clock: str, parts: set[str]) -> str | None:
    """The time on a 24-hour clock. None: "16:15 in the morning", "12 at night"."""
    hour, minutes = int(clock[:2]), readback._minutes(clock)
    if len(parts) > 1 or (hour > 12 and "am" in parts) or (hour == 12 and "night" in parts):
        return None
    if 1 <= hour <= 12:
        minutes %= 720
        if parts:  # "5:50 tonight" is never in the early morning here
            minutes += 0 if "am" in parts else 720
        elif minutes < _OPENS:
            minutes += 720
    return f"{minutes // 60:02}:{minutes % 60:02}"


def _times(text: str, said: str) -> set[str]:
    tokens = _tokens(_DASH_TIME.sub(r"\1:\2", text))
    clocks = _values(tokens, _clock_at)
    noon = [i for i, token in enumerate(tokens) if token == "noon" and _at(tokens, i - 1) != "after"]
    if noon and not any(_left_over(token) for token in tokens):
        clocks = {"12:00"}
    parts = {
        _PARTS[token]
        for i, token in enumerate(tokens)
        if token in _PARTS and (_at(tokens, i - 1), token) != ("i", "am")
    }
    if parts == {"pm", "night"}:  # "this evening at 9:30 tonight"
        parts = {"night"}
    values = {_on_the_day(clock, parts) for clock in clocks}
    return set() if None in values else {value for value in values if value is not None}


# ---------- the answer ----------

_READERS = {"amount": _amounts, "date": _dates, "time": _times}


def score(text: str, kind: Kind, said: str) -> Heard:
    """What was heard of the value `said`: rupees ("15000"), YYYY-MM-DD or HH:MM."""
    values = _READERS[kind](" ".join(readback._plain(text).split()), said) if len(text) <= MAX_READ else set()
    if len(values) != 1:
        return Heard(Verdict.LOST, None)
    value = values.pop()
    return Heard(Verdict.RIGHT if value == said else Verdict.WRONG, value)
