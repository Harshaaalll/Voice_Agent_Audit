"""`scripts/import_labels.py` against 1,291 synthetic answer files (tests/fixtures/label, made by
`scripts/make_label_cases.py`). The website's tests read the same files. No answer here was given by a person.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def _script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


maker = _script("make_label_cases")
importer = _script("import_labels")
CHATS = (maker.OUT / maker.CHATS_FILE).read_bytes()
SHA = json.loads((maker.OUT / maker.META_FILE).read_bytes())["chats_sha256"]
CASES = [json.loads(line) for line in (maker.OUT / maker.CASES_FILE).read_bytes().splitlines()]
IDS = [f"c{number:02}" for number in range(1, 61)]
WHOLE = next(case for case in CASES if case["family"] == "all 120 answers")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Stands for evals/judges, with the synthetic chats in it."""
    judges = tmp_path / "judges"
    judges.mkdir()
    (judges / "chats-v1.jsonl").write_bytes(CHATS)
    (judges / "chats-v1.meta.json").write_bytes((maker.OUT / maker.META_FILE).read_bytes())
    return judges


def _expected(case: dict[str, Any]) -> dict[tuple[str, str], str]:
    letters = zip(maker.SLOTS, case["answers"], strict=True)
    return {slot: maker.WORDS[letter] for slot, letter in letters if letter != "-"}


def test_the_cases_are_enough_distinct_marked_and_up_to_date() -> None:
    assert len(CASES) >= 1000
    assert len({case["sha256"] for case in CASES}) == len(CASES)
    assert all(case["synthetic"] is True for case in CASES)
    assert maker.main(["--check"]) == 0
    assert all(maker.sha256(maker.build(case, SHA)) == case["sha256"] for case in CASES)


def test_every_case(tmp_path: Path, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Through the command, as a person runs it: the file, the exit code, the words on the screen and the result."""
    sent, target = tmp_path / "sent.txt", folder / "labels-v1.jsonl"
    wrong = []
    for case in CASES:
        want = case["want"]
        text = maker.build(case, SHA)
        sent.write_bytes(text.encode("utf-8"))
        exit_code = importer.main([str(sent)], folder)
        screen = capsys.readouterr().out
        try:
            got, line = "ok", 0
            labels = importer.read_labels(text, SHA, IDS)
            if importer.missing(labels.answers, IDS):
                got = "missing"
            good = labels.answers == _expected(case)
        except importer.LabelError as e:
            got, line, good = e.code, e.line, True
        good = good and (got, line) == (want["import"], want["line"]) and exit_code == (got != "ok")
        if got == "ok":
            saved = target.read_bytes().decode("ascii").splitlines() if target.exists() else []
            good = good and sorted(saved) == sorted(maker.plain_lines(case, SHA))
            for at, question in enumerate(maker.QUESTIONS):
                counts = Counter(case["answers"][at::2])
                shown = f"yes {counts['y']}, no {counts['n']}, not sure {counts['u']}"
                good = good and f"{importer.QUESTIONS[question]}  {shown}" in screen
            target.unlink(missing_ok=True)
        else:
            good = good and not target.exists() and "Nothing was saved." in screen
        if got == "missing":
            gaps = [slot for slot, letter in zip(maker.SLOTS, case["answers"], strict=True) if letter == "-"]
            listed = [f"  {chat}  {importer.QUESTIONS[question]}" for chat, question in gaps]
            good = good and f"{len(gaps)} of 120 answers are missing:\n" + "\n".join(listed) + "\n" in screen
        if not good:
            wrong.append((case["id"], case["family"], want, got, line))
    assert wrong == []


def test_an_existing_file_is_never_replaced(tmp_path: Path, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sent, target = tmp_path / "sent.txt", folder / "labels-v1.jsonl"
    sent.write_bytes(maker.build(WHOLE, SHA).encode())
    target.write_bytes(b"older labels\n")
    assert importer.main([str(sent)], folder) == 1
    assert target.read_bytes() == b"older labels\n"
    assert "New labels are v2" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["chats-v1.jsonl", "chats-v1.meta.json"])
def test_no_chats(tmp_path: Path, folder: Path, capsys: pytest.CaptureFixture[str], name: str) -> None:
    sent = tmp_path / "sent.txt"
    sent.write_bytes(maker.build(WHOLE, SHA).encode())
    (folder / name).unlink()
    assert importer.main([str(sent)], folder) == 1
    assert "is missing. Make the chats first." in capsys.readouterr().out
    (folder / name).write_bytes(b"{}\n")
    assert importer.main([str(sent)], folder) == 1
    assert not (folder / "labels-v1.jsonl").exists()


def test_changed_chats_are_refused_but_windows_line_ends_are_not(tmp_path: Path, folder: Path) -> None:
    sent = tmp_path / "sent.txt"
    sent.write_bytes(maker.build(WHOLE, SHA).encode())
    (folder / "chats-v1.jsonl").write_bytes(CHATS.replace(b"TEST", b"TEXT", 1))
    assert importer.main([str(sent)], folder) == 1
    (folder / "chats-v1.jsonl").write_bytes(CHATS.replace(b"\n", b"\r\n"))
    assert importer.main([str(sent)], folder) == 0


def test_files_that_are_no_text(tmp_path: Path, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sent = tmp_path / "sent.txt"
    assert importer.main([str(sent)], folder) == 1  # not there
    for content in (b"", b"\n\n", b"\xff\xfe\x00", b"\x00" * 100, b"[" * 100_000):
        sent.write_bytes(content)
        assert importer.main([str(sent)], folder) == 1
    assert capsys.readouterr().out.count("Nothing was saved.") == 6


def test_a_day_that_does_not_exist_is_refused() -> None:
    text = maker.build(WHOLE, SHA)
    for bad in ("2026-02-30T10:00:00.000Z", "2026-12-01T24:00:00.000Z", "2026-12-01T10:60:00.000Z"):
        for line in (0, 5):
            lines = text.splitlines()
            lines[line] = lines[line][: lines[line].rindex('"20')] + f'"{bad}"}}'
            with pytest.raises(importer.LabelError) as refused:
                importer.read_labels("\n".join(lines), SHA, IDS)
            assert refused.value.code == ("bad_row" if line else "bad_head")


def test_answers_given_with_a_wrong_clock_are_taken(tmp_path: Path, folder: Path) -> None:
    """The page writes 1 January 2000 when the phone's clock is in another century."""
    page = (ROOT / "web" / "src" / "features" / "label" / "labels.ts").read_text(encoding="utf-8")
    assert "NO_TIME = '2000-01-01T00:00:00.000Z'" in page
    sent = tmp_path / "sent.txt"
    text = re.sub(r'"20[^"]*Z"', '"2000-01-01T00:00:00.000Z"', maker.build(WHOLE, SHA))
    sent.write_bytes(text.encode())
    assert importer.main([str(sent)], folder) == 0
    assert (folder / "labels-v1.jsonl").read_bytes() == text.encode()


def test_test_answers_can_never_pass_for_real_ones() -> None:
    """They name the synthetic chats, and real chats have another checksum."""
    with pytest.raises(importer.LabelError, match="belong to other chats"):
        importer.read_labels(maker.build(WHOLE, SHA), "0" * 64, IDS)
