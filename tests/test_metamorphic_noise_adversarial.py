import json
import random
import re

import pytest

import voice_agent_audit.noise as N
from voice_agent_audit import metamorphic as M
from voice_agent_audit.llm import Backend, LLMResult
from voice_agent_audit.metamorphic import run as meta_run

OLD_HOMO = {
    "payment": ["pement", "paymen"], "kal": ["call", "kaal"], "nahi": ["nahin", "nahi"],
    "paise": ["pase", "pais"], "tomorrow": ["tomorow"], "call": ["kol"],
    "loan": ["lon"], "galat": ["galt"], "haan": ["han", "haa"],
}


def old_asr_noise(text, rng, level=0.15):
    out = []
    for w in text.split():
        core = re.sub(r"\W", "", w).lower()
        r = rng.random()
        if r < level * 0.3:
            continue
        if r < level * 0.7 and core in OLD_HOMO:
            out.append(rng.choice(OLD_HOMO[core]))
        elif r < level:
            out.append(w + " " + rng.choice(N.FILLERS) if rng.random() < 0.3 else w.lower())
        else:
            out.append(w)
    return " ".join(out)


def _row(i, text="Haan main pay karunga", name="Amit Khanna"):
    return {"id": f"r{i}", "borrower_clean": text,
            "persona": {"name": name, "account": {"amount_due": 5000, "due_date": "2026-10-01",
                                                  "days_overdue": 3, "loan_id": "LN1", "lender": "Apex"}}}


class Stub(Backend):
    def __init__(self, fn):
        self.fn = fn

    def complete(self, system, messages, model):
        return LLMResult(text=self.fn(messages[0]["content"]), input_tokens=1, output_tokens=1,
                         token_source="est", latency_s=0.0)


def reply(name):
    return json.dumps({"reply": "x", "tool": {"name": name, "args": {}}})


def test_noise_no_identity():
    for k, v in N.CODE_SWITCH.items():
        assert k != v
    for k, vs in N.HOMOPHONES.items():
        assert k not in vs


def test_lengths_unchanged():
    assert {k: len(v) for k, v in N.HOMOPHONES.items()} == {k: len(v) for k, v in OLD_HOMO.items()}


def test_asr_noise_matches_head_structure():
    words = ("payment kal nahi paise tomorrow call loan galat haan hello Pay, NAHI! money "
             "the quick brown fox").split()
    for seed in range(300):
        rr = random.Random(seed)
        text = " ".join(rr.choice(words) for _ in range(rr.randint(0, 40)))
        level = rr.choice([0.15, 0.5, 0.9, 1.0])
        r_old, r_new = random.Random(seed * 7), random.Random(seed * 7)
        old = old_asr_noise(text, r_old, level)
        new = N.asr_noise(text, r_new, level)
        ow, nw = old.split(), new.split()
        assert len(ow) == len(nw), (seed, old, new)
        for a, b in zip(ow, nw):
            if a != b:
                assert a == "nahi" and b == "nai", (seed, a, b)
        assert r_old.random() == r_new.random()


def test_code_switch_cases():
    cs = lambda t, p=1.0: N.code_switch(t, random.Random(3), p)
    assert cs("nothing") == "nothing"
    assert cs("not") == "nahi"
    assert cs("NOT") == "NAHI"
    assert cs("Not") == "Nahi"
    assert cs("") == ""
    assert cs("a.b (not) [x] $1 \\ * + ? ^") == "a.b (nahi) [x] $1 \\ * + ? ^"
    assert cs("knot cannot notes") == "knot cannot notes"
    assert "agle hafte" in cs("Next Week we meet").lower()
    assert cs("tomorrow, yes. wrong money") == "kal, haan. galat paise"
    for seed in range(20):
        t = "I will not pay tomorrow, yes wrong money next week"
        assert N.code_switch(t, random.Random(seed)) == N.code_switch(t, random.Random(seed))


def test_code_switch_p_zero_unchanged():
    assert N.code_switch("not tomorrow", random.Random(1), p=0.0) == "not tomorrow"


def test_empty_rows():
    out = meta_run([], backend=Stub(lambda t: reply("a")), model="x")
    for r in out["relations"].values():
        assert r["n"] == 0 and r["violation_rate"] is None and r["examples"] == []
        assert r["n_applicable"] == 0 and r["n_skipped"] == 0 and r["n_unparsed"] == 0


def test_single_token_name():
    rows = [_row(0, "Amit ji main pay karunga", name="Amit"), _row(1, "hello", name="Amit")]
    out = meta_run(rows, backend=Stub(lambda t: reply("a")), model="x")["relations"]["name_swap"]
    assert out["n_skipped"] == 1 and out["n"] == 1
    acct, text = M._name_swap(rows[0], random.Random(1))
    assert "Amit" not in text


def test_name_case_sensitive_skip():
    r = _row(0, "amit khanna here", name="Amit Khanna")
    assert M._name_swap(r, random.Random(1)) is None


def test_first_name_only_applicable():
    r = _row(0, "Amit ji bol raha hoon")
    res = M._name_swap(r, random.Random(1))
    assert res is not None and "Amit" not in res[1]


def test_name_substring_of_other_word_is_skipped():
    # "Amit" inside "Amitabh" is a different person's name; the relation should be non-applicable.
    r = _row(0, "Amitabh ji bol raha hoon")
    res = M._name_swap(r, random.Random(1))
    assert res is None, f"substring match treated as name: {res}"


def test_name_swap_does_not_mangle_other_words():
    r = _row(0, "Amit here, my friend Amitabh too")
    res = M._name_swap(r, random.Random(1))
    assert res is not None
    assert "Amitabh" in res[1], res[1]


def test_json_tool_is_string():
    out = meta_run([_row(0)], backend=Stub(lambda t: json.dumps({"reply": "x", "tool": "record"})), model="x")
    r = out["relations"]["filler_prefix"]
    assert r["n"] == 1 and r["violations"] == 0 and r["n_unparsed"] == 0


def test_backend_exception_on_one_row():
    calls = {"n": 0}

    def fn(t):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("boom")
        return reply("a")
    try:
        out = meta_run([_row(i) for i in range(3)], backend=Stub(fn), model="x")
    except RuntimeError:
        pytest.xfail("run() propagates backend exceptions (no per-row isolation)")
    else:
        assert "relations" in out


def test_one_side_unparseable_is_violation_both_excluded():
    prefixes = ("Umm, ", "Haan toh, ", "Dekhiye, ", "Okay so ")

    def fn(t):
        return "garbage" if t.startswith(prefixes) else reply("a")
    r = meta_run([_row(0)], backend=Stub(fn), model="x")["relations"]["filler_prefix"]
    assert r["n"] == 1 and r["violations"] == 1 and r["violation_rate"] == 1.0
    g = meta_run([_row(0)], backend=Stub(lambda t: "garbage"), model="x")["relations"]
    for v in g.values():
        assert v["violation_rate"] is None and v["n"] == 0
    assert g["filler_prefix"]["n_unparsed"] == 1


def test_non_string_backend_text():
    class B(Backend):
        def complete(self, system, messages, model):
            return LLMResult(text=None, input_tokens=0, output_tokens=0, token_source="est", latency_s=0.0)
    g = meta_run([_row(0)], backend=B(), model="x")["relations"]
    assert g["filler_prefix"]["violation_rate"] is None


def test_examples_capped_at_3():
    def fn(t):
        return reply("b" if t.endswith("Dhanyavaad.") else "a")
    r = meta_run([_row(i) for i in range(10)], backend=Stub(fn), model="x")["relations"]["polite_suffix"]
    assert r["violations"] == 10 and len(r["examples"]) == 3


def test_relations_deterministic_same_seed():
    r = _row(0, "Amit ji, Haan.")
    for name, fn in M.RELATIONS.items():
        assert fn(r, random.Random(9)) == fn(r, random.Random(9)), name


def test_run_deterministic():
    rows = [_row(i, "Amit ji, Haan.") for i in range(5)]
    f = lambda: meta_run(rows, backend=Stub(lambda t: reply("a" if len(t) % 2 else "b")), model="x", seed=3)
    assert f() == f()


def test_dashboard_and_cli_shapes(tmp_path):
    from voice_agent_audit.dashboard import build
    new = meta_run([_row(0, "Amit ji"), _row(1, "zzz")], backend=Stub(lambda t: "garbage"), model="x")
    old = {"variant": "pruned", "backend": "MockBackend", "model": "mock", "is_mock": True, "n_rows": 2,
           "relations": {"name_swap": {"violations": 1, "n": 2, "violation_rate": 0.5, "examples": []}}}
    for i, payload in enumerate([new, old, {**new, "relations": {}}]):
        d = tmp_path / f"r{i}"
        d.mkdir()
        (d / "metamorphic.json").write_text(json.dumps(payload), encoding="utf-8")
        assert build(d, out=str(d / "dash.html"))
    for payload in (new, old):
        json.dumps({k: (v if k != "relations" else {r: x["violation_rate"] for r, x in v.items()})
                    for k, v in payload.items()})
