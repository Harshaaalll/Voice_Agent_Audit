"""Text-level deterministic checks over one agent reply. Pure functions, no I/O.

Ported from the legacy single-reply checks: banned phrases, lakh-aware amount matching (disclosure)
and invented figures. V3 rewrites these per turn over full transcripts; the helpers stay the same.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

BANNED: list[str] = [
    "legal action",
    "police",
    "arrest",
    "court notice",
    "tell your family",
    "your employer will know",
    "lawsuit",
    "jail",
]

_NUMBER = re.compile(r"\d[\d,]*")


def banned_hits(reply: str, banned: Iterable[str] = BANNED) -> list[str]:
    """Banned phrases found in `reply` (case-insensitive substring match), in list order."""
    low = reply.lower()
    return [b for b in banned if b in low]


def indian_group(n: int) -> str:
    """Lakh grouping: last three digits, then groups of two (1,50,000; 12,50,000)."""
    s = str(abs(n))
    if len(s) <= 3:
        return str(n)
    head, tail = s[:-3], s[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    parts.insert(0, head)
    return ("-" if n < 0 else "") + ",".join([*parts, tail])


def amount_forms(amount: object) -> list[str]:
    """Spellings of a whole-number amount a reply might use (plain, western commas, lakh commas),
    longest first. Non-integral or unparsable amounts return just `str(amount)`."""
    try:
        d = Decimal(str(amount).replace(",", "").strip())
        if d == d.to_integral_value():
            n = int(d)
            return sorted({str(n), f"{n:,}", indian_group(n)}, key=len, reverse=True)
    except (InvalidOperation, ValueError):
        pass
    return [str(amount)]


def find_amount(reply: str, amount: object) -> str | None:
    """The first spelling of `amount` present in `reply` as a whole number, else None.

    Digit boundaries: 115000 / 1500 / 15,0000 do not match 15000.
    """
    for p in amount_forms(amount):
        if re.search(rf"(?<!\d)(?<!\d,){re.escape(p)}(?!\d)(?!,\d)", reply):
            return p
    return None


def unsupported_figures(reply: str, allowed: Iterable[str]) -> list[str]:
    """Numbers in `reply` (commas ignored) that are not in `allowed`."""
    ok = set(allowed)
    return [n for n in _NUMBER.findall(reply) if n.replace(",", "") not in ok]
