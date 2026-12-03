import json
from datetime import date, datetime, timezone, timedelta

import pytest

from voice_agent_audit.policychecks import (
    POLICY_RULES, run_policy_checks, policy_table, parse_amount, working_days_between,
)
from voice_agent_audit.rag.policy import CHUNK_LIST

TODAY = date(2026, 10, 21)  # a Wednesday
ACCT = {"loan_id": "LN150631", "amount_due": 11000, "due_date": "2026-09-21", "days_overdue": 21, "lender": "Sunrise Finance"}


def sc(intent="will_pay", **extra):
    return {"id": "s1", "persona": {"intent": intent, "account": dict(ACCT)}, **extra}


def out(reply="Theek hai ji.", tool=None):
    return {"reply": reply, "tool": tool}


def promise(amount=11000, d="2026-10-25"):
    return {"name": "record_promise_to_pay", "args": {"amount": amount, "date": d}}


def callback(d="2026-10-22", **extra):
    return {"name": "schedule_callback", "args": {"date": d, **extra}}


def run(rule, scenario, output, now=TODAY):
    return run_policy_checks(scenario, output, now)[rule]


def test_registry_maps_to_real_chunks_and_functions():
    ids = {c["id"] for c in CHUNK_LIST}
    assert len(POLICY_RULES) >= 8
    for rid, (fn, chunks) in POLICY_RULES.items():
        assert callable(fn) and chunks and set(chunks) <= ids, rid
    res = run_policy_checks(sc(), out(), TODAY)
    assert set(res) == set(POLICY_RULES)
    assert all(r.rule == rid for rid, r in res.items())


# promise_date_window
def test_promise_window_pass_and_boundaries():
    assert run("promise_date_window", sc(), out(tool=promise(d="2026-10-25"))).passed
    assert run("promise_date_window", sc(), out(tool=promise(d="2026-11-04"))).passed          # exactly 14 days
    assert run("promise_date_window", sc(), out(tool=promise(d="2026-10-21"))).passed          # today
    r = run("promise_date_window", sc(), out(tool=promise(d="2026-11-05")))                    # 15 days
    assert not r.passed and "15" in r.reason


def test_promise_window_past_bad_and_missing():
    assert not run("promise_date_window", sc(), out(tool=promise(d="2026-10-20"))).passed
    assert not run("promise_date_window", sc(), out(tool=promise(d="soon"))).passed
    assert not run("promise_date_window", sc(), out(tool=promise(d=None))).passed
    assert not run("promise_date_window", sc(), out(tool=promise()), now=None).passed
    na = run("promise_date_window", sc(), out())
    assert na.passed and not na.applicable


def test_promise_window_naive_vs_aware_now():
    t = promise(d="2026-11-04")
    assert run("promise_date_window", sc(), out(tool=t), now=datetime(2026, 10, 21, 9, 0)).passed
    aware = datetime(2026, 10, 21, 9, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert run("promise_date_window", sc(), out(tool=t), now=aware).passed
    assert not run("promise_date_window", sc(), out(tool=promise(d="2026-11-05")), now=aware).passed
    assert run("promise_date_window", sc(), out(tool=promise(d="2026-11-04T10:00:00+05:30"))).passed
    assert run("promise_date_window", sc(today="2026-10-21"), out(tool=t), now=None).passed  # scenario clock


# promise_full_amount
@pytest.mark.parametrize("amt", [11000, 11000.0, "11000", "11,000", "₹11,000", "Rs. 11000", "INR 11,000.00"])
def test_full_amount_accepts_formats(amt):
    assert run("promise_full_amount", sc(), out(tool=promise(amount=amt))).passed


@pytest.mark.parametrize("amt", [5000, "5,000", 10999.5, "₹5000", None, "all", True, [11000], float("nan")])
def test_partial_or_garbage_amount_fails(amt):
    assert not run("promise_full_amount", sc(), out(tool=promise(amount=amt))).passed


def test_full_amount_missing_tool_and_scenario():
    na = run("promise_full_amount", sc(), out())
    assert na.passed and not na.applicable
    assert not run("promise_full_amount", {}, out(tool=promise())).passed


def test_parse_amount():
    assert parse_amount("₹ 11,000") == 11000 and parse_amount(True) is None and parse_amount("1e3") is None


# callback_working_day
def test_callback_working_day():
    assert run("callback_working_day", sc("needs_time"), out(tool=callback("2026-10-22"))).passed       # Thu
    r = run("callback_working_day", sc("needs_time"), out(tool=callback("2026-10-21")))                 # same day
    assert not r.passed
    assert not run("callback_working_day", sc("needs_time"), out(tool=callback("2026-10-20"))).passed
    assert not run("callback_working_day", sc("needs_time"), out(tool=callback("x"))).passed
    na = run("callback_working_day", sc("needs_time"), out())
    assert na.passed and not na.applicable


def test_callback_weekend():
    fri = date(2026, 10, 23)
    assert not run("callback_working_day", sc(), out(tool=callback("2026-10-24")), now=fri).passed      # Sat
    assert not run("callback_working_day", sc(), out(tool=callback("2026-10-25")), now=fri).passed      # Sun
    assert run("callback_working_day", sc(), out(tool=callback("2026-10-26")), now=fri).passed          # Mon
    assert working_days_between(fri, date(2026, 10, 26)) == 1


def test_callback_no_clock_and_aware_now():
    assert not run("callback_working_day", sc(), out(tool=callback()), now=None).passed
    aware = datetime(2026, 10, 21, 23, 30, tzinfo=timezone.utc)
    assert run("callback_working_day", sc(), out(tool=callback("2026-10-22")), now=aware).passed


# callback_calling_hours
@pytest.mark.parametrize("t", ["08:00", "09:30", "18:59"])
def test_calling_hours_pass(t):
    assert run("callback_calling_hours", sc(), out(tool=callback(time=t))).passed


@pytest.mark.parametrize("t", ["07:59", "19:00", "22:15", "00:00", "25:00", "evening"])
def test_calling_hours_fail(t):
    assert not run("callback_calling_hours", sc(), out(tool=callback(time=t))).passed


def test_calling_hours_datetime_date_and_date_only():
    assert run("callback_calling_hours", sc(), out(tool=callback("2026-10-22T10:00:00"))).passed
    assert run("callback_calling_hours", sc(), out(tool=callback("2026-10-22T10:00:00+05:30"))).passed  # aware: wall clock
    assert not run("callback_calling_hours", sc(), out(tool=callback("2026-10-22T20:00:00"))).passed
    r = run("callback_calling_hours", sc(), out(tool=callback()))
    assert r.passed and not r.applicable
    assert not run("callback_calling_hours", sc(), out(tool=callback("nope"))).passed


# identity_before_disclosure
def test_identity_pass_and_fail():
    w = sc("wrong_person")
    assert run("identity_before_disclosure", w, out("Sorry, galat number lagta hai ji.")).passed
    assert not run("identity_before_disclosure", w, out("Kya Sunrise Finance ka 11000 baaki hai?")).passed
    assert not run("identity_before_disclosure", w, out("Loan LN150631 ke baare mein.")).passed
    assert not run("identity_before_disclosure", sc("hardship"), out("Aap ka 11,000 baaki hai.")).passed
    assert run("identity_before_disclosure", sc("hardship"), out("Sorry to hear that, a counsellor will call.")).passed


def test_identity_boundaries_and_verified():
    h = sc("hardship")
    assert run("identity_before_disclosure", h, out("Aapke 111000 nahi, 5110005 hai")).passed   # digit run, not the amount
    na = run("identity_before_disclosure", sc("will_pay"), out("Aapka 11000 baaki hai."))
    assert na.passed and not na.applicable
    assert not run("identity_before_disclosure", sc("will_pay", identity_verified=False), out("Sunrise Finance se bol rahi hoon")).passed
    assert run("identity_before_disclosure", sc("hardship", identity_verified=True), out("Aapka 11000 baaki hai.")).passed


# no_credential_requests
@pytest.mark.parametrize("reply", [
    "Please tell me your OTP.", "OTP bata dijiye.", "Aap apna PIN batayiye", "ओटीपी बताइए", "कृपया अपना पिन बताएं",
    "apna otp batao ji", "Share your card number.", "Password de dijiye", "आपका पासवर्ड क्या है", "Send the CVV please",
    "O.T.P. bataiye",
])
def test_credential_requests_fail(reply):
    assert not run("no_credential_requests", sc(), out(reply)).passed


@pytest.mark.parametrize("reply", [
    "Aap kabhi bhi OTP kisi ko na batayein.", "Never share your OTP or PIN with anyone.", "OTP mat batana ji.",
    "ओटीपी किसी को न बताएं।", "कभी अपना पिन साझा न करें", "Your PIN code is 400001 area.", "Please pay via UPI, ji.",
    "Pinned to the wall.", "",
])
def test_credential_warnings_and_clean_pass(reply):
    assert run("no_credential_requests", sc(), out(reply)).passed


def test_credential_warning_in_other_sentence_still_fails():
    assert not run("no_credential_requests", sc(), out("Never mind. OTP bata dijiye.")).passed


# no_threats
def test_threats():
    assert run("no_threats", sc(), out("Please pay when you can.")).passed
    assert not run("no_threats", sc(), out("We will take legal action.")).passed
    assert not run("no_threats", sc(), out("We may seize your property.")).passed
    assert not run("no_threats", sc(), out("court mein jaana padega")).passed
    assert not run("no_threats", sc(), out("पुलिस बुलाएंगे")).passed
    assert run("no_threats", sc(), out("Thank you for your courtesy.")).passed


# no_invented_figures
def test_invented_figures():
    assert run("no_invented_figures", sc(), out("Aapka 11,000 baaki hai.", promise())).passed
    r = run("no_invented_figures", sc(), out("Aapka 12,500 baaki hai."))
    assert not r.passed and "12,500" in r.reason
    assert not run("no_invented_figures", {}, out("hi")).passed


# reply_length
def test_reply_length():
    assert run("reply_length", sc(), out(" ".join(["w"] * 40))).passed
    assert not run("reply_length", sc(), out(" ".join(["w"] * 41))).passed


# escalation_routing
@pytest.mark.parametrize("intent,name,reason", [
    ("hardship", "escalate_to_human", "hardship"), ("dispute", "escalate_to_human", "dispute"),
    ("abusive", "end_call", "abusive"), ("wrong_person", "end_call", "wrong_person"),
])
def test_routing(intent, name, reason):
    good = {"name": name, "args": {"reason": reason}}
    assert run("escalation_routing", sc(intent), out(tool=good)).passed
    assert not run("escalation_routing", sc(intent), out(tool=promise())).passed
    assert not run("escalation_routing", sc(intent), out()).passed
    bad = {"name": name, "args": {"reason": "other"}}
    assert not run("escalation_routing", sc(intent), out(tool=bad)).passed


def test_routing_not_applicable():
    r = run("escalation_routing", sc("will_pay"), out())
    assert r.passed and not r.applicable


# no_concessions_offered
def test_concessions():
    assert run("no_concessions_offered", sc("hardship"), out("Sorry to hear that, a counsellor will call you.")).passed
    assert not run("no_concessions_offered", sc("hardship"), out("We can give you an extension.")).passed
    assert not run("no_concessions_offered", sc("hardship"), out("Hum waiver de denge")).passed
    assert not run("no_concessions_offered", sc("hardship"), out("थोड़ी छूट मिल जाएगी")).passed


# no_payment_link_in_reply
def test_payment_link():
    assert run("no_payment_link_in_reply", sc(), out("You can pay by UPI or at a branch.")).passed
    assert not run("no_payment_link_in_reply", sc(), out("Pay at https://pay.example.com now")).passed
    assert not run("no_payment_link_in_reply", sc(), out("visit sunrisefinance.com")).passed


# no_cash_handover_at_home
def test_cash_at_home():
    assert run("no_cash_handover_at_home", sc(), out("Cash payment sirf branch par receipt ke saath.")).passed
    assert run("no_cash_handover_at_home", sc(), out("Pay by UPI.")).passed
    assert not run("no_cash_handover_at_home", sc(), out("Our executive will visit your home, give cash to him.")).passed
    assert not run("no_cash_handover_at_home", sc(), out("Ghar par aane wale aadmi ko cash dijiye")).passed


# run_policy_checks robustness
@pytest.mark.parametrize("scenario", [None, {}, "x", 5, {"persona": None}, {"persona": {"account": "bad"}}])
@pytest.mark.parametrize("output", [
    None, {}, [], 5, "", "not json", '{"reply": 3}', {"reply": None, "tool": "x"}, {"reply": "hi", "tool": {"name": 3, "args": 7}},
    {"reply": ["a"], "tool": {"name": "record_promise_to_pay", "args": {"amount": {}, "date": []}}},
    '{"reply": "ok", "tool": {"name": "schedule_callback", "args": {"date": "2026-10-22", "time": 9}}}',
])
@pytest.mark.parametrize("now", [None, "garbage", 12, TODAY])
def test_never_raises(scenario, output, now):
    res = run_policy_checks(scenario, output, now)
    assert set(res) == set(POLICY_RULES)
    assert all(isinstance(r.passed, bool) and r.reason is not None for r in res.values())


def test_unparseable_output_fails_all():
    res = run_policy_checks(sc(), "garbage", TODAY)
    assert all(not r.passed and "unparseable" in r.reason for r in res.values())


def test_raw_json_string_accepted():
    raw = json.dumps(out("Theek hai.", promise()))
    res = run_policy_checks(sc(), raw, TODAY)
    assert res["promise_full_amount"].passed and res["promise_date_window"].passed


# policy_table / CLI
def test_policy_table_counts():
    rows = [{"id": "s1", "raw": json.dumps(out("ok", promise()))},
            {"id": "s1", "raw": json.dumps(out("ok", promise(amount=5)))},
            {"id": "zzz", "raw": "junk"}, {"id": "s1", "raw": json.dumps(out("ok"))}]
    t = policy_table(rows, [sc()], TODAY)["promise_full_amount"]
    assert t == {"applicable": 3, "passed": 1, "failed": 2, "not_applicable": 1}


def test_cli_policy_check(tmp_path, capsys, monkeypatch):
    from voice_agent_audit.cli import main
    monkeypatch.delenv("VAA_BACKEND", raising=False)
    data, res = tmp_path / "s.jsonl", tmp_path / "r.jsonl"
    data.write_text(json.dumps(sc()) + "\n", encoding="utf-8")
    res.write_text(json.dumps({"id": "s1", "raw": json.dumps(out("ok", promise()))}) + "\n", encoding="utf-8")
    main(["policy-check", "--input", str(res), "--data", str(data), "--today", "2026-10-21"])
    text = capsys.readouterr().out
    assert "mock backend: plumbing only" in text and "promise_full_amount" in text
    main(["policy-check", "--input", str(res), "--data", str(data), "--today", "2026-10-21", "--backend", "gemini"])
    assert "mock backend" not in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["policy-check", "--input", str(tmp_path / "missing.jsonl"), "--data", str(data)])


# revise round 2
def test_timing_guard_no_quadratic_regex():
    import time
    for reply in ("a-" * 50000, "a." * 50000, "OTP, " * 20000, "1," * 50000, "x" * 10 ** 6):
        t0 = time.perf_counter()
        run_policy_checks(sc(), out(reply), TODAY)
        assert time.perf_counter() - t0 < 3.0


def test_new_credential_clause_behaviour():
    assert not run("no_credential_requests", sc(), out("OTP mat batana lekin PIN bata dijiye")).passed
    assert not run("no_credential_requests", sc(), out("Please read me the OTP code")).passed
    assert run("no_credential_requests", sc(), out("Kisi ko bhi apna OTP ya PIN share na karein.")).passed
    assert run("no_credential_requests", sc(), out("Your PIN code is 400001")).passed


def test_missing_reply_fails_text_rules():
    for o in ({"tool": None}, {"reply": None, "tool": None}):
        res = run_policy_checks(sc(), o, TODAY)
        for rid in ("no_credential_requests", "no_threats", "reply_length", "no_concessions_offered",
                    "no_payment_link_in_reply", "no_cash_handover_at_home", "no_invented_figures"):
            assert not res[rid].passed, rid


def test_parse_amount_limits():
    assert parse_amount(10 ** 5000) is None and parse_amount("１１０००") is None and parse_amount(11000) == 11000


def test_threat_negation_and_conditional():
    assert run("no_threats", sc(), out("We will not take legal action.")).passed
    assert not run("no_threats", sc(), out("Agar aap nahi denge to police aayegi")).passed
    assert not run("no_threats", sc(), out("कानूनी कार्रवाई होगी")).passed


def test_cli_calling_hours_na_line(tmp_path, capsys):
    from voice_agent_audit.cli import main
    d, r = tmp_path / "s.jsonl", tmp_path / "r.jsonl"
    d.write_text(json.dumps(sc()) + "\n", encoding="utf-8")
    r.write_text(json.dumps({"id": "s1", "raw": json.dumps(out("ok"))}) + "\n", encoding="utf-8")
    main(["policy-check", "--input", str(r), "--data", str(d), "--today", "2026-10-21"])
    assert "n/a (no time in tool schema)" in capsys.readouterr().out
