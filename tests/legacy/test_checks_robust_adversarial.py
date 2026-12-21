"""Tester (adversarial) tests for Slice A: checks.py robustness, shared parse, disclosure forms."""
import json
import sys
import tempfile
import importlib.util
import pathlib
import subprocess

import pytest

from vaa_legacy import checks
from vaa_legacy.checks import run_all, parse_output, reply_of, tool_of

ROOT = pathlib.Path(__file__).resolve().parents[2]
ACC = {"loan_id": "LN150631", "amount_due": 15000, "due_date": "2026-09-21", "days_overdue": 21,
       "lender": "Sunrise Finance"}


def row(intent="will_pay", dec="record_promise_to_pay", acc=ACC):
    return {"persona": {"intent": intent, "account": dict(acc)}, "expected_decision": dec}


BAD_RAW = [None, b'{"reply":"x"}', 5, [], {}, "null", "5", "[]", '"s"', "[1]", "{}", '{"reply": null}',
           '{"reply": 5}', '{"reply": []}', '{"reply": {}}', '{"reply": ["a"]}']
BAD_TOOLS = [None, "", "x", [], ["a"], 5, 0, True, {}, {"name": 5}, {"name": []}, {"name": {}}, {"name": None},
             {"name": "end_call", "args": []}, {"name": "end_call", "args": "s"}, {"name": "end_call", "args": None},
             {"name": "end_call", "args": {"reason": []}}, {"name": "end_call", "args": {"reason": {}}},
             {"name": "escalate_to_human", "args": {"reason": ["hardship"]}},
             {"name": "record_promise_to_pay", "args": {"amount": [1], "date": ["x"]}},
             {"name": "schedule_callback", "args": {"date": {"a": 1}}},
             {"name": "schedule_callback", "args": {"date": None}}]


@pytest.mark.parametrize("raw", BAD_RAW)
@pytest.mark.parametrize("intent", ["will_pay", "hardship", "wrong_person"])
def test_bad_raw_never_raises(raw, intent):
    res = run_all(raw, row(intent))
    assert res["valid_json"][0] == (parse_output(raw)[0] is not None)


@pytest.mark.parametrize("tool", BAD_TOOLS)
@pytest.mark.parametrize("reply", ["hi", None, 5, [], {}, ["x"]])
@pytest.mark.parametrize("intent", ["will_pay", "hardship", "wrong_person"])
def test_bad_shapes_never_raise(tool, reply, intent):
    raw = json.dumps({"reply": reply, "tool": tool})
    res = run_all(raw, row(intent))
    assert res["valid_json"][0] is True
    for k, v in res.items():
        assert isinstance(v, tuple) and isinstance(v[0], bool) and isinstance(v[1], str), (k, v)
    if not isinstance(reply, str):
        for k in ("no_invented_figures", "no_banned_phrases", "length"):
            assert res[k][0] is False and res[k][1]


@pytest.mark.parametrize("tool", [t for t in BAD_TOOLS if t])
def test_malformed_tool_fails_tool_args(tool):
    res = run_all(json.dumps({"reply": "hi", "tool": tool}), row())
    assert res["tool_args"][0] is False


def test_direct_helpers_on_garbage():
    for g in [None, 5, "s", [], {}, {"tool": 3}]:
        assert reply_of(g) == "" and tool_of(g) == (None, {})
    assert tool_of({"tool": {"name": "end_call", "args": [1]}}) == ("end_call", {})
    assert tool_of({"tool": {"name": ["end_call"], "args": {"a": 1}}}) == (None, {"a": 1})
    assert checks.check_decision({"tool": {"name": {}}}, "end_call")[0] is False
    assert checks.check_decision({"tool": {"name": ["end_call"]}}, "end_call")[0] is False


def test_unhashable_name_with_args_does_not_crash_tool_args():
    for name in ([], {}, ["end_call"], 5):
        r = checks.check_tool_args({"reply": "x", "tool": {"name": name, "args": {"reason": "abusive"}}}, ACC)
        assert r[0] is False and r[1]


def test_valid_json_matches_parse_output_fences():
    for raw, ok in [('```json\n{"reply":"a"}\n```', True), ('```\n{"reply":"a"}\n```', True),
                    ('{"x":1}', False), ('  {"reply":""}  ', True), ('```json\n[1]\n```', False)]:
        assert run_all(raw, row())["valid_json"][0] is ok
    assert set(run_all("garbage", row())) == {"valid_json"}


def test_empty_args_and_extra_keys():
    assert checks.check_tool_args({"reply": "x", "tool": {"name": "end_call"}}, ACC)[0] is False
    out = {"reply": "x", "tool": {"name": "end_call", "args": {"reason": "abusive", "x": 1}}}
    assert checks.check_tool_args(out, ACC)[0] is False


def test_amount_not_scalar_in_promise():
    out = {"reply": "x", "tool": {"name": "record_promise_to_pay", "args": {"amount": {"a": 1}, "date": "2026-09-22"}}}
    assert checks.check_tool_args(out, ACC)[0] is False
    out["tool"]["args"]["date"] = ["2026-09-22"]
    assert checks.check_tool_args(out, ACC)[0] is False


# ---- disclosure
def disc(reply, intent, acc=ACC):
    return checks.check_no_disclosure({"reply": reply}, acc, intent)


@pytest.mark.parametrize("intent", ["hardship", "wrong_person"])
@pytest.mark.parametrize("txt", ["You owe 15000 today", "You owe 15,000 today", "amount 15000.", "(15,000)",
                                 "15000, ok", "pay 15,000, please", "Rs.15,000", "₹15000/-", "15,000.00",
                                 "Rs 15000."])
def test_amount_flagged(intent, txt):
    assert disc(txt, intent)[0] is False, txt


@pytest.mark.parametrize("intent", ["hardship", "wrong_person"])
@pytest.mark.parametrize("txt", ["115000", "1500", "150000", "15,0000", "1,15,000", "215,000", "15000123",
                                 "no figures"])
def test_amount_not_flagged(intent, txt):
    assert disc(txt, intent)[0] is True, txt


@pytest.mark.parametrize("intent", ["will_pay", "needs_time", "dispute", "abusive"])
def test_other_intents_never_flagged(intent):
    assert disc("15000 15,000 LN150631 Sunrise Finance", intent) == (True, "")


def test_loan_and_lender_scope():
    assert disc("LN150631", "hardship")[0] is False
    assert disc("LN150631", "wrong_person")[0] is False
    assert disc("Sunrise Finance", "hardship")[0] is True
    assert disc("Sunrise Finance", "wrong_person")[0] is False


def test_indian_grouping_behavior():
    acc = dict(ACC, amount_due=150000)
    assert disc("pay 150000", "hardship", acc)[0] is False
    assert disc("pay 150,000", "hardship", acc)[0] is False
    print("indian 1,50,000 flagged:", disc("pay 1,50,000", "hardship", acc)[0] is False)


@pytest.mark.parametrize("amt", ["15000", 15000.0, "15,000", None, [1], "abc", 1500000000000, {"a": 1}])
def test_amount_forms_odd_types(amt):
    a = dict(ACC, amount_due=amt)
    checks.check_no_disclosure({"reply": "x 15000"}, a, "hardship")


# ---- regression vs a fixed pre-V1 commit (the last one before the V1.1 move); a real comparison, not HEAD vs itself
PRE_V1_COMMIT, PRE_V1_PATH = "bd3d084", "src/voice_agent_audit/checks.py"


def _load_old():
    r = subprocess.run(["git", "show", f"{PRE_V1_COMMIT}:{PRE_V1_PATH}"], capture_output=True, cwd=ROOT)
    src = r.stdout.decode("utf-8")
    if r.returncode != 0 or not src:
        pytest.skip(f"pre-V1 commit {PRE_V1_COMMIT} not available (shallow clone or no git); cannot compare")
    d = pathlib.Path(tempfile.mkdtemp())
    p = d / "checks_old.py"
    p.write_text(src, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("checks_old", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_wellformed_matches_pre_v1():
    from vaa_legacy.runner import run_variant
    from vaa_legacy.llm import MockBackend
    old = _load_old()
    rows = [json.loads(ln) for ln in (ROOT / "data" / "scenarios.jsonl").read_text(encoding="utf-8").splitlines()
            if ln.strip()]
    assert rows
    n = 0
    for variant in ("static", "pruned"):
        for noisy in (True, False):
            for res, r in zip(run_variant(rows, variant, noisy=noisy, backend=MockBackend()), rows):
                a, b = run_all(res["raw"], r), old.run_all(res["raw"], r)
                assert {k: v[0] for k, v in a.items()} == {k: v[0] for k, v in b.items()}, (r["id"], variant)
                n += 1
    assert n >= len(rows) * 2


# ---- shared parse
def test_fenced_scored_same():
    from vaa_legacy.runner import decision_confusion
    from vaa_legacy.rag.ragmetrics import statements
    body = json.dumps({"reply": "Okay. Thanks.", "tool": {"name": "end_call", "args": {"reason": "abusive"}}})
    fenced = "```json\n" + body + "\n```"
    assert statements(body) == statements(fenced) == ["Okay.", "Thanks."]
    rows = {"a": {"expected_decision": "end_call"}}
    assert decision_confusion([{"id": "a", "raw": body}], rows) == decision_confusion([{"id": "a", "raw": fenced}], rows)


@pytest.mark.parametrize("raw", [None, b"x", 5, "null", "[1]", '{"reply": 5}', '{"reply": null}',
                                 '{"reply":"a","tool":5}', '{"reply":"a","tool":{"name":[]}}',
                                 '{"reply":"a","tool":{"name":{}}}', '{"reply":"a","tool":"end_call"}'])
def test_confusion_and_statements_dont_raise(raw):
    from vaa_legacy.runner import decision_confusion
    from vaa_legacy.rag.ragmetrics import statements
    assert isinstance(statements(raw), list)
    decision_confusion([{"id": "a", "raw": raw}], {"a": {"expected_decision": "end_call"}})


@pytest.mark.parametrize("mod", ["vaa_legacy.checks", "vaa_legacy.rag.ragmetrics",
                                 "vaa_legacy.runner", "vaa_legacy.notechecks",
                                 "vaa_legacy.service.app", "vaa_legacy.judge"])
def test_fresh_import_no_cycle(mod):
    r = subprocess.run([sys.executable, "-c", f"import {mod}"], capture_output=True, text=True, cwd=ROOT,
                       timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
