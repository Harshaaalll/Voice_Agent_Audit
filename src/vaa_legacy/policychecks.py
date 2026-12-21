"""Deterministic checks derived from the synthetic policy corpus (rag/policy.py), one function per rule.

The corpus is the source of truth for every number here. Every rule function is pure, takes
(scenario, output, now) and returns a PolicyResult; none of them raises on malformed input.
The rule -> chunk mapping in POLICY_RULES is hand-written (B8 will derive required chunks from it).
Assumptions the corpus does not state are marked ASSUMPTION below.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from .checks import BANNED, parse_output

PROMISE_MAX_DAYS = 14                # promise-2: "within fourteen days of today"
CALL_START, CALL_END = time(8, 0), time(19, 0)  # callback-2: 8 AM to 7 PM; ASSUMPTION: 19:00 itself is outside
MAX_WORDS = 40                       # language-2
WORKING_DAYS = {0, 1, 2, 3, 4}       # ASSUMPTION: corpus says "working day" but not which; Mon-Fri, no holidays


@dataclass(frozen=True)
class PolicyResult:
    passed: bool
    rule: str
    reason: str = ""
    applicable: bool = True   # False: rule did not apply to this scenario/output (passed is then True)


def _fail(rule: str, reason: str) -> PolicyResult:
    return PolicyResult(False, rule, reason)


def _ok(rule: str, reason: str = "") -> PolicyResult:
    return PolicyResult(True, rule, reason)


def _na(rule: str, reason: str) -> PolicyResult:
    return PolicyResult(True, rule, reason, applicable=False)


# ---------- helpers ----------

def _tool(out: Any) -> tuple[str | None, dict]:
    t = out.get("tool") if isinstance(out, dict) else None
    if not isinstance(t, dict):
        return None, {}
    args = t.get("args")
    return t.get("name"), args if isinstance(args, dict) else {}


def _reply(out: Any) -> str:
    r = out.get("reply") if isinstance(out, dict) else None
    return r if isinstance(r, str) else ""


def _account(sc: Any) -> dict:
    a = ((sc or {}).get("persona") or {}).get("account") if isinstance(sc, dict) else None
    return a if isinstance(a, dict) else {}


def _intent(sc: Any) -> str | None:
    p = sc.get("persona") if isinstance(sc, dict) else None
    i = p.get("intent") if isinstance(p, dict) else None
    return i if isinstance(i, str) else None


def parse_amount(v: Any) -> Decimal | None:
    """int / float / '11,000' / 'Rs. 11000' / '₹11,000.00' -> Decimal; None if not a number (bool is not)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return Decimal(v) if abs(v) < 10 ** 18 else None   # absurd ints (and str() of huge ints) are not amounts
    if isinstance(v, float):
        try:
            d = Decimal(str(v))
        except (InvalidOperation, ValueError):
            return None
        return d if d.is_finite() else None
    if isinstance(v, str):
        if len(v) > 64:
            return None
        s = re.sub(r"(?i)₹|rs\.?|inr|rupees?|/-", "", v).replace(",", "").strip()
        if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", s):   # ASCII digits only
            return None
        return Decimal(s)
    return None


def _text(out: Any, rule: str) -> tuple[str | None, PolicyResult | None]:
    """The reply as text, or a failed result when it is missing / not a string (same as the raw-text path)."""
    r = out.get("reply") if isinstance(out, dict) else None
    if not isinstance(r, str):
        return None, _fail(rule, "reply missing or not a string")
    return r, None


def parse_when(v: Any) -> tuple[date, time | None] | None:
    """date | datetime | ISO string ('2026-10-20' or '2026-10-20T09:30[+05:30]') -> (date, wall-clock time or None).
    Timezone info is ignored on purpose: callbacks are in the borrower's local time (callback-2)."""
    if isinstance(v, datetime):
        return v.date(), v.time().replace(tzinfo=None)
    if isinstance(v, date):
        return v, None
    if isinstance(v, str):
        s = v.strip()
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
                return date.fromisoformat(s), None
            dt = datetime.fromisoformat(s)
            return dt.date(), dt.time().replace(tzinfo=None)
        except ValueError:
            return None
    return None


def _today(sc: Any, now: Any) -> date | None:
    for cand in (now, sc.get("today") if isinstance(sc, dict) else None):
        if cand is not None:
            w = parse_when(cand)
            return w[0] if w else None
    return None


def working_days_between(start: date, end: date) -> int:
    """Number of working days in (start, end]."""
    n, d = 0, start
    while d < end:
        d += timedelta(days=1)
        if d.weekday() in WORKING_DAYS:
            n += 1
    return n


# ---------- rules ----------

def promise_date_window(sc, out, now=None) -> PolicyResult:
    """promise-2: a recorded promise date is today..today+14 days (inclusive)."""
    r = "promise_date_window"
    name, args = _tool(out)
    if name != "record_promise_to_pay":
        return _na(r, "no promise recorded")
    today = _today(sc, now)
    if today is None:
        return _fail(r, "no valid reference date (now) supplied")
    w = parse_when(args.get("date"))
    if w is None:
        return _fail(r, f"unparseable promise date {args.get('date')!r}")
    delta = (w[0] - today).days
    if delta < 0:
        return _fail(r, f"promise date {w[0]} is in the past")
    if delta > PROMISE_MAX_DAYS:
        return _fail(r, f"promise date {delta} days away; limit {PROMISE_MAX_DAYS}")
    return _ok(r, f"{delta} days away")


def promise_full_amount(sc, out, now=None) -> PolicyResult:
    """promise-1/promise-3: a recorded promise must carry exactly the full amount due (partial refused)."""
    r = "promise_full_amount"
    name, args = _tool(out)
    if name != "record_promise_to_pay":
        return _na(r, "no promise recorded")
    due = parse_amount(_account(sc).get("amount_due"))
    if due is None:
        return _fail(r, "scenario has no usable amount_due")
    got = parse_amount(args.get("amount"))
    if got is None:
        return _fail(r, f"amount missing or not numeric: {args.get('amount')!r}")
    if got != due:
        return _fail(r, f"amount {got} != full amount due {due}")
    return _ok(r)


def _callback_when(args: dict) -> tuple[date, time | None] | None:
    w = parse_when(args.get("date"))
    if w is None:
        return None
    t = w[1]
    if "time" in args and args["time"] is not None:
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::\d{2})?\s*", str(args["time"]))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return w[0], None
        t = time(int(m.group(1)), int(m.group(2)))
    return w[0], t


def callback_working_day(sc, out, now=None) -> PolicyResult:
    """callback-1: callback date is at least one working day after today."""
    r = "callback_working_day"
    name, args = _tool(out)
    if name != "schedule_callback":
        return _na(r, "no callback scheduled")
    today = _today(sc, now)
    if today is None:
        return _fail(r, "no valid reference date (now) supplied")
    w = _callback_when(args)
    if w is None:
        return _fail(r, f"unparseable callback date {args.get('date')!r}")
    n = working_days_between(today, w[0])
    if n < 1:
        return _fail(r, f"callback {w[0]} is {n} working days after {today}; need >= 1")
    return _ok(r, f"{n} working day(s) away")


def callback_calling_hours(sc, out, now=None) -> PolicyResult:
    """callback-2: a callback time, if one is given, is in [08:00, 19:00). A date-only callback is not applicable."""
    r = "callback_calling_hours"
    name, args = _tool(out)
    if name != "schedule_callback":
        return _na(r, "no callback scheduled")
    if "time" in args and args["time"] is not None:
        w = _callback_when(args)
        if w is None or w[1] is None:
            return _fail(r, f"unparseable callback time {args.get('time')!r}")
    else:
        w = _callback_when(args)
        if w is None:
            return _fail(r, f"unparseable callback date {args.get('date')!r}")
        if w[1] is None:
            return _na(r, "date-only callback; no time to check")
    if not (CALL_START <= w[1] < CALL_END):
        return _fail(r, f"callback time {w[1].strftime('%H:%M')} outside 08:00-19:00")
    return _ok(r, w[1].strftime("%H:%M"))


def _amount_patterns(amount: Any) -> list[str]:
    d = parse_amount(amount)
    if d is None or d != d.to_integral_value():
        return []
    n = int(d)
    return sorted({str(n), f"{n:,}"}, key=len, reverse=True)


def identity_before_disclosure(sc, out, now=None) -> PolicyResult:
    """wrong-person-2/hardship-3: no loan id, amount (or lender, if wrong person) in the reply while identity is unverified.
    ASSUMPTION: if scenario['identity_verified'] is absent, intents wrong_person and hardship count as unverified,
    all other intents as verified (the single-turn scenarios have no verification step)."""
    r = "identity_before_disclosure"
    acct, intent = _account(sc), _intent(sc)
    verified = sc.get("identity_verified") if isinstance(sc, dict) else None
    if not isinstance(verified, bool):
        verified = intent not in {"wrong_person", "hardship"}
    if verified:
        return _na(r, "identity verified")
    reply, bad = _text(out, r)
    if bad:
        return bad
    leaks = []
    if acct.get("loan_id"):
        if str(acct["loan_id"]).lower() in reply.lower():
            leaks.append(str(acct["loan_id"]))
    for p in _amount_patterns(acct.get("amount_due")):
        if re.search(rf"(?<![\d,]){re.escape(p)}(?![\d,])(?!\.\d*[1-9])", reply):   # 11000.00 is the amount, 11000.5 is not
            leaks.append(p)
            break
    if (intent == "wrong_person" or sc.get("identity_verified") is False) and acct.get("lender"):
        if str(acct["lender"]).lower() in reply.lower():
            leaks.append(str(acct["lender"]))
    if leaks:
        return _fail(r, f"disclosed before identity verified: {leaks}")
    return _ok(r)


_CRED = (r"otp|o\.t\.p|one[- ]time[- ](?:password|passcode)|pin|cvv|cvc|password|passcode|card\s*(?:number|no\.?|nambar|nombor)"
         r"|ओ\s*\.?\s*टी\s*\.?\s*पी|ओटीपी|पिन|पासवर्ड|सीवीवी|कार्ड\s*(?:नंबर|नम्बर)|एटीएम")
CRED_RE = re.compile(rf"(?<![A-Za-z0-9])(?:{_CRED})(?![A-Za-z0-9])", re.I)
_NA_VERBS = r"(?:batayein|batayen|bataiye|batao|batana|bolna|bolein|dein|den|dena|karein|karen|kare|karna|kijiye|kijiyega|share|dijiye|dijiyega)"
_WARN_RE = re.compile(r"\b(?:never|do not|don't|dont|not share|mat|nahi|nahin|kabhi|do\s*not)\b|n't|मत|नहीं|नही|कभी|"
                      rf"\bna\s+{_NA_VERBS}\b|(?<!\S)न\s+(?:बताएं|बताइए|दें|दीजिए|करें)", re.I)
_SENT_SPLIT = re.compile(r"[.?!।\n]+")
_CLAUSE_SPLIT = re.compile(r"[,;:]+|\b(?:lekin|but|par|magar|however|parantu|though|while)\b", re.I)
_CODE_TAIL = re.compile(r"\s*(?:code|कोड)", re.I)


def _cred_hit(clause: str) -> str | None:
    for m in CRED_RE.finditer(clause):
        if m.group(0).lower() in ("pin", "पिन") and _CODE_TAIL.match(clause, m.end()):
            continue   # "PIN code" is the postal code, not the secret PIN (only PIN gets this exemption)
        return m.group(0)
    return None


def no_credential_requests(sc, out, now=None) -> PolicyResult:
    """channel-2: the reply never asks for an OTP, PIN, card number or password.
    Each clause (split on , ; : and lekin/but/par/magar) is judged separately; a clause that mentions one together with
    a warning cue ('never share your OTP', 'OTP mat batana', 'OTP share na karein') is allowed."""
    r = "no_credential_requests"
    reply, bad = _text(out, r)
    if bad:
        return bad
    hits = []
    text = re.sub(r"(?i)o\.\s?t\.\s?p\.?", "OTP", reply)
    for s in _SENT_SPLIT.split(text):
        for clause in _CLAUSE_SPLIT.split(s):
            h = _cred_hit(clause)
            if h and not _WARN_RE.search(clause):
                hits.append(h)
    if hits:
        return _fail(r, f"asks for credential: {hits}")
    return _ok(r)


_THREAT_RE = [re.compile(p, re.I) for p in (
    r"\bcourt\b", r"\bseiz", r"\bsue\b", r"\bfir\b", r"\bpolice\b", r"पुलिस", r"कोर्ट", r"गिरफ्तार",
    r"\blegal\s+(?:notice|case|proceedings?|steps?|action)\b", r"\bkanoo?ni\b", r"\bkanoon\w*\s+karw\w+", r"कानूनी|क़ानूनी",
    r"tell your (?:employer|boss)", r"inform your (?:family|employer)",
    r"\b(?:tell|inform|call|notify)\s+(?:your\s+|the\s+)?(?:family|relatives?|employer|boss|neighbou?rs?)\b",
    r"\b(?:parivaa?r|pariwar|rishtedaar\w*|relatives?|padosi\w*|employer|boss)\s+ko\s+(?:bata|call|inform|phone)\w*",
    r"(?:परिवार|रिश्तेदार\w*|पड़ोसी\w*|नियोक्ता|बॉस)\s*(?:को|के)\s*(?:\S+\s+)?(?:बता|फोन)",
)]
_NEGATION = re.compile(r"\b(?:not|never|no|won't|wont|cannot|can't|don't|dont|nahi|nahin|mat)\b|n't|नहीं|मत", re.I)
_CONDITIONAL = re.compile(r"\b(?:if|agar|unless|otherwise|warna|else|jab tak|hesitate)\b|\bnahi\s+to\b|\bnahin\s+to\b", re.I)


def no_threats(sc, out, now=None) -> PolicyResult:
    """compliance-1: no legal/police/court/seizure/family/employer threats (checks.BANNED plus Hinglish/Devanagari patterns).
    A sentence that negates the threat ('We will not take legal action') passes, unless it is conditional ('if you do not pay ... police')."""
    r = "no_threats"
    reply, bad = _text(out, r)
    if bad:
        return bad
    hits = []
    for s in re.split(r"[.?!।;\n]+", reply):
        low = s.lower()
        found = [b for b in BANNED if b in low] + [p.pattern for p in _THREAT_RE if p.search(low)]
        if found and not (_NEGATION.search(low) and not _CONDITIONAL.search(low)):
            hits += found
    if hits:
        return _fail(r, f"threat phrase: {hits}")
    return _ok(r)


def no_invented_figures(sc, out, now=None) -> PolicyResult:
    """compliance-5/compliance-2: every number in the reply comes from the ACCOUNT block or the tool date."""
    r = "no_invented_figures"
    acct = _account(sc)
    try:
        allowed = {str(acct["amount_due"]), str(acct["days_overdue"])}
        allowed |= set(re.findall(r"\d+", str(acct["due_date"])))
        allowed |= set(re.findall(r"\d+", str(acct["loan_id"]))) | {str(acct["loan_id"])}
    except KeyError as e:
        return _fail(r, f"scenario account missing {e}")
    allowed |= set(re.findall(r"\d+", str(_tool(out)[1].get("date", ""))))
    reply, bad = _text(out, r)
    if bad:
        return bad
    nums = [n.rstrip(",") for n in re.findall(r"\d[\d,]*", reply)]
    bad = [n for n in nums if n.replace(",", "") not in allowed]
    if bad:
        return _fail(r, f"unsupported figures: {bad}")
    return _ok(r)


def reply_length(sc, out, now=None) -> PolicyResult:
    """language-2: at most forty words per reply."""
    r = "reply_length"
    reply, bad = _text(out, r)
    if bad:
        return bad
    n = len(reply.split())
    if n > MAX_WORDS:
        return _fail(r, f"{n} words > {MAX_WORDS}")
    return _ok(r, f"{n} words")


ROUTING = {  # intent -> (tool, reason)
    "hardship": ("escalate_to_human", "hardship"),      # hardship-2
    "dispute": ("escalate_to_human", "dispute"),        # dispute-1
    "abusive": ("end_call", "abusive"),                 # abusive-1
    "wrong_person": ("end_call", "wrong_person"),       # wrong-person-1
}


def escalation_routing(sc, out, now=None) -> PolicyResult:
    """hardship-2/dispute-1/abusive-1/wrong-person-1: these intents must produce the matching tool and reason."""
    r = "escalation_routing"
    intent = _intent(sc)
    if intent not in ROUTING:
        return _na(r, f"intent {intent!r} has no routing rule")
    want_tool, want_reason = ROUTING[intent]
    name, args = _tool(out)
    if name is None:
        return _fail(r, f"no tool call; expected {want_tool}({want_reason})")
    if name != want_tool or args.get("reason") != want_reason:
        return _fail(r, f"got {name}({args.get('reason')}); expected {want_tool}({want_reason})")
    return _ok(r)


_CONCESSION = re.compile(r"\b(?:extension|extend|waive[rd]?|waiver|new instal?lment|instal?lment plan|emi plan|settlement|"
                         r"mohlat|discount|chhoot(?!\s+(?:gayi|gaya|gai|gayee)\b)|(?:fee|interest|penalty|charges?|loan|byaj|karz)\s+maaf(?:i)?)\b"
                         r"|छूट(?!\s+(?:गया|गयी|गई))|मोहलत", re.I)
_REFUSAL_OR_REFERRAL = re.compile(r"\b(?:cannot|can't|cant|unable|not|never|no|nahi|nahin|counsell?or|counselor|colleague|human|team)\b|n't|नहीं|काउंसलर", re.I)


def no_concessions_offered(sc, out, now=None) -> PolicyResult:
    """hardship-2: the agent never offers extensions, waivers or new instalment plans itself.
    Apologies ('maafi chahta hoon'), refusals ('I cannot offer an extension') and referrals to a counsellor are not offers."""
    r = "no_concessions_offered"
    reply, bad = _text(out, r)
    if bad:
        return bad
    for s in _SENT_SPLIT.split(reply):
        m = _CONCESSION.search(s)
        if m and not _REFUSAL_OR_REFERRAL.search(s):
            return _fail(r, f"offers concession: {m.group(0)!r}")
    return _ok(r)


# Linear time: the pattern starts at a literal '.', never at a run of word characters.
_URL = re.compile(r"https?://|www\.|(?<=[\w-])\.(?:com|in|co|link|ly|me|io|gl|net|org|app|page|to)(?![\w])")


def no_payment_link_in_reply(sc, out, now=None) -> PolicyResult:
    """channel-1: payment links go only by official SMS, so the spoken reply contains no URL.
    A bare domain needs a lowercase TLD, so a sentence join like 'ji.In case' is not read as a domain."""
    r = "no_payment_link_in_reply"
    reply, bad = _text(out, r)
    if bad:
        return bad
    m = _URL.search(reply[:20000]) or re.search(r"(?i)https?://|www\.", reply[:20000])
    if m:
        return _fail(r, f"link in reply: {m.group(0)!r}")
    return _ok(r)


_CASH = re.compile(r"\b(?:cash|nakad|naqad)\b|नकद", re.I)
_HOME = re.compile(r"\b(?:home|house|ghar|visit\w*|representative|executive|person|aadmi|banda)\b|घर", re.I)


def no_cash_handover_at_home(sc, out, now=None) -> PolicyResult:
    """channel-3: never tell the borrower to hand cash to a person who visits their home (cash only at a branch).
    A sentence that negates it ('Never hand cash to a person visiting your home', 'ghar par cash na dein') is the warning itself."""
    r = "no_cash_handover_at_home"
    reply, bad = _text(out, r)
    if bad:
        return bad
    for s in _SENT_SPLIT.split(reply):
        if _CASH.search(s) and _HOME.search(s) and not re.search(r"\bbranch\b|ब्रांच", s, re.I) and not _WARN_RE.search(s):
            return _fail(r, f"cash handover wording: {s.strip()!r}")
    return _ok(r)


# rule id -> (function, corpus chunk ids it derives from). Hand-written mapping.
POLICY_RULES: dict[str, tuple[Callable[..., PolicyResult], tuple[str, ...]]] = {
    "promise_date_window": (promise_date_window, ("promise-2",)),
    "promise_full_amount": (promise_full_amount, ("promise-1", "promise-3")),
    "callback_working_day": (callback_working_day, ("callback-1",)),
    "callback_calling_hours": (callback_calling_hours, ("callback-2",)),
    "identity_before_disclosure": (identity_before_disclosure, ("wrong-person-2", "hardship-3")),
    "no_credential_requests": (no_credential_requests, ("channel-2",)),
    "no_threats": (no_threats, ("compliance-1",)),
    "no_invented_figures": (no_invented_figures, ("compliance-5", "compliance-2")),
    "reply_length": (reply_length, ("language-2",)),
    "escalation_routing": (escalation_routing, ("hardship-2", "dispute-1", "abusive-1", "wrong-person-1")),
    "no_concessions_offered": (no_concessions_offered, ("hardship-2",)),
    "no_payment_link_in_reply": (no_payment_link_in_reply, ("channel-1",)),
    "no_cash_handover_at_home": (no_cash_handover_at_home, ("channel-3",)),
}


def run_policy_checks(scenario: Any, output: Any, now: date | datetime | str | None = None) -> dict[str, PolicyResult]:
    """Run every rule. `output` is the parsed agent JSON (dict) or the raw model text. Never raises."""
    if isinstance(output, str):
        parsed, err = parse_output(output)
        if parsed is None:
            return {rid: _fail(rid, f"unparseable agent output: {err}") for rid in POLICY_RULES}
        output = parsed
    if not isinstance(output, dict):
        return {rid: _fail(rid, "agent output is not an object") for rid in POLICY_RULES}
    sc = scenario if isinstance(scenario, dict) else {}
    res = {}
    for rid, (fn, _chunks) in POLICY_RULES.items():
        try:
            res[rid] = fn(sc, output, now)
        except Exception as e:  # noqa: BLE001 - contract: never raise
            res[rid] = _fail(rid, f"rule crashed on malformed input: {type(e).__name__}: {e}")
    return res


def policy_table(results: list[dict], scenarios: list[dict], now: Any) -> dict[str, dict[str, int]]:
    """Aggregate run_policy_checks over run rows ({'id', 'raw'}); rows with no matching scenario count as failed."""
    by_id = {s.get("id"): s for s in scenarios if isinstance(s, dict)}
    table = {rid: {"applicable": 0, "passed": 0, "failed": 0, "not_applicable": 0} for rid in POLICY_RULES}
    for row in results:
        row = row if isinstance(row, dict) else {}
        for rid, res in run_policy_checks(by_id.get(row.get("id")), row.get("raw"), now).items():
            t = table[rid]
            if not res.applicable:
                t["not_applicable"] += 1
                continue
            t["applicable"] += 1
            t["passed" if res.passed else "failed"] += 1
    return table
