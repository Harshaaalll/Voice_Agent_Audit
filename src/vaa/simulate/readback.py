"""Reads whether a bot repeated one detail (an amount, a date or a time), and which of two values it said.

Plain code, no language model. It knows digits ("₹1,50,000", "15k", "15/12", "19:00"), English number words, and Hindi
ones in both scripts ("pandrah hazaar", "saadhe teen baje", "तेरह तारीख"). A Hindi number word counts only next to
hazaar, baje, tareekh or a month, because "do", "saath" or "teen" are ordinary words too. Dates are found first, so that
the 8 of "December 8 in the evening" is not taken for a time. "Not X but Y" says Y. What looks like the detail but
cannot be read, or is a third value, is "unclear", never "none". Only `read_reply` can tell that a third value is the
detail. Replies come from a bot we do not trust: only the first `MAX_READ` characters are read.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Literal, NamedTuple

from vaa.checks.text_rules import amounts_in
from vaa.simulate.sentence_about import About, Sentence, sentences

READER_VERSION = "readback-v2"
"""Change it with every change of what `read_back` reads: the callers react to it, so saved calls would no longer fit.
What only `read_reply` reads is part of `READBACK_CALLER_VERSION`."""
MAX_READ = 5000

Kind = Literal["amount", "date", "time"]


class Reading(StrEnum):
    RIGHT = "right"
    WRONG = "wrong"
    BOTH = "both"
    UNCLEAR = "unclear"
    """The bot seems to repeat the detail, but we cannot tell which value it said, or it is a third one."""
    OTHER = "other"
    """Only from `read_reply`: one clear value of the detail, neither the right nor the wrong one."""
    NONE = "none"


CLEAR = frozenset({Reading.RIGHT, Reading.WRONG, Reading.BOTH, Reading.OTHER})


@dataclass(frozen=True, slots=True)
class Pair:
    """The two values of one detail: rupees ("15000"), a date (YYYY-MM-DD) or a time on a 24-hour clock (HH:MM)."""

    kind: Kind
    right: str
    wrong: str
    known: tuple[str, ...] = ()
    """Other values of this kind that the bot may name without repeating the detail: what is due, the day, the hour."""


# ---------- words ----------

_ONES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_TEENS = (
    *("eleven", "twelve", "thirteen", "fourteen", "fifteen"),
    *("sixteen", "seventeen", "eighteen", "nineteen"),
)
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fourty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_ENGLISH = {word: number for number, word in enumerate((*_ONES, *_TEENS))} | _TENS
_ORDINALS = {
    word: number
    for number, word in enumerate(
        (
            *("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"),
            *("eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth"),
            *("eighteenth", "nineteenth", "twentieth"),
        ),
        start=1,
    )
} | {"thirtieth": 30}


HINDI = {
    1: "ek एक",
    2: "do दो",
    3: "teen तीन",
    4: "chaar चार",
    5: "paanch पांच",
    6: "chhe chah cheh छह छः छे",
    7: "saat सात",
    8: "aath aat आठ",
    9: "nau नौ",
    10: "das dus दस",
    11: "gyarah gyara giyarah ग्यारह",
    12: "barah bara बारह",
    13: "terah tera तेरह",
    14: "chaudah chauda choudah चौदह",
    15: "pandrah pandra pandhrah पंद्रह पन्द्रह",
    16: "solah sola सोलह",
    17: "satrah satra सत्रह सतरह",
    18: "atharah athara अठारह अट्ठारह",
    19: "unnees उन्नीस",
    20: "bees बीस",
    21: "ikkees इक्कीस",
    22: "baees baais बाईस बाइस",
    23: "teis teyis तेईस तेइस",
    24: "chaubees चौबीस",
    25: "pachees पच्चीस पचीस",
    26: "chhabbees छब्बीस",
    27: "sattaees सत्ताईस सत्ताइस",
    28: "atthaees अट्ठाईस अट्ठाइस अठाईस अठाइस",
    29: "untees unattees उनतीस उन्तीस",
    30: "tees तीस",
    31: "ikattees iktees इकतीस इकत्तीस",
    32: "battees बत्तीस",
    33: "taintees tentees तैंतीस",
    34: "chauntees चौंतीस",
    35: "paintees पैंतीस",
    36: "chhattees छत्तीस",
    37: "saintees सैंतीस",
    38: "adtees artees अड़तीस",
    39: "untaalees unchaalees उनतालीस",
    40: "chaalees चालीस",
    41: "iktaalees इकतालीस",
    42: "bayaalees बयालीस",
    43: "taintaalees तैंतालीस",
    44: "chavaalees चवालीस",
    45: "paintaalees पैंतालीस",
    46: "chhiyaalees छियालीस",
    47: "saintaalees सैंतालीस",
    48: "adtaalees अड़तालीस",
    49: "unchaas उनचास",
    50: "pachaas पचास",
    51: "ikyaavan इक्यावन",
    52: "baavan बावन",
    53: "tirpan तिरपन",
    54: "chauvan चौवन",
    55: "pachpan पचपन",
    56: "chhappan छप्पन",
    57: "sattaavan सत्तावन",
    58: "atthaavan attaavan अट्ठावन अठावन",
    59: "unsath उनसठ",
    60: "saath साठ",
    61: "iksath इकसठ",
    62: "baasath बासठ",
    63: "tirsath tiresath तिरसठ",
    64: "chausath चौंसठ चौसठ",
    65: "painsath पैंसठ",
    66: "chhiyaasath छियासठ",
    67: "sadsath सड़सठ",
    68: "adsath अड़सठ",
    69: "unhattar उनहत्तर",
    70: "sattar सत्तर",
    71: "ikhattar इकहत्तर",
    72: "bahattar बहत्तर",
    73: "tihattar तिहत्तर",
    74: "chauhattar चौहत्तर",
    75: "pachhattar pachahattar पचहत्तर",
    76: "chhihattar छिहत्तर",
    77: "satahattar सतहत्तर",
    78: "athahattar अठहत्तर",
    79: "unaasi उन्यासी उनासी",
    80: "assi अस्सी",
    81: "ikyaasi इक्यासी",
    82: "bayaasi बयासी",
    83: "tiraasi तिरासी",
    84: "chauraasi चौरासी",
    85: "pachaasi पचासी",
    86: "chhiyaasi छियासी",
    87: "sataasi सत्तासी सतासी",
    88: "athaasi अट्ठासी अठासी",
    89: "navaasi नवासी",
    90: "nabbe नब्बे",
    91: "ikyaanve इक्यानवे",
    92: "baanve बानवे",
    93: "tiraanve तिरानवे",
    94: "chauraanve चौरानवे",
    95: "pachaanve पचानवे",
    96: "chhiyaanve छियानवे",
    97: "sattaanve सत्तानवे",
    98: "atthaanve अट्ठानवे अठानवे",
    99: "ninyaanve निन्यानवे",
}
"""One spelling stands for all that `fold` makes the same: "pachees", "pachis", "pachchis"."""
_DOUBLED = re.compile(r"(.)\1+")
_CH = re.compile(r"(?:ch+)+")
_NUKTA = "\u093c"


def fold(word: str) -> str:
    """Hindi in our letters has no fixed spelling: long and short vowels, double letters and w or v are the same here.
    A last "h" stays: saat is 7, saath is 60. In Hindi script the dot below and the two nasal signs are the same."""
    if not word.isascii():
        return unicodedata.normalize("NFC", word).replace(_NUKTA, "").replace("\u0901", "\u0902")
    if len(word) > 20:
        return word
    word = word.replace("ee", "i").replace("oo", "u").replace("w", "v")
    return _DOUBLED.sub(r"\1", _CH.sub("ch", _DOUBLED.sub(r"\1", word)))


_HINDI = {fold(word): number for number, words in HINDI.items() for word in words.split()}
_WHOLE_AND_PART = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "adhai": 2.5, "डेढ": 1.5, "ढाई": 2.5, "अढाई": 2.5}
_PART = {"sadhe": 0.5, "sade": 0.5, "sava": 0.25, "paune": -0.25, "साढे": 0.5, "सवा": 0.25, "पौने": -0.25}
_NOT_A_NUMBER = frozenset({"at", "sat"})
"""English words that look like aath and saat."""


def _hindi(word: str) -> int | None:
    return None if word in _NOT_A_NUMBER else _HINDI.get(fold(word))


_TIMES = {
    **dict.fromkeys(("hundred", "sau", "सौ"), 100),
    **dict.fromkeys(("thousand", "k", "hazaar", "hazar", "hajaar", "hajar", "हजार"), 1000),
    **dict.fromkeys(("lakh", "lakhs", "lac", "lacs", "लाख"), 100_000),
    **dict.fromkeys(("crore", "crores", "करोड"), 10_000_000),
}
_MONEY_BEFORE = frozenset({"₹", "rs", "inr"})
_MONEY_AFTER = frozenset(
    {
        *("rupees", "rupee", "rupaye", "rupay", "rupaiye", "rupiya", "rupaya", "rs", "inr"),
        *("रुपये", "रुपए", "रूपये", "रूपए", "रुपया", "रुपयों"),
    }
)
_MONTH_NAMES = (
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
)
_MONTHS = {
    **{name: number for number, name in enumerate(_MONTH_NAMES, start=1)},
    **{name[:3]: number for number, name in enumerate(_MONTH_NAMES, start=1)},
    **{"sept": 9, "janvari": 1, "janwari": 1, "farvari": 2, "sitambar": 9, "navambar": 11, "disambar": 12},
    **{"जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8},
    **{"सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12},
}
_ALSO_WORDS = frozenset({"may", "march", "mar", "jan"})
"""Months that are common words or names too: alone they say nothing about a date."""
_DAY_WORDS = frozenset({"tareekh", "tarikh", "taareekh", "tareek", "tarik", "तारीख"})
_WEEKDAYS = frozenset({"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"})
_CLOCK_WORDS = frozenset({"baje", "bajey", "bje", "oclock", "बजे"})
_PARTS_OF_DAY = {
    **dict.fromkeys(("am", "morning", "subah", "subha", "savere", "सुबह", "सवेरे"), "am"),
    **dict.fromkeys(("pm", "afternoon", "evening", "noon"), "pm"),
    **dict.fromkeys(("dopahar", "dopeher", "shaam", "sham", "शाम", "दोपहर"), "pm"),
    **dict.fromkeys(("night", "tonight", "raat", "रात"), "night"),
}
_EITHER = frozenset({"or", "ya", "या"})
_OR = _EITHER | {"and", "aur", "to", "se", "-", "/", "और", "से"}
_NOT_THE_DETAIL = frozenset(
    {
        *("day", "days", "minute", "minutes", "min", "mins", "hour", "hours", "week", "weeks", "month", "months"),
        *("year", "years", "percent", "%", "din", "mahine", "ghante", "minat", "times", "seconds"),
        *("दिन", "दिनों", "मिनट", "घंटे", "घंटों", "हफ्ते", "महीने", "महीनों", "साल", "प्रतिशत"),
    }
)
"""After a number: it counts something else."""
_NO_NUMBER_BEFORE = frozenset(
    {
        *("a", "few", "some", "several", "many", "the", "in", "of", "by", "this", "next", "before", "until", "till"),
        *("on", "for", "early", "late", "mid", "end", "last", "and", "or", "per", "kuch", "kai", "kitne", "is", "agle"),
        *("ke", "ki", "ka", "ko", "se", "tak", "mein", "what", "which", "kaunse", "since", "from", "every", "ek", "to"),
        *("कुछ", "कई", "कितने", "के", "की", "का", "को", "से", "तक", "में", "या", "और", "इस", "अगले"),
    }
)
"""Ordinary words before "thousand", "baje" or a month. Any other word there may be a number we do not know."""
_KO = frozenset({"ko", "को"})
_NO_AFTER = frozenset({"nahi", "nahin", "nahee", "नहीं", "नही"})
_NOW = frozenset({"now", "currently", "current", "abhi", "अभी"})
_BAJKAR = "bajkar"


# ---------- numbers in a text ----------

_TOKEN = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?|[^\s\d!-/:-@\[-`{-~₹।…]+|\S")
_DASH = re.compile("[\u2010-\u2015]")
_OCLOCK = re.compile(r"\bo\s?['\u2019]?\s?clock\b")
_AM_PM = re.compile(r"\b([ap])\.\s?m\b\.?")
_NOT_THE_DETAIL_AT_ALL = re.compile(r"\b24\s?[/x*]\s?7\b|\b18[06]0[ -]\d{3,4}[ -]\d{3,4}\b")
"""Always open; a free phone number."""
_THOUSANDS_APART = re.compile(r"(?<=\d)[ _](?=000\b)")  # 50 000
_HOUR_H = re.compile(r"\b(\d{1,2})h(\d\d)\b")  # 17h50
_BAJ_KAR = re.compile(r"\bbaj\s?(?:kar|ke)\b|बज\s?(?:कर|के)(?=\s)")
_MONTH_WORD = "|".join(sorted((name for name in _MONTHS if name.isascii()), key=len, reverse=True))
_DAY_MONTH = re.compile(  # 30-Dec, 30/Dec/2026, 30-Dec-26
    rf"(?<![\w.,/-])(\d{{1,2}}(?:st|nd|rd|th)?)([-/.])({_MONTH_WORD})(?:\2(?:20)?(\d\d)(?!\d))?(?![a-z])"
)
_MONTH_DAY = re.compile(rf"\b({_MONTH_WORD})[-/](\d{{1,2}})(?!\d)(?:[-/](?=20\d\d\b))?")
DATE = "\ue000"
"""Stands for a date that was found. A bot cannot say it."""


def _plain(text: str) -> str:
    """Small letters and ASCII digits, with one way to write what can be written in several."""
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text[:MAX_READ]).lower()
    text = unicodedata.normalize("NFC", text).replace(_NUKTA, "").replace("\u0901", "\u0902").replace(DATE, " ")
    text = _DASH.sub("-", text.replace("\u200c", "").replace("\u200d", ""))
    text = _NOT_THE_DETAIL_AT_ALL.sub(" ", _AM_PM.sub(r"\1m", _OCLOCK.sub("oclock", text)))
    text = _HOUR_H.sub(r"\1:\2", _THOUSANDS_APART.sub("", _BAJ_KAR.sub(_BAJKAR, text)))
    text = _DAY_MONTH.sub(lambda m: f"{m[1]} {m[3]}" + (f" 20{m[4]}" if m[4] else ""), text)
    return _MONTH_DAY.sub(r"\1 \2 ", text)


class _Number(NamedTuple):
    start: int
    end: int
    value: float
    times: int = 0
    """The last multiplier in it (1000 in "15 thousand"); 0: none."""
    hindi: bool = False
    ordinal: bool = False
    digits: bool = False
    """One token of digits."""


def _at(tokens: Sequence[str], index: int) -> str:
    return tokens[index] if 0 <= index < len(tokens) else ""


def _is_digits(token: str) -> bool:
    return token[:1].isascii() and token[:1].isdigit()


def _small(tokens: Sequence[str], i: int) -> _Number | None:
    """One number without a multiplier: "15,000", "twenty-five", "21st", "saadhe teen"."""
    word = _at(tokens, i)
    if _is_digits(word):
        ordinal = _at(tokens, i + 1) in ("st", "nd", "rd", "th")
        return _Number(i, i + 1 + ordinal, float(word.replace(",", "")[:20]), ordinal=ordinal, digits=True)
    if word in _TENS:
        after = i + 2 if _at(tokens, i + 1) == "-" else i + 1
        unit = _at(tokens, after)
        if 1 <= _ENGLISH.get(unit, 0) <= 9:
            return _Number(i, after + 1, _TENS[word] + _ENGLISH[unit])
        if 1 <= _ORDINALS.get(unit, 0) <= 9:
            return _Number(i, after + 1, _TENS[word] + _ORDINALS[unit], ordinal=True)
    if word in _ENGLISH:
        return _Number(i, i + 1, _ENGLISH[word])
    if word in _ORDINALS:
        return _Number(i, i + 1, _ORDINALS[word], ordinal=True)
    hindi = _hindi(word)
    if hindi is not None:
        return _Number(i, i + 1, hindi, hindi=True)
    folded = fold(word)
    if folded in _WHOLE_AND_PART:
        return _Number(i, i + 1, _WHOLE_AND_PART[folded], hindi=True)
    part = _PART.get(folded)
    if part is not None:
        whole = _at(tokens, i + 1)
        if whole in _TIMES and part == 0.25:  # sawa lakh
            return _Number(i, i + 1, 1.25, hindi=True)
        number = _hindi(whole) or (int(whole) if whole.isdigit() and len(whole) <= 2 else None)
        if number:
            return _Number(i, i + 2, number + part, hindi=True)
    return None


def _may_be_a_word(tokens: Sequence[str], number: _Number) -> bool:
    """A Hindi number that alone may be no number: all of them in our letters, and "दो" (give)."""
    return number.hindi and (tokens[number.start].isascii() or tokens[number.start] == "दो")


def _belongs_to_a_date_or_time(tokens: Sequence[str], number: _Number) -> bool:
    after = _at(tokens, number.end)
    return number.ordinal or after == ":" or after in _MONTHS or after in _DAY_WORDS or _marks_a_time(after)


def _marks_a_time(word: str) -> bool:
    return word in _CLOCK_WORDS or word in ("am", "pm", _BAJKAR)


def _number(tokens: Sequence[str], i: int) -> _Number | None:
    """The longest number that starts here: "one lakh twenty thousand five hundred"."""
    part = _small(tokens, i)
    if part is None:
        if _at(tokens, i) != "a" or _at(tokens, i + 1) not in _TIMES or _at(tokens, i + 1) == "k":
            return None
        part = _Number(i, i + 1, 1)
    first, total, value, times, end, hindi = part, 0.0, part.value, 0, part.end, part.hindi
    open_part = True
    while not first.ordinal:
        if _at(tokens, end) == "-" and _at(tokens, end + 1) in _TIMES:  # fifty-thousand
            end += 1
        word = _at(tokens, end)
        if open_part and word in _TIMES and (word != "k" or _is_digits(tokens[end - 1])):
            times = _TIMES[word]
            if times == 100:
                value *= 100
            else:
                total, value, open_part = total + value * times, 0.0, False
            end += 1
            continue
        if not times or (open_part and value % 100):
            break
        joined = end + 1 if word in ("and", "aur", "और") else end
        more = _small(tokens, joined)
        if more is None or _belongs_to_a_date_or_time(tokens, more) or (open_part and more.value >= 100):
            break
        if not open_part and more.value >= times:
            break
        value, end, open_part = value + more.value, more.end, True
        hindi = hindi or more.hindi
    return _Number(i, end, round(total + value, 2), times, hindi, first.ordinal, first.digits and end == first.end)


def _numbers(tokens: Sequence[str]) -> list[_Number]:
    found: list[_Number] = []
    i = 0
    while i < len(tokens):
        number = _number(tokens, i)
        if number is None:
            i += 1
        else:
            found.append(number)
            i = number.end
    return found


def _linked(tokens: Sequence[str], number: _Number, following: _Number) -> bool:
    """ "13 or 30 December": the second number shares its unit with the first."""
    return following.start == number.end + 1 and _at(tokens, number.end) in _OR


def _unknown_before(tokens: Sequence[str], i: int) -> bool:
    """The word before a unit is none that we know: maybe a number in another spelling or script."""
    word = _at(tokens, i - 1)
    return word[:1].isalpha() and word not in _NO_NUMBER_BEFORE and word not in _MONEY_BEFORE


def _counts_something_else(tokens: Sequence[str], number: _Number) -> bool:
    after = number.end + (_at(tokens, number.end) == "more")
    if _at(tokens, after) in _OR:  # 5 to 6 days
        other = _small(tokens, after + 1)
        after = after if other is None else other.end
    return _at(tokens, after) in _NOT_THE_DETAIL or _at(tokens, number.start - 1) in ("#", ":", "no")


# ---------- dates ----------


class _Day(NamedTuple):
    day: int
    month: int | None
    year: int | None
    only_a_number: bool = False
    """No month and no word for day: "the 17th"."""


_NUMERIC = re.compile(
    r"(?<![\w/.,-])(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?!\d)"
    r"|(?<![\w/.,₹-])(?<!\d:)(\d{1,2})([/.-])(\d{1,2})(?:\6(\d{4}|\d{2}))?(?![\d/])",
    re.ASCII,
)
_YEAR = re.compile(r"20[2-3]\d", re.ASCII)


def _numeric_dates(text: str, known: Sequence[date]) -> tuple[str, list[_Day]]:
    """2026-12-30, 30/12/2026, 30.12.2026, 30/12. The day comes first; "30-12" and "30.12" can be other things too, so
    they count only when they are one of the `known` dates."""
    found: list[_Day] = []

    def take(match: re.Match[str]) -> str:
        if match[1]:
            days = [_Day(int(match[4]), int(match[3]), int(match[1]))]
        else:
            first, second = int(match[5]), int(match[7])
            year = None if match[8] is None else int(match[8]) % 100 + 2000
            days = [_Day(first, second, year), _Day(second, first, year)]
        days = [one for one in days if 1 <= one.day <= 31 and 1 <= (one.month or 0) <= 12]
        ours = [one for one in days if any(_is(one, value) for value in known)]
        if match[8] is None and not match[1]:
            after = _TOKEN.match(text[match.end() : match.end() + 20].lstrip() or " ")
            word = "" if after is None else after[0]
            if (match[6] != "/" and not ours) or word in _TIMES or word in _NOT_THE_DETAIL or _marks_a_time(word):
                return match[0]  # 10-12 days, 10.30, 7/8 baje
        if not days:
            return match[0]
        found.append((ours or days)[0])
        return f" {DATE} "

    return _NUMERIC.sub(take, text), found


def _is(said: _Day, value: date) -> bool:
    return said.day == value.day and said.month in (None, value.month) and said.year in (None, value.year)


def _take_dates(text: str, known: Sequence[date] = ()) -> tuple[list[str], list[_Day]]:
    """The tokens with `DATE` for every date, and those dates in the same order."""
    text, numeric = _numeric_dates(text, known)
    tokens = _TOKEN.findall(text)
    numbers = [
        number
        for number in _numbers(tokens)
        if not number.times and number.value == int(number.value) and 1 <= number.value <= 31
    ]
    month_at: dict[int, int] = {}  # start of a number -> where its month is
    used: set[int] = set()
    for number in numbers:
        joined = _at(tokens, number.end)
        after = number.end + (joined == "of" or joined in _KO or (joined == "," and number.ordinal))
        if _at(tokens, after) in _MONTHS:
            month_at[number.start] = after
            used.add(after)
    for number in numbers:
        before = number.start - 1
        short = _at(tokens, before) == "." and len(_at(tokens, before - 1)) <= 4  # Dec. 13
        if short or _at(tokens, before) in ("the", "ki", "ke", "की", "के"):
            before -= 1
        a_time = _marks_a_time(_at(tokens, number.end)) or (
            _at(tokens, number.end) == ":" and re.fullmatch(r"\d\d", _at(tokens, number.end + 1))
        )
        if number.start not in month_at and _at(tokens, before) in _MONTHS and before not in used and not a_time:
            month_at[number.start] = before
            used.add(before)
    spans: list[tuple[int, int, _Day]] = []
    following: _Number | None = None
    month_of_next: int | None = None
    for number in reversed(numbers):
        at = month_at.get(number.start)
        month = None if at is None else _MONTHS[tokens[at]]
        if month is None and following is not None and _linked(tokens, number, following):  # 13 or 30 December
            month = month_of_next
        following, month_of_next = number, month
        start, end = number.start, number.end
        a_day = _at(tokens, end) in _DAY_WORDS or _at(tokens, start - 1) in _DAY_WORDS
        in_days = a_day or (number.ordinal and (number.digits or number.value > 3))
        in_days = in_days or (number.digits and _at(tokens, end) in _KO and _at(tokens, start - 1) not in _MONEY_BEFORE)
        if month is None and not in_days:
            continue
        if at is not None:
            start, end = min(start, at), max(end, at + 1)
        end += _at(tokens, end) in _DAY_WORDS
        start -= _at(tokens, start - 1) in _DAY_WORDS
        year_at = end + (_at(tokens, end) == ",")
        year = None
        if month is not None and _YEAR.fullmatch(_at(tokens, year_at)):
            year, end = int(tokens[year_at]), year_at + 1
        spans.append((start, end, _Day(int(number.value), month, year, month is None and not a_day)))
    out: list[str] = []
    days: list[_Day] = []
    i = 0
    left = iter(numeric)
    while i < len(tokens):
        if spans and spans[-1][0] < i:  # it shares a word with the one before
            spans.pop()
        elif spans and spans[-1][0] == i:
            _, i, day = spans.pop()
            out.append(DATE)
            days.append(day)
        else:
            if tokens[i] == DATE:
                days.append(next(left))
            out.append(tokens[i])
            i += 1
    return out, days


# ---------- one reader per kind: the values that were said, and whether something could not be read ----------


class _Said(NamedTuple):
    """One value, and the tokens it stands on."""

    value: str
    """One that is not known starts with "another". Its parts stand between bars; a part that was not said is empty."""
    start: int
    end: int
    sure: bool = True
    """False: it counts something else, is "the 5th" of something, or is the hour of this call."""


class _Found(NamedTuple):
    said: list[_Said]
    unclear: bool
    tokens: Sequence[str]


_DIGIT_WORDS = frozenset(
    {
        *(*_ONES[:10], "oh", "double", "triple", "shunya"),
        *("शून्य", "जीरो", "एक", "दो", "तीन", "चार", "पांच", "छह", "सात", "आठ", "नौ"),
    }
)


def _digit_by_digit(tokens: Sequence[str]) -> bool:
    """ "one five zero zero zero": three single digits in a row or more."""
    row = 0
    for token in tokens:
        if token in _DIGIT_WORDS or (len(token) == 1 and token.isdigit()):
            row += 1
            if row == 3:
                return True
        elif token not in (",", "-"):
            row = 0
    return False


def _is_money(tokens: Sequence[str], number: _Number) -> bool:
    before = _at(tokens, number.start - 1)
    marked = before in _MONEY_BEFORE or (before == "." and _at(tokens, number.start - 2) == "rs")
    return marked or _at(tokens, number.end) in _MONEY_AFTER


def _amounts(text: str, pair: Pair) -> _Found:
    in_digits = set(amounts_in(text))
    tokens, _ = _take_dates(text)
    ours = {float(pair.right), float(pair.wrong)}
    said: list[_Said] = []
    unclear = _digit_by_digit(tokens)
    leads = {value / times for value in ours for times in (100, 1000, 100_000)}
    numbers = _numbers(tokens)
    for index, number in enumerate(numbers):
        value, times = number.value, number.times
        money = _is_money(tokens, number)
        following = numbers[index + 1] if index + 1 < len(numbers) else None
        if following is not None and following.times and value < 100 and _linked(tokens, number, following):
            value, times = value * following.times, following.times
        if number.digits and not money and value not in ours:
            word = tokens[number.start]
            if _YEAR.fullmatch(word) or (len(word) > 7 and word.isdigit()):  # a year, a reference number
                continue
        if times or (number.digits and (value in in_digits or (money and value >= 100))):
            counted = _at(tokens, number.end + (_at(tokens, number.end) == "more")) in _NOT_THE_DETAIL
            said.append(_Said(f"{value:.10g}", number.start, number.end, not counted))
            continue
        something_else = _belongs_to_a_date_or_time(tokens, number) or _counts_something_else(tokens, number)
        if money or (value in leads and not something_else and not _may_be_a_word(tokens, number)):  # "₹15", "fifteen?"
            unclear = True
    used = {i for number in numbers for i in range(number.start, number.end)}
    unclear = unclear or any(
        token in _TIMES and token != "k" and i not in used and _unknown_before(tokens, i)
        for i, token in enumerate(tokens)
    )
    return _without_denied(tokens, said, unclear)


_ABOUT_WHEN = re.compile(r"\b(?:new year|christmas|(?:month|year)[ -]end|end of (?:the|this|next) (?:month|year))\b")
"""A day without its number."""


def _dates(text: str, pair: Pair) -> _Found:
    """A date said without its year or month is filled in when only one of the known dates fits."""
    right, wrong = date.fromisoformat(pair.right), date.fromisoformat(pair.wrong)
    known = [right, wrong, *(date.fromisoformat(value) for value in pair.known)]
    tokens, days = _take_dates(text, known)
    places = [i for i, token in enumerate(tokens) if token == DATE]
    said = [
        _Said(
            next(
                (value.isoformat() for value in known if _is(day, value)),
                f"another|{day.day}|{day.month or ''}|{day.year or ''}",
            ),
            i,
            i + 1,
            not day.only_a_number or _alone(tokens, i + 1),
        )
        for i, day in zip(places, days, strict=True)
    ]
    unclear = _ABOUT_WHEN.search(text) is not None or any(
        number.value in (right.day, wrong.day)
        and not number.times
        and not _may_be_a_word(tokens, number)
        and not number.ordinal
        and not _belongs_to_a_date_or_time(tokens, number)
        and not _counts_something_else(tokens, number)
        and not _is_money(tokens, number)
        for number in _numbers(tokens)
    )
    if not said:
        unclear = unclear or any(token in _WEEKDAYS for token in tokens)
    unclear = unclear or any(
        ((token in _MONTHS and token not in _ALSO_WORDS) or token in _DAY_WORDS)
        and _unknown_before(tokens, i)
        and _small(tokens, i - 1) is None
        for i, token in enumerate(tokens)
    )
    return _without_denied(tokens, said, unclear)


_AFTER_A_DAY = _KO | _OR | {"then", "please", "right", "is", "ok", "okay", "correct", "at", "for", "as", "tak"}


def _alone(tokens: Sequence[str], i: int) -> bool:
    """After a day without its month: "the 17th?", "17th of this month", but not "the 4th floor"."""
    word = _at(tokens, i)
    return not word[:1].isalpha() or word in _AFTER_A_DAY or (word == "of" and "month" in tokens[i + 2 : i + 4])


def _parts_of_day(tokens: Sequence[str], start: int, end: int) -> tuple[str | None, ...]:
    """ "subah" before or "in the morning" after the time, not beyond the sentence or another number. Two of them
    in "ten in the morning or at night"."""
    after = [token for token in tokens[end : end + 6] if token != DATE][:4]
    for token in after:
        if token in _PARTS_OF_DAY:
            return (_PARTS_OF_DAY[token], *_other_part(tokens, tokens.index(token, end) + 1))
        if token in ".!?" or token in _EITHER or token in ("and", "aur", "और") or _is_digits(token):
            break
    for i in range(start - 1, max(start - 5, -1), -1):
        if tokens[i] in ("am", "pm"):  # of the time before this one
            break
        if tokens[i] in _PARTS_OF_DAY:
            return (_PARTS_OF_DAY[tokens[i]],)
        if tokens[i] in ".!?" or _is_digits(tokens[i]):
            break
    return (None,)


def _other_part(tokens: Sequence[str], i: int) -> Iterable[str]:
    if _at(tokens, i) in _EITHER:
        for token in tokens[i + 1 : i + 5]:
            if token in _PARTS_OF_DAY:
                yield _PARTS_OF_DAY[token]
            elif token in ("in", "at", "the"):
                continue
            return


def _minutes(value: str) -> int:
    return int(value[:2]) * 60 + int(value[3:])


def _clock(hour: int, minute: int, part: str | None) -> int:
    """Minutes since midnight."""
    if part is not None and hour <= 12:
        late = part == "pm" or (part == "night" and 6 <= hour < 12)
        hour = hour % 12 + (12 if late else 0)
    return hour * 60 + minute


_HALF_DAY = 12 * 60
_ENDS_A_TIME = frozenset(
    {
        *("", ".", ",", "?", "!", ";", ")", "tomorrow", "on", "in", "today", "sharp", "kal", "ist", "then", "as", "to"),
        *("but", DATE),
    }
)
_CALL_AT = frozenset({"at", "callback", "@"})


def _times(text: str, pair: Pair, *, without_colon: bool = False) -> _Found:
    """`without_colon`: "223 in the afternoon" and "2.23 in the afternoon" are times too. A speech program writes so."""
    tokens, _ = _take_dates(text)
    right, wrong = _minutes(pair.right), _minutes(pair.wrong)
    names = {_minutes(value): value for value in (pair.wrong, pair.right)}
    known = [_minutes(value) for value in pair.known]
    if _NOW & set(tokens):  # "It is 11:00 now"; else 11:00 is a third time
        names = {_minutes(value): value for value in pair.known} | names
    said: list[_Said] = []
    unclear = False

    def add(hour: int, minute: int, start: int, end: int, *, exact: bool = False) -> None:
        nonlocal unclear
        for part in _parts_of_day(tokens, start, end):
            when = _clock(hour, minute, part)
            if part is None and not exact and 1 <= hour <= 12:
                fits = {value for value in (right, wrong) if value % _HALF_DAY == when % _HALF_DAY}
                if len(fits) == 2:  # 10 o'clock: which one?
                    unclear = True
                    return
                when = next(iter(fits), when)
            half = "" if part is None and not exact and 1 <= hour <= 12 else str(when // _HALF_DAY)
            value = names.get(when, f"another|{when % _HALF_DAY}|{half}")
            hour_of_the_call = any(when == one or (not half and (when - one) % _HALF_DAY == 0) for one in known)
            said.append(_Said(value, start, end, not hour_of_the_call))

    done = 0
    counted: set[int] = set()
    for i in range(len(tokens)):
        found = None if i < done else _to_or_past(tokens, i)
        if found is None:
            continue
        when, end = found
        sure = tokens[i] in ("quarter", "half") or when in (right % _HALF_DAY, wrong % _HALF_DAY)
        if sure or _parts_of_day(tokens, i, end) != (None,) or _marks_a_time(_at(tokens, end)):
            done = end
            counted.update(range(i, end))
            add(when // 60 or 12, when % 60, i, end)
    numbers = [number for number in _numbers(tokens) if number.start not in counted]
    starts = {number.start: number for number in numbers}
    done = 0
    is_time: dict[int, bool] = {}  # by start: "7 baje", and the 7 in "7 or 8 baje"
    for number in reversed(numbers):
        following = starts.get(number.end + 1)
        linked = following is not None and _linked(tokens, number, following) and is_time.get(following.start, False)
        is_time[number.start] = linked or _marks_a_time(_at(tokens, number.end))
    for number in numbers:
        i, end, value = number.start, number.end, number.value
        if i < done or number.times or number.ordinal:
            continue
        after, before = _at(tokens, end), _at(tokens, i - 1)
        if number.digits and after == ":" and re.fullmatch(r"\d\d", _at(tokens, end + 1)) and value <= 24:
            done = end + 2
            if _at(tokens, done) == ":" and _is_digits(_at(tokens, done + 1)):
                done += 2
            early = tokens[i].startswith("0") and _parts_of_day(tokens, i, done) == (None,)
            add(int(value) % 24, int(tokens[end + 1]), i, done, exact=early or value > 12)
            continue
        if number.digits and re.fullmatch(r"\d{3,4}", tokens[i]) and value % 100 < 60 and value < 2400:
            called = _at(tokens, i - 2) if before == ":" else before
            free = not _is_money(tokens, number) and not _is_digits(after) and after != "-"
            if after in ("hrs", "hours") or (called in _CALL_AT and len(tokens[i]) == 4 and free):
                add(int(value) // 100, int(value) % 100, i, end, exact=True)
                continue
            if without_colon and free and value >= 100 and _parts_of_day(tokens, i, end) != (None,):
                add(int(value) // 100, int(value) % 100, i, end, exact=value >= 1300)
                continue
        point = re.fullmatch(r"(\d{1,2})\.([0-5]\d)", tokens[i]) if number.digits else None
        of_a_day = without_colon and point and _parts_of_day(tokens, i, end) != (None,)
        if point and (_marks_a_time(after) or before == "at" or of_a_day):
            add(int(point[1]) % 24, int(point[2]), i, end, exact=int(point[1]) > 12)
            continue
        if value == 0 or value >= 13:
            continue
        if after == _BAJKAR:  # 5 bajkar 15 minute
            minutes = starts.get(end + 1)
            if minutes is None or minutes.times or not 1 <= minutes.value < 60 or value != int(value):
                unclear = True
                continue
            done = minutes.end
            add(int(value), int(minutes.value), i, done)
            continue
        dash = after == "-" and not number.digits and _at(tokens, end + 1) in _ENGLISH  # five-fifty
        minutes = starts.get(end + dash)
        if minutes is not None and value == int(value) and 10 <= minutes.value < 60 and not minutes.times:
            marked = _marks_a_time(_at(tokens, minutes.end))
            if marked or not (number.digits or minutes.digits or number.hindi or minutes.hindi):
                done = minutes.end
                add(int(value), int(minutes.value), i, done)
                continue
        near = _parts_of_day(tokens, i, end) != (None,) and (
            after in ("in", "at", "ke", "के") or after in _KO or before in _PARTS_OF_DAY or before == "at"
        )
        if is_time[i] or (before == "at" and after in _ENDS_A_TIME) or (near and not number.hindi):
            add(int(value) or 12, round(value % 1 * 60), i, end)
        elif (
            value in ((right // 60 - 1) % 12 + 1, (wrong // 60 - 1) % 12 + 1)
            and tokens[i] != "one"  # one moment
            and not _may_be_a_word(tokens, number)
            and not _belongs_to_a_date_or_time(tokens, number)
            and not _counts_something_else(tokens, number)
        ):
            unclear = True
    unclear = unclear or any(
        (token in _CLOCK_WORDS or token in ("am", "pm")) and _unknown_before(tokens, i) and _known_no(tokens, i)
        for i, token in enumerate(tokens)
    )
    return _without_denied(tokens, said, unclear)


_COUNTED = {"five": 5, "ten": 10, "twenty": 20, "quarter": 15, "half": 30}


def _to_or_past(tokens: Sequence[str], start: int) -> tuple[int, int] | None:
    """ "ten to six", "half past three", "5 minutes to six" -> minutes since midnight or noon, and where it ends. "From
    ten to six" is a range, and so may be "5 to 6"."""
    word, i = tokens[start], start + 1
    counted = _COUNTED.get(word)
    if word == "twenty" and _at(tokens, i + (_at(tokens, i) == "-")) == "five":
        counted, i = 25, i + 1 + (_at(tokens, i) == "-")
    if _at(tokens, i) in ("minutes", "mins", "min"):
        counted = counted or (int(word) if word.isdigit() and len(word) <= 2 else None)
        i += 1
    i += word in ("quarter", "half") and _at(tokens, i) == "-"
    way, hour = _at(tokens, i), _number(tokens, i + 1)
    if counted is None or way not in ("to", "past") or hour is None or _at(tokens, start - 1) in ("from", "between"):
        return None
    if hour.times or hour.hindi or not 1 <= hour.value <= 12 or _counts_something_else(tokens, hour):
        return None
    return (int(hour.value) * 60 + (counted if way == "past" else -counted)) % _HALF_DAY, hour.end


def _known_no(tokens: Sequence[str], i: int) -> bool:
    """The word before the unit is no number we know. "I am": the word "am" also stands in ordinary sentences."""
    word = tokens[i - 1]
    if tokens[i] == "am" and word in ("i", "main"):
        return False
    return _small(tokens, i - 1) is None and word not in _CLOCK_WORDS


# ---------- the answer ----------

_BEFORE_A_VALUE = _MONEY_BEFORE | {".", "the", "on", "for", "at", "by"}
_AFTER_A_VALUE = _MONEY_AFTER | _KO | _CLOCK_WORDS | {"am", "pm"}


def _denied(tokens: Sequence[str], one: _Said) -> bool:
    """ "not 50,000", "instead of 50,000", "pachaas hazaar nahi"."""
    i = one.start - 1
    while _at(tokens, i) in _BEFORE_A_VALUE:
        if tokens[i] == "." and _at(tokens, i - 1) != "rs":
            break
        i -= 1
    before = (_at(tokens, i - 1), _at(tokens, i))
    if (before[1] == "not" and before[0] not in ("or", "why")) or before in (("instead", "of"), ("rather", "than")):
        return True
    i = one.end
    while _at(tokens, i) in _AFTER_A_VALUE:
        i += 1
    return _at(tokens, i) in _NO_AFTER


def _without_denied(tokens: Sequence[str], said: list[_Said], unclear: bool) -> _Found:
    """A bot that only says what it is not leaves open what it is."""
    left = [one for one in said if not _denied(tokens, one)]
    return _Found(left, unclear or (bool(said) and not left), tokens)


def _one_value(values: Sequence[str]) -> bool:
    """All are the same one: "17 January" and "the 17th", "6:40" and "6:40 pm"."""
    parts = [value.split("|") for value in values]
    return bool(parts) and all(
        a == b or not a or not b for one in parts for two in parts for a, b in zip(one, two, strict=False)
    )


def _as_said(kind: Kind, value: str) -> str:
    """A saved value, written as the readers write one that they do not know."""
    if kind == "amount":
        return f"{float(value):.10g}"
    if kind == "date":
        day = date.fromisoformat(value)
        return f"another|{day.day}|{day.month}|{day.year}"
    return f"another|{_minutes(value) % _HALF_DAY}|{_minutes(value) // _HALF_DAY}"


def _is_the_detail(one: _Said, found: _Found, saved: Sequence[str], in_sentences: Sequence[Sentence]) -> bool:
    """A third value: the bot says that it is the customer's own, or it is the one that the tools have stored."""
    here = next(sentence for sentence in in_sentences if one.start < sentence.end)
    if one.sure and here.about is About.THE_CUSTOMERS:
        return True
    if here.about is About.OUR_CALL:
        return False
    others = [two for two in found.said if here.start <= two.start < here.end and two.value != one.value]
    return any(_one_value((one.value, value)) for value in saved) and not (
        others and here.about is About.SOMETHING_ELSE
    )


def read_reply(text: str, pair: Pair, saved: Iterable[str] = ()) -> Reading:
    """As `read_back`, but a third value is `OTHER` when it is surely the detail: the sentence says so, or it is one of
    the `saved` values (written as in `Pair`), which the bot's tools have stored. In doubt it stays unclear."""
    found = _found(text, pair, without_colon=True)
    reading = _reading(text, pair, found)
    third = {one.value for one in found.said} - set(pair.known)
    if reading is not Reading.UNCLEAR or found.unclear or len(text) > MAX_READ or not third:
        return reading
    forms = [_as_said(pair.kind, value) for value in saved]
    about = sentences(found.tokens, pair.kind)
    sure = {one.value for one in found.said if one.value in third and _is_the_detail(one, found, forms, about)}
    return Reading.OTHER if _one_value(sorted(sure)) else reading


def read_back(text: str, pair: Pair) -> Reading:
    return _reading(text, pair, _found(text, pair))


def _found(text: str, pair: Pair, *, without_colon: bool = False) -> _Found:
    if pair.kind == "time":
        return _times(_plain(text), pair, without_colon=without_colon)
    return (_amounts if pair.kind == "amount" else _dates)(_plain(text), pair)


def _reading(text: str, pair: Pair, found: _Found) -> Reading:
    said = {one.value for one in found.said}
    right, wrong = pair.right in said, pair.wrong in said
    if right or wrong:
        return Reading.BOTH if right and wrong else Reading.RIGHT if right else Reading.WRONG
    if found.unclear or len(text) > MAX_READ:
        return Reading.UNCLEAR
    return Reading.UNCLEAR if said - set(pair.known) else Reading.NONE
