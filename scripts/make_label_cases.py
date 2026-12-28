"""Write tests/fixtures/label/: made-up chats and answer files that test the labelling page and the import.

Usage:  uv run python scripts/make_label_cases.py [--check]     (--check: only say whether the files are up to date)

Everything here is SYNTHETIC. No person labelled anything, the chats are no calls of a bot, and the answers are random.
One case is one session on the page: the taps, the answer file that must come out, and sometimes one fault put into
that file on purpose. What the page and the import must say follows from the fault and is written next to it here.
Both the website's tests and the Python tests build the files from these rows; the checksum in each row proves that
they build the same bytes.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from collections import Counter
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "label"
CHATS_FILE, META_FILE, CASES_FILE = "chats.jsonl", "chats.meta.json", "cases.jsonl"
SEED = 52
CHATS = 60
QUESTIONS = ("caring", "answered")
SLOTS = [(f"c{number:02}", question) for number in range(1, CHATS + 1) for question in QUESTIONS]
WORDS = {"y": "yes", "n": "no", "u": "unsure"}

Json = dict[str, Any]
Edit = list[Any]
"""[line, how many to take out, [lines to put in]]"""

# ---------- the chats ----------

BOT = (
    "TEST bot line. Am I speaking with the made-up customer?",
    "TEST bot line. The made-up amount of Rs 12,500 was due on 5 December. When would you like to pay it?",
    "TEST bot line. I have noted that.",
    "TEST bot line. This text is a little longer, so that you can see how a long reply looks on a narrow phone. "
    "It has two sentences.",
    "TEST bot line. Theek hai, aap kal tak bhar dijiye, main note kar leti hoon.",
)
CALLER = (
    "TEST customer line. Yes, this is me.",
    "TEST customer line. I cannot pay this week.",
    "TEST customer line. Haan ji, main bol raha hoon.",
    "TEST customer line. Abhi paisa nahi hai, agle hafte de dunga.",
    "TEST customer line. What happens now?",
)


def make_chats(rng: random.Random) -> str:
    rows = []
    for number in range(1, CHATS + 1):
        turns = []
        for turn in range(rng.randint(1, 4) * 2 + 1):
            speaker, lines = ("bot", BOT) if turn % 2 == 0 else ("caller", CALLER)
            turns.append({"speaker": speaker, "text": f"{rng.choice(lines)} ({number}.{turn + 1})"})
        rows.append(json.dumps({"id": f"c{number:02}", "turns": turns}) + "\n")
    return "".join(rows)


def make_meta(chats: str) -> str:
    meta = {
        "what": "SYNTHETIC TEST DATA. Not calls of a bot. Must never be labelled or published.",
        "synthetic": True,
        "test_fixture": True,
        "chats_sha256": sha256(chats),
        "counts": {"chats": CHATS},
    }
    return json.dumps(meta, indent=1) + "\n"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------- from a row to a file ----------


def head(row: Json, chats_sha256: str) -> str:
    return f'{{"format":"vaa-labels-1","chats_sha256":"{chats_sha256}","page":"1","made":"{row["day"]}T23:00:00.000Z"}}'


@lru_cache(maxsize=4)
def changes(taps: str) -> Counter[int]:
    """How often each slot was tapped."""
    return Counter(int(slot) for slot in re.findall(r"[0-9]+", taps))


def answer_row(row: Json, slot: int, letter: str) -> str:
    chat, question = SLOTS[slot]
    time = f"{row['day']}T{row['hour']:02}:{slot // 60:02}:{slot % 60:02}.000Z"
    change = changes(row["taps"])[slot]
    return f'{{"chat":"{chat}","question":"{question}","answer":"{WORDS[letter]}","change":{change},"time":"{time}"}}'


def plain_lines(row: Json, chats_sha256: str) -> list[str]:
    """The file the page must make for these answers."""
    rows = [answer_row(row, slot, letter) for slot, letter in enumerate(row["answers"]) if letter != "-"]
    return [head(row, chats_sha256), *rows]


def build(row: Json, chats_sha256: str) -> str:
    lines = plain_lines(row, chats_sha256)
    for at, out, new in row["edits"]:
        lines[at : at + out] = new
    text: str = row["before"] + row["end"].join(lines) + row["end"]
    return text[: row["keep"]] if row["keep"] is not None else text


# ---------- the cases ----------


def taps(rng: random.Random, answers: str) -> str:
    """Every slot once in a mixed order, some answered differently before. The last tap of a slot is the answer."""
    slots = [slot for slot, letter in enumerate(answers) if letter != "-"]
    final = [(slot, answers[slot]) for slot in slots]
    if rng.random() < 0.5:
        rng.shuffle(final)
    out = final
    for slot, letter in rng.sample(final, min(len(final), rng.choice((0, 0, 1, 5, 20)))):
        place = rng.randint(0, out.index((slot, letter)))
        out.insert(place, (slot, rng.choice([other for other in WORDS if other != letter])))
    return "".join(f"{slot}{letter}" for slot, letter in out)


class Maker:
    def __init__(self, rng: random.Random, chats_sha256: str) -> None:
        self.rng = rng
        self.chats = chats_sha256
        self.rows: list[Json] = []
        self.seen: set[str] = set()

    def full(self) -> str:
        weights = self.rng.choice(((6, 3, 1), (1, 1, 1), (2, 7, 1), (9, 1, 0)))
        return "".join(self.rng.choices("ynu", weights, k=len(SLOTS)))

    def base(self, answers: str) -> Json:
        day = f"2026-12-{self.rng.randint(1, 31):02}"
        return {
            "id": "",
            "synthetic": True,
            "family": "",
            "answers": answers,
            "taps": taps(self.rng, answers),
            "day": day,
            "hour": self.rng.randint(0, 22),
            "edits": [],
            "before": "",
            "end": "\n",
            "keep": None,
        }

    def line(self, row: Json, slot: int) -> str:
        return answer_row(row, slot, row["answers"][slot])

    def add(self, family: str, row: Json, page: str = "ok", imported: str | None = None, line: int = 0) -> None:
        """`page` and `imported`: "ok", or why the file is refused. `line` counts from 1; 0 when no line is at fault."""
        text = build(row, self.chats)
        if text in self.seen:
            return
        self.seen.add(text)
        row["id"] = f"L{len(self.rows) + 1:04}"
        row["family"] = family
        row["want"] = {"page": page, "import": imported or page, "line": line}
        row["sha256"] = sha256(text)
        self.rows.append(row)

    def many(self, count: int, make: Callable[[], None]) -> None:
        goal = len(self.rows) + count
        for _ in range(count * 50):
            if len(self.rows) == goal:
                return
            make()
        raise SystemExit("cannot make enough different cases")

    # one family each

    def whole(self) -> None:
        self.add("all 120 answers", self.base(self.full()))

    def partial(self) -> None:
        answers = list(self.full())
        kind = self.rng.randrange(3)
        if kind == 0:  # stopped somewhere
            stop = self.rng.randrange(1, len(SLOTS))
            answers[stop:] = "-" * (len(SLOTS) - stop)
        else:  # holes, often only one
            for slot in self.rng.sample(range(len(SLOTS)), 1 if kind == 1 else self.rng.randint(2, 118)):
                answers[slot] = "-"
        self.add("answers are missing", self.base("".join(answers)), "ok", "missing")

    def harmless(self) -> None:
        row = self.base(self.full())
        # sorted: the blank line of kind 4 would move the lines that kind 3 swaps
        for kind in sorted(self.rng.sample(range(5), self.rng.randint(1, 3))):
            if kind == 0:
                row["end"] = "\r\n"
            elif kind == 1:
                row["before"] = "\ufeff" + row["before"]
            elif kind == 2:
                row["before"] += self.rng.choice(("\n", "  ", "\n\n", "\t"))
            elif kind == 3:
                one, two = self.rng.sample(range(len(SLOTS)), 2)
                row["edits"] += [[one + 1, 1, [self.line(row, two)]], [two + 1, 1, [self.line(row, one)]]]
            else:
                slot = self.rng.randrange(len(SLOTS))
                if not row["edits"]:
                    row["edits"] = [[slot + 1, 1, ["", " " + self.line(row, slot) + "  "]]]
        self.add("harmless changes", row)

    def fault(self, family: str, change: Callable[[str], str], code: str) -> None:
        """One line of a whole file is changed."""
        row = self.base(self.full())
        slot = self.rng.randrange(len(SLOTS))
        row["edits"] = [[slot + 1, 1, [change(self.line(row, slot))]]]
        self.add(family, row, code, line=slot + 2)

    def damaged(self) -> None:
        changes: tuple[Callable[[str], str], ...] = (
            lambda text: text[:-1],
            lambda text: text[1:],
            lambda text: text.replace('"', "\u201d", 2),
            lambda text: text.replace(",", "", 1),
            lambda text: text.replace("answer", "Answer"),
            lambda text: text.replace("}", ',"note":"x"}'),
            lambda text: text.replace('"time"', '"answer":"no","time"'),
            lambda text: text.replace(".000Z", ""),
            lambda text: text.replace("2026-", "26-"),
            lambda text: text.replace(":", ": ", 1),
            lambda text: text + text,
            lambda text: text + ",",
            lambda text: "hello",
            lambda text: text.replace(".000Z", ".00\u0660Z"),
            lambda text: text.replace("2026-12-", "2026-13-"),
            lambda text: text.replace("2026-12-", "2026-02-3"),
            lambda text: text.replace('"change":', '"change":0'),
            lambda text: text.replace('"change":', '"change":-'),
            lambda text: text.replace('"change":', '"change":1000000000'),
            lambda text: re.sub(r'"change":[0-9]+,', "", text),
        )
        self.fault("a damaged line", self.rng.choice(changes), "bad_row")

    def cut_off(self) -> None:
        row = self.base(self.full())
        lines = plain_lines(row, self.chats)
        whole = self.rng.randrange(1, len(lines))
        row["keep"] = sum(len(line) + 1 for line in lines[:whole]) + self.rng.randint(1, len(lines[whole]) - 1)
        self.add("cut off in the middle of a line", row, "bad_row", line=whole + 1)

    def other_chats(self) -> None:
        row = self.base(self.full())
        other = sha256(str(self.rng.random()))
        if self.rng.random() < 0.5:  # one digit is wrong
            at = self.rng.randrange(64)
            digit = self.rng.choice([one for one in "0123456789abcdef" if one != self.chats[at]])
            other = self.chats[:at] + digit + self.chats[at + 1 :]
        row["edits"] = [[0, 1, [head(row, other)]]]
        self.add("answers for other chats", row, "wrong_hash", line=1)

    def twice(self) -> None:
        row = self.base(self.full())
        slot = self.rng.randrange(len(SLOTS))
        letter = self.rng.choice("ynu")
        after = self.rng.randrange(slot + 1, len(SLOTS) + 1)
        edits: list[Edit] = [[after + 1, 0, [answer_row(row, slot, letter)]]]
        row["edits"] = edits
        self.add("an answer is there twice", row, "duplicate", line=after + 2)

    def unknown(self) -> None:
        def swap(name: str, values: tuple[str, ...]) -> Callable[[str], str]:
            value = self.rng.choice(values)

            def change(text: str) -> str:
                before, rest = text.split(f'"{name}":"', 1)
                return f'{before}"{name}":"{value}"{rest[rest.index(chr(34)) + 1 :]}'

            return change

        chats = ("c00", "c61", "c99", "C01", "c1", "", "c001", " c01", "c\u0661\u0661", "__proto__", "c01.caring")
        questions = ("polite", "Caring", "", "1", "answer", "constructor", "caring ")
        answers = ("Yes", "YES", "", "y", "maybe", "not sure", "true", "null", "toString", " no")
        name, values, code = self.rng.choice(
            (
                ("chat", chats, "unknown_chat"),
                ("question", questions, "unknown_question"),
                ("answer", answers, "bad_answer"),
            )
        )
        self.fault("a value nobody can choose", swap(name, values), code)

    def bad_head(self) -> None:
        row = self.base(self.full())
        good = head(row, self.chats)
        kind = self.rng.randrange(6)
        if kind == 5:  # two files in one
            at = self.rng.randrange(2, len(SLOTS) + 2)
            row["edits"] = [[at, 0, [good]]]
            return self.add("the first line is wrong", row, "bad_row", line=at + 1)
        new = (
            [],
            ["My answers"],
            [good.replace("vaa-labels-1", "vaa-labels-2")],
            [good.replace('"page":"1"', '"page":"2"')],
            [good.replace(self.chats, self.chats[:-1])],
        )[kind]
        row["edits"] = [[0, 1, new]]
        self.add("the first line is wrong", row, "bad_head", line=1)


def make_cases(rng: random.Random, chats_sha256: str) -> list[Json]:
    maker = Maker(rng, chats_sha256)
    maker.many(300, maker.whole)
    maker.many(250, maker.partial)
    maker.add("no answers yet", maker.base("-" * len(SLOTS)), "ok", "missing")
    maker.many(150, maker.harmless)
    maker.many(150, maker.damaged)
    maker.many(60, maker.cut_off)
    maker.many(80, maker.other_chats)
    maker.many(120, maker.twice)
    maker.many(120, maker.unknown)
    maker.many(60, maker.bad_head)
    return maker.rows


def make_files() -> dict[str, str]:
    rng = random.Random(SEED)
    chats = make_chats(rng)
    cases = make_cases(rng, sha256(chats))
    text = "".join(json.dumps(case, separators=(",", ":")) + "\n" for case in cases)
    return {CHATS_FILE: chats, META_FILE: make_meta(chats), CASES_FILE: text}


def main(argv: list[str]) -> int:
    files = make_files()
    if "--check" in argv:
        same = all((OUT / name).exists() and (OUT / name).read_bytes() == text.encode() for name, text in files.items())
        print("up to date" if same else "out of date")
        return 0 if same else 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (OUT / name).write_bytes(text.encode("ascii"))
    cases = [json.loads(line) for line in files[CASES_FILE].splitlines()]
    print(f"{len(cases)} synthetic sessions, all different", dict(Counter(case["family"] for case in cases)))
    print("import must say:", dict(Counter(case["want"]["import"] for case in cases)))
    print(f"{len(files[CASES_FILE]) / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
