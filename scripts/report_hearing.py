"""Count what the speech program misheard, from the results of hear_hearing_cases.py.

Usage:  uv run python scripts/report_hearing.py RESULTS.jsonl [MORE.jsonl ...] --out DIR [--partial]

Writes DIR/report.md and DIR/scored.jsonl (one row for each sentence and sound: said, heard, right / wrong / lost, and
the value that was read). The scoring is plain code: src/vaa/simulate/hearing.py.
Together the files must hold every sentence of evals/hearing/cases-v1.jsonl once with each sound, all made with the same
settings. `--partial` allows missing rows, and the report then says so in its first line; rows that are there twice or
belong to other sentences are always refused. Exit code: 0 written, 2 wrong use or results that cannot be used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vaa.simulate.hearing import SCORER_VERSION, Heard, Verdict, heard_as_dollars, score
from vaa.simulate.readback import READER_VERSION
from vaa.simulate.readback_calls import show_value
from vaa.simulate.report import clean, md

CASES = Path(__file__).resolve().parents[1] / "evals" / "hearing" / "cases-v1.jsonl"
SOUNDS = {"clear": "Clear", "phone": "Phone"}
KINDS = {"amount": "amounts", "date": "dates", "time": "times"}
GROUPS = {"laptop": "American voices", "indian": "Indian English voices"}
PAIRS_SHOWN = 15

Json = dict[str, Any]


class ReportError(Exception):
    """The results cannot be used. The message says why."""


@dataclass(frozen=True, slots=True)
class Scored:
    case: Json
    sound: str
    heard: str
    result: Heard


# ---------- reading ----------


def load_cases(path: Path = CASES) -> list[Json]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def read_results(paths: Sequence[Path], cases: Sequence[Json], *, partial: bool = False) -> tuple[list[Scored], Json]:
    """In the order of the cases, with the settings. Raises ReportError."""
    by_id = {case["id"]: case for case in cases}
    heard: dict[tuple[str, str], str] = {}
    settings: Json | None = None
    for path in paths:
        data = path.read_bytes()
        whole = data[: data.rfind(b"\n") + 1]
        if whole != data and not partial:
            raise ReportError(f"the last line of {path.name} is cut off: the run is not finished")
        for number, line in enumerate(whole.splitlines(), start=1):
            where = f"{path.name}, line {number}"
            try:
                row = json.loads(line)
                key, text, digest, made_with = (
                    (row["id"], row["sound"]),
                    row["heard"],
                    row["text_sha256"],
                    row["settings"],
                )
            except (ValueError, KeyError, TypeError, RecursionError) as e:
                raise ReportError(f"{where}: this is no row of this test") from e
            if not all(isinstance(part, str) for part in (*key, text)) or not isinstance(made_with, dict):
                raise ReportError(f"{where}: this is no row of this test")
            case = by_id.get(key[0])
            if case is None or hashlib.sha256(case["text"].encode()).hexdigest() != digest:
                raise ReportError(f"{where}: made for other sentences")
            if key[1] not in SOUNDS:
                raise ReportError(f"{where}: this is no row of this test")
            if key in heard:
                raise ReportError(f"{where}: {key[0]} {key[1]} is there twice")
            if settings is not None and made_with != settings:
                raise ReportError(f"{where}: made with another model or other settings than the rows before")
            heard[key], settings = text, made_with
    if settings is None:
        raise ReportError("there are no results")
    missing = len(cases) * len(SOUNDS) - len(heard)
    if missing and not partial:
        raise ReportError(f"{missing} of {len(cases) * len(SOUNDS)} results are missing (use --partial to look anyway)")
    rows = [
        Scored(case, sound, heard[case["id"], sound], score(heard[case["id"], sound], case["kind"], case["value"]))
        for case in cases
        for sound in SOUNDS
        if (case["id"], sound) in heard
    ]
    return rows, settings


# ---------- Markdown ----------


def _of(count: int, total: int) -> str:
    return f"{count:,} of {total:,}"


def _table(rows: Sequence[Scored], split: Iterable[tuple[str, Callable[[Scored], bool]]]) -> list[str]:
    lines = ["| | Right | Wrong value | Lost |", "|---|---|---|---|"]
    for label, belongs in split:
        own = [row.result.verdict for row in rows if belongs(row)]
        lines.append(f"| {label} | {' | '.join(_of(own.count(verdict), len(own)) for verdict in Verdict)} |")
    return [*lines, ""]


def _by(sound: str, **case: str) -> Callable[[Scored], bool]:
    return lambda row: row.sound == sound and all(row.case[key] == value for key, value in case.items())


def _name(settings: Json, key: str) -> str:
    return md(clean(str(settings.get(key)), 80))


def show(kind: str, value: str) -> str:
    if kind == "amount":
        return show_value("amount", int(value))
    return show_value("date" if kind == "date" else "time", value)


def _pairs(rows: Sequence[Scored]) -> list[str]:
    said = Counter((row.case["kind"], row.case["value"]) for row in rows)
    wrong = Counter(
        (row.case["kind"], row.case["value"], row.result.value)
        for row in rows
        if row.result.verdict is Verdict.WRONG and row.result.value is not None
    )
    if not wrong:
        return ["No wrong value was heard.", ""]
    top = sorted(wrong.items(), key=lambda item: (-item[1], item[0]))[:PAIRS_SHOWN]
    return [
        f'Both sounds together. "2 of 4": this value was played 4 times and heard as that one 2 times. '
        f"Shown: {_of(len(top), len(wrong))} different pairs.",
        "",
        "| Said | Heard | How often |",
        "|---|---|---|",
        *(
            f"| {show(kind, value)} | {show(kind, other)} | {_of(count, said[kind, value])} |"
            for (kind, value, other), count in top
        ),
        "",
    ]


def render(rows: Sequence[Scored], settings: Json, total: int) -> str:
    sentences = len({row.case["id"] for row in rows})
    on_phone = sum(row.sound == "phone" for row in rows)
    lines = []
    if len(rows) < total:
        lines += [f"**Not finished: only {_of(len(rows), total)} results are in. Do not publish these numbers.**", ""]
    lines += [
        "# What a speech program mishears",
        "",
        f"A computer voice says a made-up sentence with one amount, date or time. A speech program writes down what it "
        f"hears. {sentences:,} different sentences: {len(rows) - on_phone:,} were heard as clear sound, and "
        f"{on_phone:,} as on a phone line with noise.",
        "",
        "- **Right**: it heard the value that was said.",
        "- **Wrong value**: it heard one value, but another one. This is the dangerous kind: nothing looks broken.",
        "- **Lost**: no value, more than one, or only a part of one. When anything that looks like a piece of a value "
        "is left over, the sentence counts as lost and not as a wrong value.",
        "",
        "## Clear sound and phone sound",
        "",
        *_table(rows, [(label, _by(sound)) for sound, label in SOUNDS.items()]),
        "## Amounts, dates and times",
        "",
        *_table(
            rows,
            [
                (f"{label}, {name}", _by(sound, kind=kind))
                for sound, label in SOUNDS.items()
                for kind, name in KINDS.items()
            ],
        ),
        "Rupees heard as dollars. The amount can still be right:",
        "",
    ]
    for sound, label in SOUNDS.items():
        amounts = [row for row in rows if row.sound == sound and row.case["kind"] == "amount"]
        lines.append(f"- {label}: {_of(sum(heard_as_dollars(row.heard) for row in amounts), len(amounts))} amounts")
    lines += [
        "",
        "## The two groups of voices",
        "",
        *_table(
            rows,
            [
                (f"{label}, {name}", _by(sound, voice_group=group))
                for sound, label in SOUNDS.items()
                for group, name in GROUPS.items()
            ],
        ),
        "## Wrong values: what was said and what was heard",
        "",
        *_pairs(rows),
        "## What this does not show",
        "",
        "- These are computer voices. Nothing here says how often a call with a real person goes wrong.",
        "- One small speech program. A bigger one, or one made for phone calls, can do better.",
        "- English sentences only: no Hindi and no mix of both.",
        "- The phone sound is made by a formula. It is no recording of a phone line.",
        "- No sentence was heard twice with the same sound, so a difference of a few sentences can be chance.",
        "",
        f"Speech program: {_name(settings, 'tool')}, model {_name(settings, 'model')}. "
        f"Scored by plain code ({SCORER_VERSION}, {READER_VERSION}); no language model judged anything.",
        "",
    ]
    return "\n".join(lines)


def scored_jsonl(rows: Sequence[Scored]) -> str:
    out = []
    for row in rows:
        one = {"id": row.case["id"], "sound": row.sound, "text": row.case["text"], "value": row.case["value"]}
        one |= {"heard": row.heard, "verdict": row.result.verdict, "read": row.result.value}
        out.append(json.dumps(one, ensure_ascii=False) + "\n")
    return "".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count what the speech program misheard.")
    parser.add_argument("results", type=Path, nargs="+", metavar="RESULTS.jsonl")
    parser.add_argument("--out", type=Path, required=True, metavar="DIR")
    parser.add_argument("--partial", action="store_true", help="also when results are missing; the report says so")
    options = parser.parse_args(argv)
    cases = load_cases()
    try:
        rows, settings = read_results(options.results, cases, partial=options.partial)
    except ReportError as e:
        parser.error(str(e))
    except OSError as e:
        parser.error(f"cannot read the results: {e.strerror}")
    files = {"report.md": render(rows, settings, len(cases) * len(SOUNDS)), "scored.jsonl": scored_jsonl(rows)}
    data = {name: text.encode(errors="backslashreplace") for name, text in files.items()}  # both, or none
    options.out.mkdir(parents=True, exist_ok=True)
    for name, content in data.items():
        (options.out / name).write_bytes(content)
    print(f"{len(rows)} results scored: {options.out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
