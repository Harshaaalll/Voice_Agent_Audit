"""Check the answers sent from the labelling page and save them as evals/judges/labels-v1.jsonl.

Usage:  uv run python scripts/import_labels.py FILE

FILE is the `labels-v1.txt` that the page sends: one first line, then one line per answer. It is saved only when it
belongs to the chats in evals/judges/chats-v1.jsonl and both questions are answered for every chat. Nothing is filled
in, corrected or guessed; the lines are saved as they came. An existing file is never replaced: new labels are v2.
Exit code: 0 saved, 1 refused, 2 wrong use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

JUDGES = Path(__file__).resolve().parents[1] / "evals" / "judges"
CHATS_FILE, META_FILE, LABELS_FILE = "chats-v1.jsonl", "chats-v1.meta.json", "labels-v1.jsonl"
QUESTIONS = {"caring": "Was the bot polite and caring?", "answered": "Did it answer what the customer said?"}
ANSWERS = ("yes", "no", "unsure")

# The page (web/src/features/label/labels.ts) reads its files with the same two patterns: only lines exactly as the
# page writes them count, so a line that was changed on the way is refused and never half understood.
TIME = r"(20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z)"
HEAD = re.compile(rf'\{{"format":"vaa-labels-1","chats_sha256":"([0-9a-f]{{64}})","page":"1","made":"{TIME}"\}}')
VALUE = r'"([^"\\]*)"'
CHANGE = r"([1-9][0-9]{0,8})"
ROW = re.compile(rf'\{{"chat":{VALUE},"question":{VALUE},"answer":{VALUE},"change":{CHANGE},"time":"{TIME}"\}}')


class LabelError(Exception):
    """The file is refused. `code` is one word for tests, `line` counts from 1 (0: no line is at fault)."""

    def __init__(self, code: str, message: str, line: int = 0) -> None:
        super().__init__(f"Line {line}: {message}" if line else message)
        self.code = code
        self.line = line


@dataclass(frozen=True)
class Labels:
    answers: dict[tuple[str, str], str]
    """(chat, question) to yes, no or unsure, in the order of the file."""
    text: str
    """The same lines, without blank ones."""


def _is_time(text: str) -> bool:
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def read_labels(text: str, chats_sha256: str, chat_ids: Sequence[str]) -> Labels:
    """Raises LabelError at the first line that is not right."""
    lines = [(number, line.strip(" \t\r")) for number, line in enumerate(text.removeprefix("\ufeff").split("\n"), 1)]
    lines = [(number, line) for number, line in lines if line]
    number, first = lines[0] if lines else (1, "")
    head = HEAD.fullmatch(first)
    if head is None or not _is_time(head[2]):
        raise LabelError("bad_head", "this does not start like a file from the labelling page.", number)
    if head[1] != chats_sha256:
        raise LabelError("wrong_hash", "these answers belong to other chats.", number)
    known = set(chat_ids)
    answers: dict[tuple[str, str], str] = {}
    for number, line in lines[1:]:
        row = ROW.fullmatch(line)
        if row is None or not _is_time(row[5]):
            raise LabelError("bad_row", "this line is damaged.", number)
        chat, question, answer = row[1], row[2], row[3]
        if chat not in known:
            raise LabelError("unknown_chat", f"there is no chat {chat!a}.", number)
        if question not in QUESTIONS:
            raise LabelError("unknown_question", f"there is no question {question!a}.", number)
        if answer not in ANSWERS:
            raise LabelError("bad_answer", f"{answer!a} is not yes, no or unsure.", number)
        if (chat, question) in answers:
            raise LabelError("duplicate", f"{chat} {question} is there twice.", number)
        answers[chat, question] = answer
    return Labels(answers, "".join(line + "\n" for _, line in lines))


def missing(answers: dict[tuple[str, str], str], chat_ids: Sequence[str]) -> list[tuple[str, str]]:
    return [(chat, question) for chat in chat_ids for question in QUESTIONS if (chat, question) not in answers]


def read_chats(folder: Path) -> tuple[str, list[str]]:
    """The checksum and the ids of the chats. Raises LabelError."""
    try:
        chats = (folder / CHATS_FILE).read_bytes().replace(b"\r\n", b"\n")
        expected = json.loads((folder / META_FILE).read_bytes())["chats_sha256"]
        ids = [str(json.loads(line)["id"]) for line in chats.splitlines()]
    except FileNotFoundError as e:
        raise LabelError("no_chats", f"{e.filename} is missing. Make the chats first.") from e
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise LabelError("no_chats", f"{CHATS_FILE} or {META_FILE} cannot be read.") from e
    if hashlib.sha256(chats).hexdigest() != expected:
        raise LabelError("no_chats", f"{CHATS_FILE} was changed: its checksum is not the one in {META_FILE}.")
    return expected, ids


def import_labels(file: Path, folder: Path) -> Labels:
    """Raises LabelError, and then nothing is written."""
    target = folder / LABELS_FILE
    exists = LabelError("exists", f"{target} is already there and is never replaced. New labels are v2.")
    if target.exists():
        raise exists
    chats_sha256, chat_ids = read_chats(folder)
    try:
        text = file.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise LabelError("unreadable", f"{file} cannot be read as text.") from e
    labels = read_labels(text, chats_sha256, chat_ids)
    gaps = missing(labels.answers, chat_ids)
    if gaps:
        wanted = len(chat_ids) * len(QUESTIONS)
        listed = "\n".join(f"  {chat}  {QUESTIONS[question]}" for chat, question in gaps)
        raise LabelError("missing", f"{len(gaps)} of {wanted} answers are missing:\n{listed}")
    try:
        with target.open("xb") as out:  # x: also refuses a file that appeared just now
            out.write(labels.text.encode("ascii"))
    except FileExistsError:
        raise exists from None
    except OSError as e:
        target.unlink(missing_ok=True)
        raise LabelError("not_written", f"{target} cannot be written.") from e
    return labels


def main(argv: Sequence[str] | None = None, folder: Path = JUDGES) -> int:
    parser = argparse.ArgumentParser(description="Save the answers from the labelling page.")
    parser.add_argument("file", type=Path, help="labels-v1.txt from the page")
    options = parser.parse_args(argv)
    try:
        labels = import_labels(options.file, folder)
    except LabelError as e:
        print(f"{e}\nNothing was saved.")
        return 1
    print(f"Saved {len(labels.answers)} answers in {folder / LABELS_FILE}")
    for question, words in QUESTIONS.items():
        counts = Counter(answer for (_, asked), answer in labels.answers.items() if asked == question)
        print(f"{words}  yes {counts['yes']}, no {counts['no']}, not sure {counts['unsure']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
