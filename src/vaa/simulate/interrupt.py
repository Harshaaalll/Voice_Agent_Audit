"""Cuts a bot's reply off just before it says an amount, and reads whether a line states one amount (D-028).

Plain code, no language model. All reading of amounts is done by `readback`. Replies come from a bot we do not trust:
like `read_back`, this looks at the first `MAX_READ` characters only, and a long reply does not make it slow.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple

from vaa.simulate.readback import (
    _DIGIT_WORDS,
    _MONEY_AFTER,
    _MONEY_BEFORE,
    _MONTHS,
    _NOT_THE_DETAIL,
    _TIMES,
    _TOKEN,
    MAX_READ,
    Pair,
    Reading,
    _amounts,
    _marks_a_time,
    _number,
    _plain,
    _small,
    read_back,
)

CUTTER_VERSION = "cutter-v1"
"""Change it with every change of where a reply is cut, or of what counts as said."""
MIN_HEARD = 3
"""Words. After fewer, the customer could not know what the bot was talking about."""
_NEAR = 24
"""Words before a word that can change how its amount is read, with a wide margin."""
_STARTS = 4
"""Reading may start in the middle of a date. Then one of a few other starts does not."""
_LONGEST_AMOUNT = 14
"""Words, as in "nine crore ninety nine lakh ninety nine thousand nine hundred and ninety nine"."""
_MONEY = _MONEY_BEFORE | _MONEY_AFTER
_WORD = re.compile(r"\S+")
_THREE = re.compile(r"\d{3}(?!\d)")
_GROUP = re.compile(r"\W?\d{1,3}")


class Cut(NamedTuple):
    """`heard + unheard` is the whole reply."""

    heard: str
    """Without white space at its end."""
    unheard: str


def amount_pair(amount: str) -> Pair:
    """For one amount. No bot says the other one."""
    return Pair("amount", amount, "-1")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_plain(text))


def _first_amount_word(text: str, words: Sequence[tuple[int, int]], pair: Pair) -> int | None:
    """The first word after which `read_back` finds something. Reading from the start after every word would take
    seconds for a long reply, so only the words nearby are read; what they show is checked from the start."""
    for index, (_, end) in enumerate(words):
        if end > MAX_READ:
            return None
        first = max(0, index - _NEAR)
        starts = range(first, first + (_STARTS if first else 1))
        if any(read_back(text[words[start][0] : end], pair) is Reading.NONE for start in starts):
            continue
        if not first or read_back(text[:end], pair) is not Reading.NONE:
            return index
    return None


def _amount_start(text: str, words: Sequence[tuple[int, int]], index: int) -> int:
    """Where the amount that `words[index]` is part of begins: at "four" in "four thousand", not at "thousand"."""
    begin, end = words[index]
    last = _tokens(text[begin:end])
    if index and last and last[0] in _MONEY_AFTER and _number(_tokens(text[slice(*words[index - 1])]), 0):
        return _amount_start(text, words, index - 1)  # "250 rupees": only "rupees" shows that it is money
    first = index
    for start in range(index - 1, max(index - _LONGEST_AMOUNT, -1), -1):
        whole = _tokens(text[words[start][0] : end])
        before = len(_tokens(text[words[start][0] : begin]))
        number = _number(whole, 0)
        if number is not None and (number.end > before or len(whole) <= before):  # "50 000" becomes one token
            first = start
    if first == index and last and last[0] in _TIMES and index:  # "fiften thousand": a number in another spelling
        first -= 1
    while first and _THREE.match(text[slice(*words[first])]) and _GROUP.fullmatch(text[slice(*words[first - 1])]):
        first -= 1  # "4 250"
    if _single_digits(last):  # "four two five zero"
        while first and _single_digits(_tokens(text[slice(*words[first - 1])])):
            first -= 1
    return first


def _single_digits(tokens: Sequence[str]) -> bool:
    digits = [token for token in tokens if token[0].isalnum()]
    return bool(digits) and all(one in _DIGIT_WORDS or (len(one) == 1 and one.isdigit()) for one in digits)


def _ends_with_currency(word: str) -> bool:
    named = [token for token in _tokens(word) if token == "₹" or token[0].isalnum()]
    return bool(named) and named[-1] in _MONEY


# ---------- spoken short forms: "forty-two fifty", "four thousand two fifty" ----------

_JOINED = re.compile(r"(?<=[^\W\d_])-(?=[^\W\d_])")
"""A hyphen between letters, as in "four-thousand-two-hundred"."""
_MOST_PARTS = 9
_JOINS = frozenset({",", "and", "aur", "और"})


class _Part(NamedTuple):
    """A piece of a number: "forty-two", or a multiplier."""

    start: int
    end: int
    value: int
    times: bool
    digits: bool


def _parts(tokens: Sequence[str]) -> list[list[_Part]]:
    """The pieces that stand next to each other, row by row."""
    rows: list[list[_Part]] = [[]]
    i = 0
    while i < len(tokens):
        word, row, part = tokens[i], rows[-1], None
        times = 1000 if word == "grand" else _TIMES.get(word, 0)
        if times in (100, 1000):
            part = _Part(i, i + 1, times, True, False)
        elif word == "oh":
            part = _Part(i, i + 1, 0, False, False)
        else:
            number = _small(tokens, i)
            if number is not None and not number.ordinal and number.value.is_integer():
                part = _Part(i, number.end, int(number.value), False, number.digits)
        if part is not None:
            row.append(part)
            i = part.end
            continue
        if row and not (word == "," or (word in _JOINS and row[-1].times)):
            rows.append([])
        i += 1
    return rows


def _loosely(parts: Sequence[_Part]) -> str:
    """The digits that the pieces give one after another: 42, 50 is 4250, and so is 4, thousand, 2, 50."""
    for times, zeros in ((1000, 3), (100, 2)):
        at = next((i for i, part in enumerate(parts) if part.times and part.value == times), None)
        if at is not None:
            head, after = _loosely(parts[:at]), parts[at + 1 :]
            rest = _loosely(after)
            if times == 100 and head and len(rest) > zeros:  # "one hundred sixteen forty": 11640
                return head + str(after[0].value).zfill(zeros) + _loosely(after[1:])
            return head + rest.zfill(zeros) if head and len(rest) <= zeros else ""
    return "".join(str(part.value) for part in parts)


def _short_form(tokens: Sequence[str], amount: str) -> int | None:
    """Where this amount is said in short, or None. Only pieces that give exactly this amount count, so other numbers
    never do; a time, a day or a number of days does not either. Pieces in digits count only as a whole row."""
    for row in _parts(tokens):
        for first in range(len(row)):
            for last in range(first + 1, min(first + _MOST_PARTS, len(row))):
                some = row[first : last + 1]
                if any(part.digits for part in some) and len(some) < len(row):
                    continue
                after = tokens[some[-1].end] if some[-1].end < len(tokens) else ""
                if after in _MONTHS or after in _NOT_THE_DETAIL or after == ":" or _marks_a_time(after):
                    continue
                if _loosely(some) == amount:
                    return some[0].start
    return None


def _short_form_word(text: str, words: Sequence[tuple[int, int]], pair: Pair) -> int | None:
    """The word with which a short form of the amount begins."""
    tokens, word_of = [], []
    for index, (start, end) in enumerate(words):
        if end > MAX_READ:
            break
        found = _tokens(_JOINED.sub(" ", text[start:end]))
        tokens += found
        word_of += [index] * len(found)
    at = _short_form(tokens, pair.right)
    return None if at is None else word_of[at]


# ---------- the cut, and what a line states ----------


def cut_before_amount(text: str, pair: Pair) -> Cut | None:
    """What the customer still heard when they cut in just before the first amount, and what they did not. None when no
    amount is said, or when too little would be heard."""
    words = [match.span() for match in _WORD.finditer(text)]
    found = None if read_back(text, pair) is Reading.NONE else _first_amount_word(text, words, pair)
    short = _short_form_word(text, words, pair)
    if found is None and short is None:
        return None
    index = len(words) if found is None else _amount_start(text, words, found)
    index = index if short is None else min(index, short)
    while index and _ends_with_currency(text[slice(*words[index - 1])]):
        index -= 1
    heard = [word for word in words[:index] if any(c.isalnum() for c in text[slice(*word)])]
    if len(heard) < MIN_HEARD:
        return None
    end = words[index - 1][1]
    return Cut(text[:end], text[end:])


class Stated(StrEnum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"
    """An amount may have been said, but our reader cannot tell which one. Also a spoken short form of the amount."""


def states(text: str, amount: int | float) -> Stated:
    """Does this line say this amount? Another amount that can be read is a clear no; `read_back` calls that unclear."""
    if not abs(amount) < 10**10:  # the reader rounds longer numbers
        return Stated.UNCLEAR
    value = f"{amount:.10g}"
    said, unclear, _ = _amounts(_plain(text), amount_pair(value))
    if any(one.value == value for one in said):
        return Stated.YES
    if unclear or len(text) > MAX_READ:
        return Stated.UNCLEAR
    loose = _JOINED.sub(" ", text)
    short = _short_form(_tokens(loose), value) is not None
    if not short and loose != text:  # "one-lakh-twenty-thousand"
        short = any(one.value == value for one in _amounts(_plain(loose), amount_pair(value))[0])
    return Stated.UNCLEAR if short else Stated.NO
