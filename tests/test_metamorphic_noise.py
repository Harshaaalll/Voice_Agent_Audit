import json
import random

import voice_agent_audit.noise as N
from voice_agent_audit.llm import Backend, LLMResult
from voice_agent_audit.metamorphic import run as meta_run

OLD_LENGTHS = {"payment": 2, "kal": 2, "nahi": 2, "paise": 2, "tomorrow": 1, "call": 1, "loan": 1,
               "galat": 1, "haan": 2}


def test_no_identity_entries():
    for k, v in N.CODE_SWITCH.items():
        assert v != k
    for k, vs in N.HOMOPHONES.items():
        assert all(v != k for v in vs), k


def test_homophone_lengths_preserved():
    assert {k: len(v) for k, v in N.HOMOPHONES.items()} == OLD_LENGTHS


def test_asr_noise_deterministic_and_same_draws():
    t = "payment kal nahi paise haan loan galat tomorrow call " * 5
    assert N.asr_noise(t, random.Random(5), 0.9) == N.asr_noise(t, random.Random(5), 0.9)
    r1, r2 = random.Random(5), random.Random(5)
    N.asr_noise(t, r1, 0.9)
    N.asr_noise(t, r2, 0.9)
    assert r1.random() == r2.random()


def test_code_switch():
    rng = lambda: random.Random(1)
    assert N.code_switch("nothing here", rng(), p=1.0) == "nothing here"
    assert N.code_switch("payment call", rng(), p=1.0) == "payment call"
    assert N.code_switch("I will not pay", rng(), p=1.0) == "I will nahi pay"
    assert N.code_switch("Not today", rng(), p=1.0) == "Nahi today"
    assert N.code_switch("not wrong money", rng()) == N.code_switch("not wrong money", rng())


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


def test_name_swap_skipped_when_absent():
    rows = [_row(0, "Haan main pay karunga"), _row(1, "Amit ji main pay karunga")]
    out = meta_run(rows, backend=Stub(lambda t: reply("a")), model="x")["relations"]["name_swap"]
    assert out["n_skipped"] == 1 and out["n_applicable"] == 1 and out["n"] == 1
    assert out["violation_rate"] == 0.0


def test_lowercase_skipped_when_noop():
    rows = [_row(0, "haan main pay karunga"), _row(1, "Haan, main pay karunga.")]
    out = meta_run(rows, backend=Stub(lambda t: reply("a")), model="x")["relations"]["lowercase_no_punct"]
    assert out["n_skipped"] == 1 and out["n"] == 1


def test_fenced_replies_parsed():
    out = meta_run([_row(0)], backend=Stub(lambda t: "```json\n" + reply("a") + "\n```"), model="x")
    r = out["relations"]["filler_prefix"]
    assert r["n"] == 1 and r["n_unparsed"] == 0 and r["violation_rate"] == 0.0


def test_garbage_backend_not_zero_violations():
    rows = [_row(i) for i in range(4)]
    out = meta_run(rows, backend=Stub(lambda t: "not json"), model="x")
    for name in ("filler_prefix", "amount_change", "polite_suffix"):
        r = out["relations"][name]
        assert r["n_unparsed"] == 4 and r["n"] == 0 and r["violation_rate"] is None


def test_decision_change_is_violation_and_keys():
    rows = [_row(i) for i in range(3)]
    out = meta_run(rows, backend=Stub(lambda t: reply("end" if t.startswith("Umm") or t.startswith("Haan toh")
                                                    or t.startswith("Dekhiye") or t.startswith("Okay") else "a")),
                   model="x")
    r = out["relations"]["filler_prefix"]
    assert r["violations"] == 3 and r["violation_rate"] == 1.0 and r["examples"]
    for v in out["relations"].values():
        assert {"violations", "n", "violation_rate", "examples", "n_applicable", "n_skipped",
                "n_unparsed"} <= set(v)


def test_empty_rows_no_crash():
    out = meta_run([], backend=Stub(lambda t: reply("a")), model="x")
    assert all(v["n"] == 0 and v["violation_rate"] is None for v in out["relations"].values())


def test_dashboard_and_cli_shape(tmp_path, monkeypatch, capsys):
    from voice_agent_audit.dashboard import build
    out = meta_run([_row(0)], backend=Stub(lambda t: "garbage"), model="x")
    (tmp_path / "metamorphic.json").write_text(json.dumps(out), encoding="utf-8")
    html = build(str(tmp_path), str(tmp_path / "d.html"))
    assert "metamorphic" in open(html, encoding="utf-8").read()
    # cli print expression
    json.dumps({r: x["violation_rate"] for r, x in out["relations"].items()})


def test_name_swap_whole_word_only():
    from voice_agent_audit.metamorphic import _name_swap
    row = _row(0, "Amitabh ji bol raha hoon")
    assert _name_swap(row, random.Random(1)) is None
    _, t = _name_swap(_row(0, "Amit here, my friend Amitabh too"), random.Random(1))
    assert t.endswith("here, my friend Amitabh too") and not t.startswith("Amit ")
    _, t = _name_swap(_row(0, "Amit Khanna speaking"), random.Random(1))
    assert "Amit" not in t and "Khanna" not in t
