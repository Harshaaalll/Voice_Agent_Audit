from collections import Counter

from voice_agent_audit.rag.embed import HashEmbedder
from voice_agent_audit.rag.gold import GOLD
from voice_agent_audit.rag.metrics import evaluate
from voice_agent_audit.rag.policy import CHUNK_LIST
from voice_agent_audit.rag.retrievers import BM25

STYLES = {"english", "hinglish", "hindi_roman"}
# Chunks allowed to have fewer than 2 gold queries. Empty: every chunk currently has >= 2.
UNDER_COVERED_ALLOWLIST: set[str] = set()


def test_gold_size_unique_ids_styles():
    ids = {c["id"] for c in CHUNK_LIST}
    assert len(GOLD) == 68
    qs = [q for q, _, _ in GOLD]
    assert len(qs) == len(set(qs))
    for q, rel, style in GOLD:
        assert rel and set(rel) <= ids, q
        assert style in STYLES, q


def test_every_chunk_has_two_queries_or_is_allowlisted():
    cnt = Counter(i for _, rel, _ in GOLD for i in rel)
    low = {c["id"] for c in CHUNK_LIST if cnt[c["id"]] < 2}
    assert low == UNDER_COVERED_ALLOWLIST, sorted(low ^ UNDER_COVERED_ALLOWLIST)


def test_evaluate_keys_and_script_groups():
    res = evaluate(BM25(CHUNK_LIST), GOLD)
    for key in ("k", "overall", "by_style", "latency_ms", "_rankings"):
        assert key in res
    n_roman = sum(1 for g in GOLD if g[2] in ("hinglish", "hindi_roman"))
    n_en = sum(1 for g in GOLD if g[2] == "english")
    assert res["by_script_group"]["roman_hindi"]["n"] == n_roman
    assert res["by_script_group"]["english"]["n"] == n_en
    assert n_roman + n_en == len(GOLD)
    assert sum(v["n"] for v in res["by_style"].values()) == len(GOLD)
