"""The few places where Python and JavaScript read the same text or number differently.

The rules exist twice (here and in `web/src/engine`) and must agree, so text and numbers from the bot go through here:
- `\\s` is Unicode in JavaScript while `\\w`, `\\d` and `\\b` are ASCII, also with ignore-case;
- `.` stops at four line ends, `$` matches only at the very end;
- text is counted in UTF-16 units, so an emoji counts as two;
- `Number(x)` and `String(x)` accept anything.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

SPACE = (
    "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
MISSING: Any = object()
"""JavaScript's undefined: the value of a key that is not there."""

_TOKEN = re.compile(r"\\.|\[\^?|[\].$]", re.DOTALL)
_ASTRAL = re.compile("[\U00010000-\U0010ffff]")
_ASTRALS = re.compile("[\U00010000-\U0010ffff]+")
_SPACES = re.compile(f"[{SPACE}]+")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_RADIX = {"0x": 16, "0o": 8, "0b": 2}


def pattern(source: str, *, ignore_case: bool = True) -> re.Pattern[str]:
    """Compile a JavaScript regular expression (no `u` flag) so that it matches the same text here."""
    in_class = False

    def translate(match: re.Match[str]) -> str:
        nonlocal in_class
        token = match[0]
        if token == r"\s":
            return SPACE if in_class else f"[{SPACE}]"
        if token.startswith("["):
            in_class = True
        elif token == "]":
            in_class = False
        elif not in_class and token == ".":
            return "[^\n\r\u2028\u2029]"
        elif not in_class and token == "$":
            return r"\Z"
        return token

    return re.compile(_TOKEN.sub(translate, source), re.ASCII | (re.IGNORECASE if ignore_case else 0))


def length(text: str) -> int:
    """`text.length`: the number of UTF-16 units."""
    return len(text) if text.isascii() else len(text) + sum(map(len, _ASTRALS.findall(text)))


def units(text: str) -> str:
    """The text with every character outside the first Unicode plane written as its two UTF-16 units."""

    def split(match: re.Match[str]) -> str:
        code = ord(match[0]) - 0x10000
        return chr(0xD800 + (code >> 10)) + chr(0xDC00 + (code & 0x3FF))

    return text if text.isascii() else _ASTRAL.sub(split, text)


def one_space(text: str) -> str:
    """`text.replace(/\\s+/g, " ")`."""
    return _SPACES.sub(" ", text)


def is_number(value: object) -> bool:
    """A JSON number. True and False are not."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def to_number(value: Any) -> float:
    """`Number(value)` for a value read from JSON."""
    if isinstance(value, bool | int | float):
        return _to_float(value)
    if value is None:
        return 0.0
    if isinstance(value, list | tuple):
        value = to_text(value)
    if not isinstance(value, str):
        return math.nan
    text = value.strip(SPACE)
    if not text:
        return 0.0
    if text in ("Infinity", "+Infinity", "-Infinity"):
        return float(text)
    if _DECIMAL.fullmatch(text):
        return float(text)
    base = _RADIX.get(text[:2].lower())
    digits = text[2:]
    if base and digits and digits.isascii() and digits.isalnum():
        try:
            return _to_float(int(digits, base))
        except ValueError:
            pass
    return math.nan


def number_text(value: float) -> str:
    """`String(value)` for a number: 90 and not 90.0."""
    number = _to_float(value)
    if math.isnan(number):
        return "NaN"
    if math.isinf(number):
        return "Infinity" if number > 0 else "-Infinity"
    if number == 0:
        return "0"
    if 1e-6 <= abs(number) < 1e21:
        return format(Decimal(repr(number)), "f").removesuffix(".0")
    return re.sub(r"e([+-])0+", r"e\1", repr(number)).replace(".0e", "e")


def to_text(value: Any) -> str:
    """`String(value)` for a value read from JSON. No recursion: a bot can send very deep lists."""
    if value is MISSING:
        return "undefined"
    if isinstance(value, list | tuple):
        out: list[str] = []
        waiting = [value]
        while waiting:
            item = waiting.pop()
            if isinstance(item, list | tuple) and item:
                waiting.extend(reversed(item))
            else:
                out.append("" if item is None or isinstance(item, list | tuple) else to_text(item))
        return ",".join(out)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return number_text(value)
    return value if isinstance(value, str) else "[object Object]"


def holds_text(value: Any, wanted: str) -> bool:
    """Is `wanted` in any text or key inside a JSON value? No recursion."""
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, str):
            if wanted in item:
                return True
        elif isinstance(item, Mapping):
            waiting.extend(item.keys())
            waiting.extend(item.values())
        elif isinstance(item, list | tuple):
            waiting.extend(item)
    return False


def round_half_up(value: float) -> int:
    """`Math.round`: a half goes up. Python's round() goes to the even neighbour."""
    low = math.floor(value)
    return low + 1 if value - low >= 0.5 else low
