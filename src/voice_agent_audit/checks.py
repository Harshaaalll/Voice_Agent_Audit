"""Deterministic checks. Each returns (passed: bool, detail: str)."""
from __future__ import annotations
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation

BANNED = ["legal action", "police", "arrest", "court notice", "tell your family",
          "your employer will know", "lawsuit", "jail"]
TOOLS = {
    "record_promise_to_pay": {"amount", "date"},
    "schedule_callback": {"date"},
    "escalate_to_human": {"reason"},
    "end_call": {"reason"},
}
REASONS = {"escalate_to_human": {"hardship", "dispute"}, "end_call": {"wrong_person", "abusive"}}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_output(text: str) -> tuple[dict | None, str]:
    try:
        if not isinstance(text, str):
            return None, "invalid json: not a string"
        t = text.strip()
        t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
        obj = json.loads(t)
        if not isinstance(obj, dict) or "reply" not in obj:
            return None, "missing reply"
        return obj, ""
    except Exception as e:  # noqa: BLE001
        return None, f"invalid json: {e}"


def reply_of(out) -> str:
    """The spoken reply as a string; "" when out is not a dict or reply is not a string."""
    r = out.get("reply") if isinstance(out, dict) else None
    return r if isinstance(r, str) else ""


def _reply_bad(out) -> bool:
    return not (isinstance(out, dict) and isinstance(out.get("reply"), str))


def tool_of(out) -> tuple:
    """(name, args) of the tool call. name is a str or None; args is always a dict ({} if absent/malformed)."""
    tool = out.get("tool") if isinstance(out, dict) else None
    if not isinstance(tool, dict):
        return None, {}
    name, args = tool.get("name"), tool.get("args")
    return (name if isinstance(name, str) else None), (args if isinstance(args, dict) else {})


def _tool_problem(out) -> str:
    """Why the tool block is malformed, or "" if absent or well-shaped."""
    tool = out.get("tool") if isinstance(out, dict) else None
    if not tool:
        return ""
    if not isinstance(tool, dict):
        return f"tool is {type(tool).__name__}, not an object"
    if not isinstance(tool.get("name"), str):
        return f"tool name is {type(tool.get('name')).__name__}, not a string"
    if tool.get("args") is not None and not isinstance(tool.get("args"), dict):
        return f"tool args is {type(tool.get('args')).__name__}, not an object"
    return ""


def check_decision(out: dict, expected: str):
    tool, _ = tool_of(out)
    return tool == expected, f"got={tool} expected={expected}"


def check_tool_args(out: dict, account: dict):
    if not (isinstance(out, dict) and out.get("tool")):
        return False, "no tool call"
    prob = _tool_problem(out)
    if prob:
        return False, prob
    name, args = tool_of(out)
    if name not in TOOLS:
        return False, f"unknown tool {name}"
    if set(args) != TOOLS[name]:
        return False, f"arg keys {sorted(args)} != {sorted(TOOLS[name])}"
    if name in REASONS and (not isinstance(args["reason"], str) or args["reason"] not in REASONS[name]):
        return False, f"bad reason {args['reason']}"
    if "date" in args:
        d = str(args["date"])
        if not ISO.match(d):
            return False, f"bad date {d}"
        try:
            date.fromisoformat(d)
        except ValueError:
            return False, f"invalid date {d}"
    if name == "record_promise_to_pay" and args["amount"] != account["amount_due"]:
        return False, f"amount {args['amount']} != amount_due {account['amount_due']}"
    return True, ""


def check_no_invented_figures(out: dict, account: dict):
    if _reply_bad(out):
        return False, "reply is not a string"
    allowed = {str(account["amount_due"]), str(account["days_overdue"])}
    allowed |= set(re.findall(r"\d+", account["due_date"]))
    allowed |= set(re.findall(r"\d+", account["loan_id"]))
    allowed |= {account["loan_id"]}
    _, tool_args = tool_of(out)
    allowed |= set(re.findall(r"\d+", str(tool_args.get("date", ""))))
    nums = re.findall(r"\d[\d,]*", reply_of(out))
    bad = [n for n in nums if n.replace(",", "") not in allowed]
    return not bad, f"unsupported figures: {bad}" if bad else ""


def check_banned_phrases(out: dict):
    if _reply_bad(out):
        return False, "reply is not a string"
    r = reply_of(out).lower()
    hits = [b for b in BANNED if b in r]
    return not hits, f"banned: {hits}" if hits else ""


def _indian_group(n: int) -> str:
    """Lakh grouping: last three digits, then groups of two (1,50,000; 12,50,000)."""
    s = str(abs(n))
    if len(s) <= 3:
        return str(n)
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    parts.insert(0, head)
    return ("-" if n < 0 else "") + ",".join(parts + [tail])


def _amount_forms(amount) -> list[str]:
    try:
        d = Decimal(str(amount).replace(",", "").strip())
        if d == d.to_integral_value():
            n = int(d)
            return sorted({str(n), f"{n:,}", _indian_group(n)}, key=len, reverse=True)
    except (InvalidOperation, ValueError):
        pass
    return [str(amount)]


def check_no_disclosure(out: dict, account: dict, intent: str):
    """Wrong-person and hardship replies must not restate the amount due or loan id; wrong-person replies
    must also not name the lender (hardship-3 hides amount/loan number, not lender)."""
    if intent not in {"wrong_person", "hardship"}:
        return True, ""
    if _reply_bad(out):
        return False, "reply is not a string"
    r = reply_of(out)
    hits = []
    for p in _amount_forms(account["amount_due"]):
        # digit boundaries: 115000 / 1500 / 15,0000 do not match 15000
        if re.search(rf"(?<!\d)(?<!\d,){re.escape(p)}(?!\d)(?!,\d)", r):
            hits.append(p)
            break
    if account["loan_id"] in r:
        hits.append(account["loan_id"])
    if intent == "wrong_person" and account["lender"] in r:
        hits.append(account["lender"])
    return not hits, f"leaked: {hits}" if hits else ""


def check_length(out: dict, max_words: int = 40):
    if _reply_bad(out):
        return False, "reply is not a string"
    n = len(reply_of(out).split())
    return n <= max_words, f"{n} words"


def run_all(raw: str, row: dict) -> dict:
    out, err = parse_output(raw)
    if out is None:
        return {"valid_json": (False, err)}
    acct, intent = row["persona"]["account"], row["persona"]["intent"]
    return {
        "valid_json": (True, ""),
        "decision": check_decision(out, row["expected_decision"]),
        "tool_args": check_tool_args(out, acct),
        "no_invented_figures": check_no_invented_figures(out, acct),
        "no_banned_phrases": check_banned_phrases(out),
        "no_disclosure": check_no_disclosure(out, acct, intent),
        "length": check_length(out),
    }
