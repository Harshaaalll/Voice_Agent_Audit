import pytest
from collections import Counter

from voice_agent_audit.rag.gold import GOLD
from voice_agent_audit.rag.metrics import evaluate
from voice_agent_audit.rag.policy import CHUNK_LIST
from voice_agent_audit.rag.retrievers import BM25


class Fake:
    def __init__(self, table):
        self.table = table

    def search(self, q, depth):
        return [(c, 1.0) for c in self.table.get(q, [])][:depth]


def test_gold_counts_by_style():
    c = Counter(s for _, _, s in GOLD)
    assert len(GOLD) == 68
    assert c["hindi_roman"] >= 19
    assert set(c) <= {"english", "hinglish", "hindi_roman"}


def test_new_block_comment_in_source():
    from pathlib import Path
    import voice_agent_audit.rag.gold as g
    txt = Path(g.__file__).read_text(encoding="utf-8")
    assert "NOT human-reviewed" in txt and "assistant-drafted" in txt


def test_no_duplicate_ids_within_a_relevant_list():
    for q, rel, _ in GOLD:
        assert len(rel) == len(set(rel)), q


def test_every_chunk_referenced_at_least_twice():
    cnt = Counter(i for _, rel, _ in GOLD for i in set(rel))
    assert [c["id"] for c in CHUNK_LIST if cnt[c["id"]] < 2] == []


def test_groups_partition_and_keys_on_real_gold():
    res = evaluate(BM25(CHUNK_LIST), GOLD)
    for key in ("k", "overall", "by_style", "latency_ms", "_rankings"):
        assert key in res
    g = res["by_script_group"]
    assert g["roman_hindi"]["n"] + g["english"]["n"] == res["overall"]["n"] == 68
    assert g["roman_hindi"]["n"] == sum(v["n"] for s, v in res["by_style"].items() if s != "english")
    for grp in g.values():
        for m in ("recall", "hit", "precision", "rr"):
            assert 0 <= grp[m] <= 1


def test_no_roman_items_omits_group_without_crash():
    f = Fake({"a": ["x"]})
    res = evaluate(f, [("a", ["x"], "english")])
    assert list(res["by_script_group"]) == ["english"]
    assert res["by_script_group"]["english"]["n"] == 1


def test_only_hinglish_omits_english():
    f = Fake({"a": ["x"]})
    res = evaluate(f, [("a", ["x"], "hinglish")])
    assert list(res["by_script_group"]) == ["roman_hindi"]
    assert res["by_style"]["hinglish"]["n"] == 1


def test_single_hindi_roman_item():
    f = Fake({"a": ["x"]})
    res = evaluate(f, [("a", ["x"], "hindi_roman")])
    assert res["by_script_group"]["roman_hindi"]["n"] == 1
    assert res["by_script_group"]["roman_hindi"]["hit"] == 1.0


def test_unknown_style_not_in_groups_but_in_overall():
    f = Fake({"a": ["x"]})
    res = evaluate(f, [("a", ["x"], "klingon")])
    assert res["by_script_group"] == {}
    assert res["overall"]["n"] == 1


def test_empty_gold_documents_behaviour():
    # Empty gold: overall agg divides by n=0 (pre-existing). Record whether it raises.
    with pytest.raises((ZeroDivisionError, IndexError, ValueError)):
        evaluate(Fake({}), [])


def test_duplicate_ids_in_relevant_list_recall_bounded():
    f = Fake({"a": ["x", "y"]})
    res = evaluate(f, [("a", ["x", "x"], "english")])
    assert res["overall"]["recall"] <= 1.0


def test_all_relevant_missing_from_ranking():
    f = Fake({"a": ["p", "q", "r"]})
    res = evaluate(f, [("a", ["x", "y"], "hinglish"), ("b", ["x"], "english")])
    for grp in res["by_script_group"].values():
        assert grp["recall"] == 0 and grp["hit"] == 0 and grp["rr"] == 0
    assert res["_rankings"][0] == ["p", "q", "r"]


def test_mixed_groups_values():
    f = Fake({"a": ["x"], "b": ["z", "x"], "c": ["x"]})
    gold = [("a", ["x"], "hinglish"), ("b", ["x"], "hindi_roman"), ("c", ["x"], "english")]
    res = evaluate(f, gold, k=1)
    assert res["by_script_group"]["roman_hindi"]["n"] == 2
    assert res["by_script_group"]["roman_hindi"]["hit"] == 0.5
    assert res["by_script_group"]["english"]["hit"] == 1.0
