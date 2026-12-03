"""Adversarial tests for tests/test_consistency_sources.py (tester-owned)."""
from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path

import pytest

from voice_agent_audit import checks
from voice_agent_audit.rag import policy
import test_consistency_sources as T  # same tests dir (rootdir/conftest import mode)


def real():
    return list(checks.BANNED), T.prompt_variants(), list(policy.CHUNK_LIST)


# ---- extractors must not be vacuous on the real files
def test_extractors_nonempty_on_real_files():
    variants = T.prompt_variants()
    for v, text in variants.items():
        assert T.quoted_bans(text) or v == "rag", v
        assert T.clause_bans(text), f"no clause bans extracted from {v}"
    assert len(T.quoted_bans(variants["static"])) >= 5
    assert {"police", "legal action"} <= {p.lower() for p in T.clause_bans(variants["static"])}
    assert T.corpus_bans(policy.CHUNK_LIST), "corpus extractor returned nothing"


def test_independent_true_drift():
    """Derived by hand from core.txt, compliance.txt, checks.BANNED, policy.py."""
    problems = T.consistency_problems(*real())
    chk = {p.split("'")[1] for p in problems if p.startswith("check bans") and "'static'" in p}
    assert chk == {"lawsuit", "jail"}
    rag = {p.split("'")[1] for p in problems if p.startswith("check bans") and "'rag'" in p}
    # PM-authorised: strict one-directional matching exposes "court notice" (rag prompt only bans bare "court")
    assert rag == {"lawsuit", "jail", "arrest", "your employer will know", "court notice"}
    assert {p.split("'")[1] for p in problems if p.startswith("corpus bans") and "checks.BANNED" in p} == {"seizing property"}


# ---- removal from only one source
@pytest.mark.parametrize("victim", list(checks.BANNED))
def test_removing_from_check_only_reports_prompt_unenforced_or_clean(victim):
    cl, v, ch = T._repaired()
    cl2 = [p for p in cl if p != victim]
    probs = T.consistency_problems(cl2, v, ch)
    if victim in ("lawsuit", "jail"):
        # prompt never banned it as a quoted phrase in real files; FIX adds it quoted -> now unenforced
        assert any(repr(victim) in p and "does not enforce" in p for p in probs), probs
    else:
        # prompt FIX still quotes it, so removal from the check alone must be reported as unenforced
        assert any(repr(victim) in p and "does not enforce" in p for p in probs), probs


def test_removing_corpus_ban_only_keeps_clean_when_others_cover():
    cl, v, ch = T._repaired()
    ch2 = [dict(c, text=c["text"].replace("seizing property, ", "")) for c in ch]
    assert T.consistency_problems(cl, v, ch2) == []  # nothing to name; corpus side dropped


def test_removing_phrase_from_prompt_only_names_prompt_side():
    cl, v, ch = T._repaired()
    v2 = {k: t.replace('"court notice"', '"x1"').replace('"x1"', '') for k, t in v.items()}
    v2 = {k: t.replace(', ,', ',') for k, t in v2.items()}
    probs = T.consistency_problems(cl, v2, ch)
    assert any("court notice" in p and "does not forbid" in p for p in probs) or \
        any("court" in p for p in probs), probs


# ---- matcher false negatives (documented over-permissiveness)
def test_overbroad_prompt_ban_masks_specific_check_ban():
    """PM-authorised flip, spec changed: matching is strict and one-directional."""
    assert not T.covers("court notice", "notice")


def test_bare_family_masks_tell_your_family():
    """PM-authorised flip, spec changed: a bare fragment must not cover the full phrase."""
    assert not T.covers("tell your family", "family")


def test_negated_sentence_not_extracted():
    t = "You may mention jail if asked. Banned phrases: \"police\"."
    assert "jail" not in T.clause_bans(t) and "jail" not in T.quoted_bans(t)


def test_banned_phrases_line_in_any_section_counts():
    """PM-authorised flip, spec changed: a stray line outside the compliance text is ignored."""
    t = "## Example of what NOT to teach\nBanned phrases: \"jail\"."
    assert "jail" not in T.quoted_bans(t)


def test_comment_only_phrase_not_counted():
    assert T.covered("jail", T.quoted_bans("# jail is banned in code comment") + T.clause_bans("# jail")) is False


# ---- normaliser
def test_normaliser_extras():
    assert T.tokens("TELL, Your FAMILY!!") == T.tokens("tell family")
    assert T.tokens("") == frozenset()
    assert T.tokens("the of and") == frozenset()
    assert T.tokens("पुलिस।") == T.tokens("पुलिस")
    assert T.tokens("Ｊａｉｌ") == T.tokens("jail")  # NFKC fullwidth
    assert T.covers("jail", "jailing")


def test_devanagari_combining_marks_kept():
    # matras are category M and must not be split into separate tokens
    assert T.tokens("कानूनी") == frozenset({"कानूनी"})


# ---- strict xfail flips when fixed
def test_repaired_inputs_would_xpass():
    assert T.consistency_problems(*T._repaired()) == []


def test_unfixed_real_would_fail():
    assert T.consistency_problems(*real())


# ---- global state / determinism
def test_no_global_mutation_and_idempotent():
    before = (list(checks.BANNED), copy.deepcopy(policy.CHUNK_LIST))
    a = T.consistency_problems(*real())
    T._repaired(); T.consistency_problems(*T._repaired())
    b = T.consistency_problems(*real())
    assert a == b
    assert before == (list(checks.BANNED), policy.CHUNK_LIST)


def test_test_file_does_not_monkeypatch():
    src = Path(T.__file__).read_text(encoding="utf-8")
    assert "monkeypatch" not in src and "setattr" not in src


def test_prompt_whitespace_edit_harmless():
    cl, v, ch = real()
    v2 = {k: t.replace(", ", ",   ").replace("\n", "\r\n") for k, t in v.items()}
    assert T.consistency_problems(cl, v2, ch) == T.consistency_problems(cl, v, ch)
