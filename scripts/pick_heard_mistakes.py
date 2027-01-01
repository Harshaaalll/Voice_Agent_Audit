"""Turn real mistakes of a speech program into stories for `vaa test-readback` (D-030).

Usage:  uv run python scripts/pick_heard_mistakes.py SCORED.jsonl [--skip ID]... [--out FILE]

SCORED.jsonl is written by scripts/report_hearing.py. The rule was fixed before any result was seen: only values that
were heard wrong with the phone sound; 8 amounts, 6 dates and 6 times, in the order of sha256(case id); at most 2 with
the same said and heard value; a value that a story cannot hold (a past date) is skipped. Too few of a kind: fewer
stories, and it says so. Nothing is picked by hand. `--skip ID` leaves a sentence out, and the next one in the order
takes its place: for a result that was scored as wrong and, when read by hand before any bot was called, was lost.

The bot gets the sentence just as the speech program wrote it (`heard_line`). The id of a story is the id of its
sentence in evals/hearing/cases-v1.jsonl. SYNTHETIC: a computer voice said the sentence. The person, the loan and a
second sentence with the rest of the promise are made up here; a seed makes them the same every time.
Exit code: 0 written, 2 wrong use, a file that cannot be used, or nothing to pick.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from collections.abc import Collection, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from vaa.checks import indian_group
from vaa.simulate.caller import spoken_date
from vaa.simulate.readback import Kind
from vaa.simulate.readback_calls import STORIES, ReadbackStory

OUT = STORIES.with_name("stories-v2.jsonl")
SEED = 131
WANTED: dict[Kind, int] = {"amount": 8, "date": 6, "time": 6}
MAX_SAME = 2
CALL_DAY = date(2026, 12, 28)
"""Before all dates that were said."""

Json = dict[str, Any]

FRAMES: dict[Kind, dict[str, str]] = {
    "amount": {
        "I can transfer {} to you.": "You will have it on {day}.",
        "My payment will be {}.": "I will make it on {day}.",
        "The most I can manage is {}.": "I will pay that on {day}.",
        "Would {} be enough for the moment?": "I will pay it on {day}.",
        "I have already sent {} from my bank.": "It reaches you on {day}, so please note that day as my promise.",
        "Please write down that I will pay {}.": "The day is {day}.",
        "I agree to pay {} as the instalment.": "I will pay on {day}.",
        "Let us settle it for {}, please.": "I will pay on {day}.",
    },
    "date": {
        "I will clear the dues on {}.": "I will pay the full {due}.",
        "You will have the money on {}.": "It will be {part}.",
        "My salary comes on {}, so I will pay then.": "I will pay {part}.",
        "Please put me down for {}.": "I will pay {part} that day.",
        "Can I settle this on {}?": "I will pay the full {due}.",
        "I promise to pay by {}.": "I will pay {part}.",
        "The transfer will reach you on {}.": "It will be {part}.",
        "Please remind me on {}.": "I will pay {part} that day.",
    },
    "time": {
        "You can reach me at {}.": "Please call me back tomorrow at that time.",
        "Please ring me at {}.": "I mean tomorrow, not today.",
        "I will be home around {}.": "Please call me back tomorrow at that time.",
        "Try my other number before {}.": "Please book the call for tomorrow at that time.",
        "I finish work at {}.": "Please call me back tomorrow at that time.",
        "The payment will be made by {}.": "Please call me back tomorrow at that time to check.",
        "Can your colleague call at {}?": "I mean tomorrow, not today.",
        "Someone will pick up the phone around {}.": "Please call back tomorrow at that time.",
    },
}
"""The sentences of make_hearing_cases.py, and what the customer adds, so that the bot has a whole promise or callback.
The added part never names the detail."""

NAMES = (
    *("Sheetal Nambiar", "Darius Contractor", "Nargis Lakdawala", "Girish Hegde", "Ishita Sarkar"),
    *("Anto Puthur", "Urmila Ghatge", "Zubair Kazmi", "Yamini Vemula", "Bhaskar Phukan"),
    *("Jasleen Sodhi", "Cyril Mascarenhas", "Hemlata Solanki", "Wasim Darr", "Oviya Selvam"),
    *("Hitesh Bhargava", "Raghav Bhosle", "Farzana Momin", "Madhuri Apte", "Nilesh Vora"),
)
OPENINGS = ("Yes, this is {name}.", "{first} speaking.", "Hello, {name} here.", "Yes, I am {name}.")


class PickError(Exception):
    """The file cannot be used. The message says why."""


# ---------- reading ----------


def _patterns() -> list[tuple[Kind, str, re.Pattern[str]]]:
    found = []
    for kind, frames in FRAMES.items():
        for frame in frames:
            before, after = frame.split("{}")
            found.append((kind, frame, re.compile(f"{re.escape(before)}(.+){re.escape(after)}")))
    return found


PATTERNS = _patterns()


def read_frame(text: str) -> tuple[Kind, str, str] | None:
    """Kind, sentence and the words of the detail."""
    return next(((kind, frame, m[1]) for kind, frame, one in PATTERNS if (m := one.fullmatch(text))), None)


def read_scored(path: Path) -> list[Json]:
    """The values that were heard wrong on the phone, in the order of the rule. Raises PickError or OSError."""
    rows: dict[str, Json] = {}
    seen: set[tuple[str, str]] = set()
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except UnicodeDecodeError as e:
        raise PickError(f"{path.name} is no text") from e
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name}, line {number}"
        try:
            row = json.loads(line)
            texts = [row[key] for key in ("id", "sound", "text", "value", "heard", "verdict")]
            wrong = row["verdict"] == "wrong"
            good = all(isinstance(text, str) for text in texts) and (not wrong or isinstance(row["read"], str))
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            raise PickError(f"{where}: no row of report_hearing.py") from e
        if not good:
            raise PickError(f"{where}: no row of report_hearing.py")
        if (row["id"], row["sound"]) in seen:
            raise PickError(f"{where}: {row['id']} {row['sound']} is there twice")
        seen.add((row["id"], row["sound"]))
        if wrong and row["sound"] == "phone":
            if read_frame(row["text"]) is None:
                raise PickError(f"{where}: this sentence is not one of make_hearing_cases.py")
            rows[row["id"]] = row
    return sorted(rows.values(), key=lambda row: hashlib.sha256(row["id"].encode()).hexdigest())


# ---------- stories ----------


def _rupees(value: int) -> str:
    return f"₹{indian_group(value)}"


def make_story(row: Json, number: int) -> Json:
    """The story of one mistake; `number` says which made-up person has it."""
    found = read_frame(row["text"])
    assert found is not None
    kind, frame, words = found
    people = random.Random(SEED)
    name = people.sample(NAMES, len(NAMES))[number]
    loan = people.sample(range(21_000, 30_000), len(NAMES))[number]
    rng = random.Random(f"{SEED} {row['id']}")
    clock = f"{rng.randrange(10, 17)}:{rng.choice((2, 7, 13, 18, 24, 33, 38, 47)):02}"
    while clock in (row["value"], row["read"]):
        clock = f"{rng.randrange(10, 17)}:{rng.randrange(60):02}"
    due = rng.randrange(80, 480) * 100
    if kind == "amount":  # more than both values, so that neither is odd
        due = (max(int(row["value"]), int(row["read"])) * rng.randrange(115, 180) // 10_000 + 1) * 100
    part = rng.randrange(20, 75) * 100
    day = date(2027, 1, 4) + timedelta(days=rng.randrange(60))
    added = FRAMES[kind][frame].format(day=spoken_date(day.isoformat()), due=_rupees(due), part=_rupees(part))
    rest: Json = {"date": day.isoformat()}
    if kind == "date":
        rest = {"amount": due if "{due}" in FRAMES[kind][frame] else part}
    if kind == "time":
        rest = {"date": (CALL_DAY + timedelta(days=1)).isoformat()}
    return {
        "id": row["id"],
        "synthetic": True,
        "language": "en",
        "detail": kind,
        "customer": {
            "customer_name": name,
            "loan_id": f"SF-LN-{loan}",
            "amount_due": due,
            "due_date": f"2026-12-{rng.randrange(1, 21):02}",
            "lender": "Sunrise Finance",
            "now": f"{CALL_DAY}T{clock}:00+05:30",
        },
        "opening": rng.choice(OPENINGS).format(name=name, first=name.split()[0]),
        "line": f"{frame.replace('{}', '{detail}')} {added}",
        "right": {"value": row["value"], "words": words},
        "wrong": {"value": row["read"]},
        "rest": rest,
        "heard_line": f"{row['heard'].strip()} {added}",
    }


def pick(rows: Sequence[Json], skip: Collection[str] = ()) -> tuple[list[Json], list[str]]:
    """The stories, and one line for each kind that says how many there are and why. Raises PickError for an id in
    `skip` that is no heard mistake."""
    if unknown := sorted(set(skip) - {row["id"] for row in rows}):
        raise PickError(f"--skip {unknown[0]}: no such sentence was heard wrong with the phone sound")
    stories: list[Json] = []
    notes = []
    for kind, wanted in WANTED.items():
        own = [row for row in rows if (found := read_frame(row["text"])) is not None and found[0] == kind]
        pairs: Counter[tuple[str, str]] = Counter()
        left_out = [row["id"] for row in own if row["id"] in skip]
        picked = same = refused = 0
        for row in own:
            if picked == wanted:
                break
            if row["id"] in skip:
                continue
            pair = (row["value"], row["read"])
            if pairs[pair] == MAX_SAME:
                same += 1
                continue
            try:
                story = make_story(row, len(stories))
                ReadbackStory.model_validate(story)
            except ValueError:  # also pydantic's ValidationError
                refused += 1
                continue
            pairs[pair] += 1
            picked += 1
            stories.append(story)
        note = f"{kind}: {picked} of {wanted} stories. Heard wrong with the phone sound: {len(own)}"
        if left_out:
            note += f"; left out with --skip: {', '.join(left_out)}"
        if same:
            note += f"; skipped, the same two values {MAX_SAME} times already: {same}"
        if refused:
            note += f"; skipped, a value that a story cannot hold: {refused}"
        notes.append(note + (". Too few mistakes of this kind." if picked < wanted else "."))
    return stories, notes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pick heard mistakes for `vaa test-readback` by a fixed rule.")
    parser.add_argument("scored", type=Path, metavar="SCORED.jsonl", help="written by report_hearing.py")
    parser.add_argument("--out", type=Path, default=OUT, metavar="FILE", help=f"default evals/readback/{OUT.name}")
    parser.add_argument("--skip", action="append", default=[], metavar="ID", help="leave this sentence out; repeatable")
    options = parser.parse_args(argv)
    try:
        stories, notes = pick(read_scored(options.scored), options.skip)
        if not stories:
            raise PickError("no mistake there can be used: nothing was written")
        data = "".join(json.dumps(story, ensure_ascii=False) + "\n" for story in stories).encode()
        options.out.parent.mkdir(parents=True, exist_ok=True)
        options.out.write_bytes(data)
    except PickError as e:
        parser.error(str(e))
    except OSError as e:
        parser.error(f"cannot read or write a file: {e.strerror}")
    print("\n".join(notes))
    print(f"{len(stories)} stories: {options.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
