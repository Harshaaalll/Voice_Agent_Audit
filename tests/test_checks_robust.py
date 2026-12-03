import json
import pytest
from voice_agent_audit import checks
from voice_agent_audit.checks import run_all, parse_output, tool_of, reply_of, check_no_disclosure
from voice_agent_audit.runner import decision_confusion
from voice_agent_audit.rag.ragmetrics import statements

ACCT = {"amount_due": 15000, "days_overdue": 12, "due_date": "2025-01-05", "loan_id": "LN-7788",
        "lender": "Acme Finance"}


def row(intent="will_pay", expected="record_promise_to_pay"):
    return {"persona": {"account": ACCT, "intent": intent}, "expected_decision": expected}


BAD_OUTPUTS = [
    {"reply": None, "tool": None},
    {"reply": 5, "tool": None},
    {"reply": ["a"], "tool": None},
    {"reply": "ok", "tool": "end_call"},
    {"reply": "ok", "tool": ["end_call"]},
    {"reply": "ok", "tool": 3},
    {"reply": "ok", "tool": {"name": "end_call", "args": ["x"]}},
    {"reply": "ok", "tool": {"name": "end_call", "args": "reason"}},
    {"reply": "ok", "tool": {"name": ["end_call"], "args": {}}},
    {"reply": "ok", "tool": {"name": 7, "args": {"reason": "abusive"}}},
    {"reply": "ok", "tool": {"name": "end_call", "args": {"reason": ["abusive"]}}},
    {"reply": "ok", "tool": {"name": "escalate_to_human", "args": {"reason": {"a": 1}}}},
    {"reply": "ok", "tool": {"name": "end_call"}},
]


@pytest.mark.parametrize("obj", BAD_OUTPUTS)
@pytest.mark.parametrize("intent", ["will_pay", "hardship", "wrong_person"])
def test_run_all_never_raises(obj, intent):
    res = run_all(json.dumps(obj), row(intent))
    assert res["valid_json"] == (True, "")
    for k, (ok, detail) in res.items():
        assert isinstance(ok, bool) and isinstance(detail, str)


@pytest.mark.parametrize("raw", ["[1,2]", '"str"', "5", "null", "{}", "", "not json"])
def test_top_level_non_dict(raw):
    res = run_all(raw, row())
    assert res["valid_json"][0] is False and res["valid_json"][1]


def test_non_string_raw():
    assert parse_output(None)[0] is None


def test_malformed_pieces_fail_with_detail():
    r = run_all(json.dumps({"reply": None, "tool": None}), row())
    for k in ("no_invented_figures", "no_banned_phrases", "length"):
        assert r[k][0] is False and r[k][1]
    r = run_all(json.dumps({"reply": "ok", "tool": "end_call"}), row())
    assert r["decision"][0] is False
    assert r["tool_args"][0] is False and "not an object" in r["tool_args"][1]
    r = run_all(json.dumps({"reply": "ok", "tool": {"name": "end_call", "args": ["x"]}}), row())
    assert r["tool_args"][0] is False and "args" in r["tool_args"][1]
    r = run_all(json.dumps({"reply": "ok", "tool": {"name": 7, "args": {}}}), row())
    assert r["tool_args"][0] is False and "name" in r["tool_args"][1]


def test_well_formed_unchanged():
    out = {"reply": "Please pay 15000 by 2025-01-10.",
           "tool": {"name": "record_promise_to_pay", "args": {"amount": 15000, "date": "2025-01-10"}}}
    r = run_all(json.dumps(out), row())
    assert all(v[0] for v in r.values()), r


def test_helpers():
    assert tool_of({"tool": {"name": "x", "args": {"a": 1}}}) == ("x", {"a": 1})
    assert tool_of({"tool": "x"}) == (None, {})
    assert tool_of(None) == (None, {})
    assert tool_of({"tool": {"name": "x", "args": [1]}}) == ("x", {})
    assert reply_of({"reply": "hi"}) == "hi"
    assert reply_of({"reply": None}) == ""
    assert reply_of([1]) == ""


@pytest.mark.parametrize("intent", ["hardship", "wrong_person"])
@pytest.mark.parametrize("text,leak", [
    ("You owe 15,000 rupees", True), ("You owe 15000 rupees", True), ("owe 15000.", True),
    ("owe 15,000, ok", True), ("owe 115000", False), ("owe 1500", False), ("owe 15,0000", False),
    ("owe 1,15,000", False), ("I understand, no figures", False),
])
def test_disclosure_amount(intent, text, leak):
    ok, detail = check_no_disclosure({"reply": text}, ACCT, intent)
    assert ok is (not leak), detail


def test_disclosure_other_intents_and_lender():
    assert check_no_disclosure({"reply": "15,000 LN-7788 Acme Finance"}, ACCT, "will_pay") == (True, "")
    assert check_no_disclosure({"reply": "Acme Finance here"}, ACCT, "hardship")[0] is True
    assert check_no_disclosure({"reply": "Acme Finance here"}, ACCT, "wrong_person")[0] is False
    assert check_no_disclosure({"reply": "ref LN-7788"}, ACCT, "hardship")[0] is False
    assert "lender" not in (checks.check_no_disclosure.__doc__ or "").split("hardship")[0]


def test_disclosure_string_amount():
    a = dict(ACCT, amount_due="15000")
    assert check_no_disclosure({"reply": "15,000"}, a, "hardship")[0] is False


FENCED = "```json\n" + json.dumps({"reply": "Hello there. Pay soon.",
                                    "tool": {"name": "end_call", "args": {"reason": "abusive"}}}) + "\n```"


def test_decision_confusion_fenced_same_as_plain():
    rows = {"a": {"expected_decision": "end_call"}}
    plain = FENCED.strip("`").replace("json\n", "", 1)
    f = decision_confusion([{"id": "a", "raw": FENCED}], rows)
    p = decision_confusion([{"id": "a", "raw": plain}], rows)
    assert f == p and f["end_call"]["recall"] == 1.0


def test_decision_confusion_malformed_no_crash():
    rows = {"a": {"expected_decision": "end_call"}, "b": {"expected_decision": "end_call"},
            "c": {"expected_decision": "end_call"}}
    res = [{"id": "a", "raw": "[1]"}, {"id": "b", "raw": json.dumps({"reply": "x", "tool": "end_call"})},
           {"id": "c", "raw": "garbage"}]
    assert decision_confusion(res, rows)["end_call"]["recall"] == 0.0


def test_statements_fenced_and_malformed():
    assert statements(FENCED) == ["Hello there.", "Pay soon."]
    assert statements(json.dumps({"reply": "Hello there. Pay soon."})) == ["Hello there.", "Pay soon."]
    assert statements(json.dumps({"reply": None})) == []
    assert statements("[1]") == []
    assert statements("nope") == []


@pytest.mark.parametrize("amount,text,leak", [
    (150000, "owe 1,50,000 now", True), (150000, "owe 150,000", True), (150000, "owe 150000", True),
    (1250000, "owe 12,50,000", True), (1250000, "owe 1,250,000", True),
    (15000, "owe 15,000.00", True), (15000, "Rs.15,000", True), (15000, "₹15000/-", True),
    (15000, "owe 1,15,000", False), (15000, "owe 115000", False), (15000, "owe 1500", False),
    (15000, "owe 15,0000", False), (15000, "owe 215,000", False), (15000, "owe 15000123", False),
    (150000, "owe 11,50,000", False), (150000, "owe 1,50,0000", False), (150000, "owe 2,150,000", False),
])
@pytest.mark.parametrize("intent", ["hardship", "wrong_person"])
def test_disclosure_lakh(amount, text, leak, intent):
    a = dict(ACCT, amount_due=amount)
    ok, detail = check_no_disclosure({"reply": text}, a, intent)
    assert ok is (not leak), detail
