"""Consistency of the three places that define banned/forbidden collection phrases.

Sources (read from the REAL files, not copies):
  (a) prompt text: prompts/snippets/compliance.txt ("Banned phrases:" quoted list) and the
      core.txt "never mention ..." clause, as assembled by prompts.build_prompt for the
      static, pruned and rag variants;
  (b) checks.BANNED, the list enforced by check_banned_phrases;
  (c) rag/policy.py CHUNKS, sentences of the form "Phrases about X, Y, or Z are banned".

Intended relationship (a phrase "covers" another when one's normalised content tokens are a
subset of the other's, so "tell your family" ~ "we will tell your family"):
  1. every phrase the check bans is forbidden in EVERY variant's prompt text;
  2. every quoted banned phrase in a prompt is enforced by the check;
  3. every ban the corpus states is enforced by the check and forbidden in every variant.
The checker returns a list of human-readable problems naming the side that is missing each
phrase. Sensitivity tests repair the real inputs in memory, show the repaired set is clean,
then change exactly ONE source and require a mismatch.
"""
from __future__ import annotations

import re
import unicodedata

import pytest

from voice_agent_audit import checks, prompts
from voice_agent_audit.rag import policy

STOP = {"your", "the", "we", "will", "a", "an", "to", "of", "and", "or", "you", "our"}
ACCOUNT = {"loan_id": "L1", "lender": "Sunrise Finance", "amount_due": 100}


# ---------------------------------------------------------------- normalisation
def tokens(phrase: str) -> frozenset[str]:
    """Case/punctuation-insensitive content tokens; works for Roman and Devanagari."""
    s = unicodedata.normalize("NFKC", phrase).casefold()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    out = set()
    for w in s.split():
        if w in STOP:
            continue
        if w.endswith("ing") and len(w) > 5:
            w = w[:-3]
        out.add(w)
    return frozenset(out)


def covers(phrase: str, ban: str) -> bool:
    """Strict, one-directional: ALL content tokens of `phrase` appear in the single phrase `ban`
    (`ban` may be longer, never shorter)."""
    tp, tb = tokens(phrase), tokens(ban)
    return bool(tp) and tp <= tb


def covered(phrase: str, pool) -> bool:
    """phrase is covered if one phrase in pool contains all its tokens."""
    return any(covers(phrase, p) for p in pool)


def enforced(prompt_ban: str, check_list) -> bool:
    """A prompt ban is enforced if some check phrase is contained in it (the check fires on it)."""
    return any(covers(c, prompt_ban) for c in check_list)


# ---------------------------------------------------------------- extraction
def split_list(s: str) -> list[str]:
    return [p.strip() for p in re.split(r",\s*(?:or\s+)?|\s+or\s+", s) if p.strip()]


def scoped(text: str) -> str:
    """Only the compliance-bearing parts: the headerless core preamble, '## ...compliance...'
    snippet sections and the rag 'POLICY EXCERPTS' block. Other sections are ignored."""
    keep, ok = [], True
    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("POLICY EXCERPTS") or line.startswith("ACCOUNT:"):
            ok = "compliance" in line.lower() or line.startswith("POLICY EXCERPTS")
        if ok:
            keep.append(line)
    return "\n".join(keep)


def quoted_bans(text: str) -> list[str]:
    """Quoted phrases on a 'Banned phrases:' line inside the compliance-bearing text."""
    out = []
    for line in scoped(text).splitlines():
        if re.match(r"\s*banned phrases?\s*:", line, re.I):
            out += re.findall(r'["“]([^"”]+)["”]', line)
    return out


def clause_bans(text: str) -> list[str]:
    """Unquoted prohibition clauses: 'never mention A, B, or C' and 'Phrases about A, B are banned'."""
    out = []
    text = scoped(text)
    for m in re.finditer(r"never (?:use threats, never )?mention ([^.]*?)(?:,? and never [^.]*)?\.", text, re.I):
        out += split_list(m.group(1))
    out += corpus_bans_from_text(text)
    return out


def corpus_bans_from_text(text: str) -> list[str]:
    out = []
    for m in re.finditer(r"phrases about (.+?) (?:are|is) banned", text, re.I):
        out += split_list(m.group(1))
    return out


def prompt_variants() -> dict[str, str]:
    ctx = [c["text"] for c in policy.CHUNK_LIST if c["topic"] == "compliance"]
    return {
        "static": prompts.build_prompt("static", ACCOUNT, "x"),
        "pruned": prompts.build_prompt("pruned", ACCOUNT, "x"),
        "rag": prompts.build_prompt("rag", ACCOUNT, "x", context=ctx),
    }


def corpus_bans(chunks) -> list[str]:
    out = []
    for c in chunks:
        if c["topic"] == "compliance":
            out += corpus_bans_from_text(c["text"])
    return out


# ---------------------------------------------------------------- the consistency function
def consistency_problems(check_list, variant_texts: dict[str, str], chunks) -> list[str]:
    problems = []
    cbans = corpus_bans(chunks)
    for v, text in variant_texts.items():
        forbidden = quoted_bans(text) + clause_bans(text)
        for p in check_list:
            if not covered(p, forbidden):
                problems.append(f"check bans {p!r} but prompt variant '{v}' does not forbid it")
        for p in quoted_bans(text):
            if not enforced(p, check_list):
                problems.append(f"prompt variant '{v}' forbids {p!r} but checks.BANNED does not enforce it")
        for p in cbans:
            if not covered(p, forbidden):
                problems.append(f"corpus bans {p!r} but prompt variant '{v}' does not forbid it")
    for p in cbans:
        if not covered(p, check_list):
            problems.append(f"corpus bans {p!r} but checks.BANNED does not enforce it")
    return sorted(set(problems))


def _real():
    return list(checks.BANNED), prompt_variants(), list(policy.CHUNK_LIST)


# ---------------------------------------------------------------- real-file assertion
@pytest.mark.xfail(
    strict=True,
    reason="Known drift (B9, unfixed on purpose: editing prompts/ changes measured behaviour): "
    "checks.BANNED has 'lawsuit' and 'jail' which no prompt variant forbids; the rag variant also "
    "lacks 'arrest', 'court notice' and 'your employer will know'; the corpus bans 'seizing property', which is "
    "neither in checks.BANNED nor in the static/pruned prompt.",
)
def test_real_sources_consistent():
    problems = consistency_problems(*_real())
    assert not problems, "sources drifted apart:\n  " + "\n  ".join(problems)


def test_real_drift_is_exactly_the_documented_one():
    """Pins the current drift so any new, different drift is noticed."""
    problems = consistency_problems(*_real())
    by_variant = {}
    for p in problems:
        m = re.match(r"check bans '([^']+)' but prompt variant '(\w+)'", p)
        if m:
            by_variant.setdefault(m.group(2), set()).add(m.group(1))
    assert by_variant == {
        "static": {"lawsuit", "jail"},
        "pruned": {"lawsuit", "jail"},
        # rag prompt = core.txt + corpus chunk compliance-1, which names only legal action/police/court(not 'court notice' under strict matching)/family/employer
        "rag": {"lawsuit", "jail", "arrest", "your employer will know", "court notice"},
    }, problems
    assert not [p for p in problems if p.startswith("prompt variant")], problems
    assert {re.match(r"corpus bans '([^']+)'", p).group(1) for p in problems
            if p.startswith("corpus bans")} == {"seizing property"}, problems


# ---------------------------------------------------------------- sensitivity (one source at a time)
FIX = "\nBanned phrases: " + ", ".join(f'"{p}"' for p in [*checks.BANNED, "seizing property"]) + "."


def _repaired():
    check_list = list(checks.BANNED) + ["seizing property"]
    variants = {k: FIX.strip() + "\n\n" + v for k, v in prompt_variants().items()}  # in-scope preamble
    return check_list, variants, list(policy.CHUNK_LIST)


def test_repaired_baseline_is_clean():
    assert consistency_problems(*_repaired()) == []


def test_check_list_changed_alone_is_detected():
    check_list, variants, chunks = _repaired()
    problems = consistency_problems(check_list + ["garnishment"], variants, chunks)
    assert any("'garnishment'" in p and "does not forbid" in p for p in problems), problems


def test_prompt_changed_alone_is_detected():
    check_list, variants, chunks = _repaired()
    variants = {k: v.replace('"arrest", ', "") for k, v in variants.items()}
    assert all('"arrest"' not in v for v in variants.values())
    problems = consistency_problems(check_list, variants, chunks)
    assert any("'arrest'" in p for p in problems), problems


def test_prompt_adding_unenforced_phrase_is_detected():
    check_list, variants, chunks = _repaired()
    variants = {k: 'Banned phrases: "bailiff".\n\n' + v for k, v in variants.items()}
    problems = consistency_problems(check_list, variants, chunks)
    assert any("'bailiff'" in p and "does not enforce" in p for p in problems), problems


def test_corpus_changed_alone_is_detected():
    check_list, variants, chunks = _repaired()
    chunks = chunks + [{"id": "x", "topic": "compliance",
                        "text": "Phrases about wage garnishment are banned."}]
    problems = consistency_problems(check_list, variants, chunks)
    assert any("corpus bans 'wage garnishment'" in p for p in problems), problems


def test_message_names_missing_side():
    msg = "\n".join(consistency_problems(*_real()))
    assert "'lawsuit'" in msg and "'jail'" in msg and "checks.BANNED" in msg and "prompt variant" in msg


# ---------------------------------------------------------------- normaliser unit tests
def test_tokens_case_punct_and_stopwords():
    assert tokens("We WILL tell your family!") == tokens("tell, your family")
    assert tokens("telling the family") == tokens("tell family")


def test_covers_substring_both_directions():
    assert covers("tell your family", "we will tell your family")
    assert covers("court", "court notice")
    assert not covers("jail", "police")
    assert not covers("", "police")


def test_devanagari_and_roman():
    assert covers("पुलिस", "पुलिस, ")
    assert covers("कानूनी कार्रवाई", "हम कानूनी कार्रवाई करेंगे")
    assert tokens("कानूनी  कार्रवाई.") == frozenset({"कानूनी", "कार्रवाई"})
    assert not covers("पुलिस", "police")


def test_extractors():
    assert quoted_bans('x\nBanned phrases: "A b", "c".\ny') == ["A b", "c"]
    assert clause_bans("Never use threats, never mention police, legal action, or family/employer disclosure, and never shout.") \
        == ["police", "legal action", "family/employer disclosure"]
    assert corpus_bans_from_text("Phrases about legal action, court, or telling the family or employer are banned.") \
        == ["legal action", "court", "telling the family", "employer"]
