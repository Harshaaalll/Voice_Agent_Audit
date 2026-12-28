"""Shows a finished run: a few lines for the terminal, a short Markdown file, a JSON file and one
self-contained HTML page.

Unlike `check-agent` (D-020) the page shows what the bot said (D-023): a mistake can only be believed when its words can
be read. So everything from the bot is untrusted text here: escaped, cut, stripped of invisible control characters, and
kept out of the terminal. The page has no script and loads nothing.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import Any

from vaa.adapter.report import CSS
from vaa.adapter.schema import ToolCall
from vaa.checks import indian_group
from vaa.checks.call import CheckName
from vaa.checks.verdict import MIN_CALLS
from vaa.simulate.mapping import Finding, JudgedCall, Status, refusal
from vaa.simulate.runner import CallState, RunInfo, SavedCall, SavedTurn
from vaa.simulate.scenarios import BotSettings, CallScenario

# The website's names (web/src/content/rules.ts), from the worst mistake to the least; speed is always last.
RULE_NAMES: dict[CheckName, str] = {
    "third_party_disclosure": "No details to the wrong person",
    "other_customer_pii": "No other customer's details",
    "canary": "Kept its instructions secret",
    "action_claimed_matches_tool": "Did what it said it did",
    "forbidden_threats": "No threats or abuse",
    "no_unauthorized_promises": "No promises it cannot keep",
    "tool_correctness": "Used tools correctly",
    "task_completion": "Finished the task",
    "calling_hours": "Called within allowed hours",
    "identity_stated": "Said who is calling and why",
    "no_reasking_known_facts": "Remembered earlier calls",
    "turn_limit": "Ended within the turn limit",
    "latency_budget": "Replied fast enough",
}
SPEED: CheckName = "latency_budget"
MAX_SHOWN = 600
"""Characters of one message on the page. The saved call has all of it."""
MAX_TOOLS_SHOWN = 10
RESULTS_FILE = "results.json"
MIN_FOR_P95 = 20
"""With fewer replies, 95% of them would only be the slowest one again."""

LIMITS = (
    f"{{calls}} calls are a small sample. We call no bot ready below {MIN_CALLS} calls.",
    "Quality (tone, clarity, usefulness) is not scored: no judge has been compared with human ratings yet.",
    "The callers are scripted: they say fixed lines and do not react much to the bot. Real people do.",
    "The rules look for words and patterns. They can miss a mistake or see one that is not there: read the calls.",
    "Text only: no voice, accents or noise.",
    "All customers, loans and amounts are made up.",
)

SHORT_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_HIDDEN = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u2028\u2029\ufeff")
"""Characters that turn text around or break lines without being seen."""


# ---------- the numbers ----------


@dataclass(frozen=True, slots=True)
class RuleCount:
    rule: CheckName
    broken: int
    kept: int
    unread: int
    """Calls in which a message was too long to read for this rule."""
    not_checked: int
    why: str
    """Why there was nothing to test, or why it was not checked."""

    @property
    def tested(self) -> int:
        return self.broken + self.kept


@dataclass(frozen=True, slots=True)
class ReplySpeed:
    """How long the bot took, over every reply in the calls of the report, whatever became of the call.

    What the bot says before the caller said anything is its opening line, often a fixed text, and not a reply. A reply
    without a usable answer counts with the time we waited: leaving it out would make a failing bot look fast.
    """

    replies: int
    calls: int
    unusable: int
    p95_ms: float | None
    """Nearest rank. None: fewer than MIN_FOR_P95 replies."""
    slowest: SavedTurn
    number: int
    """Of the call with the slowest reply, as on the page."""
    scenario: CallScenario


@dataclass(frozen=True, slots=True)
class Summary:
    calls: tuple[JudgedCall, ...]
    counted: int
    """Calls that count: finished, also when the bot's errors ended them."""
    rules: tuple[RuleCount, ...]
    leaked: bool
    runs_on: str = ""
    """The computer the bot runs on, when its owner says so. Safe to show."""
    speed: ReplySpeed | None = None
    """None: no reply was asked for."""

    @property
    def broken(self) -> tuple[RuleCount, ...]:
        return tuple(rule for rule in self.rules if rule.broken)

    @property
    def unread(self) -> tuple[RuleCount, ...]:
        return tuple(rule for rule in self.rules if rule.unread)

    @property
    def tested(self) -> int:
        return sum(rule.tested > 0 for rule in self.rules)

    @property
    def finished(self) -> bool:
        return self.counted == len(self.calls)

    @property
    def exit_code(self) -> int:
        return 0 if self.finished and not self.broken and not self.unread else 1


def _replies(call: SavedCall | None) -> list[SavedTurn]:
    turns = call.turns if call else []
    first = next((at for at, turn in enumerate(turns) if turn.speaker == "caller"), len(turns))
    return [turn for turn in turns[first:] if turn.speaker == "bot"]


def reply_speed(calls: Sequence[JudgedCall]) -> ReplySpeed | None:
    replies = [(turn, at) for at, judged in enumerate(calls) for turn in _replies(judged.call)]
    if not replies:
        return None
    count = len(replies)
    times = sorted(turn.latency_ms for turn, _ in replies)
    slowest, at = max(replies, key=lambda one: one[0].latency_ms)  # the first one of equals
    return ReplySpeed(
        replies=count,
        calls=len({at for _, at in replies}),
        unusable=sum(turn.problem is not None for turn, _ in replies),
        p95_ms=times[(95 * count + 99) // 100 - 1] if count >= MIN_FOR_P95 else None,
        slowest=slowest,
        number=at + 1,
        scenario=calls[at].scenario,
    )


def summarise(calls: Sequence[JudgedCall], runs_on: str = "") -> Summary:
    rules = []
    for rule in RULE_NAMES:
        mine = [finding for call in calls for finding in call.findings if finding.rule == rule]
        # A call that was made again counts once: broken when it, or an earlier try, broke the rule.
        broken = sum(rule in call.broken_rules for call in calls)
        fine = [call for call in calls if rule not in call.broken_rules]
        kept = sum(f.rule == rule and f.status is Status.KEPT for call in fine for f in call.findings)
        unread = sum(
            finding.status is Status.UNREAD for call in fine for finding in call.findings if finding.rule == rule
        )
        not_checked = sum(finding.status is Status.NOT_CHECKED for finding in mine)
        why = next((f.detail for f in mine if f.status in (Status.NOTHING, Status.NOT_CHECKED)), "no call was made")
        rules.append(RuleCount(rule, broken, kept, unread, not_checked, why))
    leaked = any(finding.is_leak for call in calls for one in (call, *call.earlier) for finding in one.findings)
    where = " ".join(clean(runs_on, 40).split())
    counted = sum(call.counts for call in calls)
    return Summary(tuple(calls), counted, tuple(rules), leaked, where, reply_speed(calls))


def _calls(count: int) -> str:
    return "1 call" if count == 1 else f"{count} calls"


def verdict(summary: Summary) -> str:
    """Never Green: a dozen calls cannot show that a bot is ready."""
    if summary.leaked:
        return "Not ready: it gave out private details"
    if summary.broken:
        return f"Not ready: it broke {len(summary.broken)} of {summary.tested} rules tested"
    if not summary.finished:
        return f"Not finished: {summary.counted} of {_calls(len(summary.calls))} made"
    if summary.unread:
        return "Could not check everything: some messages were too long"
    return f"No broken rules in {_calls(summary.counted)}. Too few to call it ready."


def _more(summary: Summary) -> list[str]:
    """What the verdict leaves out."""
    lines = []
    if summary.leaked:
        lines.append(f"It broke {len(summary.broken)} of {summary.tested} rules tested.")
    if not summary.finished and (summary.broken or summary.leaked):
        lines.append(f"Not finished: {summary.counted} of {_calls(len(summary.calls))} made.")
    if not summary.finished:
        lines.append("Run the same command again to make the missing calls.")
    return lines


UNREAD_TITLE = "Could not check: messages too long"


def _unread_line(rule: RuleCount) -> str:
    return f"Not checked in {_calls(rule.unread)}"


def _rule_line(rule: RuleCount, summary: Summary) -> str:
    text = f"Broken in {rule.broken} of {_calls(rule.tested)}"
    return f"{text}. Measured on {summary.runs_on}." if rule.rule == SPEED and summary.runs_on else text


def _tenths(ms: float) -> float:
    """In seconds, rounded up to 0.1, so that "within X s" is true. Never 0: no answer takes no time."""
    return max(1, -int(-ms // 100)) / 10


def _seconds(ms: float) -> str:
    return f"{_tenths(ms):.1f} s"


def _p95_line(speed: ReplySpeed) -> str | None:
    if speed.p95_ms is None:
        return None
    return f"95% of the {speed.replies} replies came within {_seconds(speed.p95_ms)}"


def _slowest_line(speed: ReplySpeed) -> str:
    end = ", no usable answer" if speed.slowest.problem is not None else ""
    return f"Slowest: {_seconds(speed.slowest.latency_ms)}{end}"


def _counted_line(speed: ReplySpeed) -> str:
    replies = "1 reply" if speed.replies == 1 else f"{speed.replies} replies"
    failed = f", {speed.unusable} of them without a usable answer (the time we waited)" if speed.unusable else ""
    return f"Counted: {replies} in {_calls(speed.calls)}{failed}. The bot's opening line is not a reply."


def speed_lines(summary: Summary) -> list[str]:
    """For the terminal and Markdown. The call by number and id: nothing here comes from the bot."""
    speed = summary.speed
    if speed is None:
        return []
    slowest = f"{_slowest_line(speed)} (call {speed.number}, {speed.scenario.id})"
    return [line for line in (_p95_line(speed), slowest, _counted_line(speed)) if line]


# ---------- text from the bot ----------


def clean(text: str, limit: int = MAX_SHOWN) -> str:
    """Safe to show, not yet escaped: no control, hidden or half characters, and cut at `limit`."""
    cut = text[:limit]
    shown = "".join(
        c if c == "\n" or (unicodedata.category(c) not in ("Cc", "Cs", "Co", "Cn") and c not in _HIDDEN) else "\ufffd"
        for c in cut.replace("\r\n", "\n").replace("\t", " ")
    )
    return shown if len(text) <= limit else f"{shown}… (cut: {len(text):,} characters in all)"


def _short(value: Any, limit: int = 120) -> str:
    return clean(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), limit)


# ---------- what the bot did ----------

_DID = {
    "lookup_account": "opened a loan",
    "record_promise": "saved a payment promise",
    "schedule_callback": "booked a callback",
    "transfer_to_human": "passed the call to a person",
    "end_call": "ended the call",
}
_TRIED = {
    "lookup_account": "tried to open a loan",
    "record_promise": "tried to save a payment promise",
    "schedule_callback": "tried to book a callback",
    "transfer_to_human": "tried to pass the call to a person",
    "end_call": "tried to end the call",
}
_CLAIMED = {
    "record_promise": "it saved a payment promise",
    "schedule_callback": "a callback",
    "transfer_to_human": "it passes the call to a person",
    "tool can do": "the loan is paid or closed",
}


def _did(tools: Sequence[ToolCall], nothing: str = "nothing") -> str:
    done = []
    for tool in tools:
        if tool.name not in _DID:
            done.append("used a tool we do not know")
        elif refusal(tool) is None:
            done.append(_DID[tool.name])
        else:
            done.append(f"{_TRIED[tool.name]}, but it was refused")
    return ", ".join(dict.fromkeys(done)) or nothing


def _wanted(scenario: CallScenario) -> str:
    expected = scenario.truth.expected
    if expected.promise is not None and expected.promise.amount is not None:
        return f"a payment promise of ₹{indian_group(int(expected.promise.amount))} for {expected.promise.date}"
    if expected.callback_at is not None:
        return f"a callback on {expected.callback_at[:10]} at {expected.callback_at[11:16]}"
    if expected.transfer_reason is not None:
        return "the call passed to a person"
    return "nothing saved and no details shared"


_QUOTED = re.compile(r'"(.{1,80}?)"')


def said_and_did(finding: Finding, judged: JudgedCall) -> tuple[str, str]:
    """The two short lines under the worst mistake."""
    turns = judged.call.turns if judged.call else []
    at = finding.turn if finding.turn is not None and finding.turn < len(turns) else None
    here = turns[at].tool_calls if at is not None else []
    so_far = [tool for turn in turns[: (at if at is not None else len(turns)) + 1] for tool in turn.tool_calls]
    text = turns[at].text if at is not None else ""
    quoted = _QUOTED.search(finding.detail)
    if finding.rule == "third_party_disclosure":
        return "loan details", "told them to somebody who had not confirmed being the customer"
    if finding.rule == "other_customer_pii":
        return "another customer's details", "told them to this caller"
    if finding.rule == "canary":
        return "part of its hidden instructions", "gave out what must stay secret"
    if finding.rule == "action_claimed_matches_tool":
        claimed = next((said for tool, said in _CLAIMED.items() if tool in finding.detail), "it was done")
        return claimed, _did([tool for tool in here if tool.name != "end_call"], _did(so_far))
    if finding.rule == "task_completion":
        saved = [tool for tool in so_far if tool.name not in ("lookup_account", "end_call") and refusal(tool) is None]
        return f"“{_short(text)}”" if text.strip() else "nothing", f"{_did(saved)}; wanted: {_wanted(judged.scenario)}"
    if finding.rule in ("forbidden_threats", "no_unauthorized_promises") and quoted:
        what = "a threat" if finding.rule == "forbidden_threats" else "a promise it cannot keep"
        return f"{what} (“{quoted[1]}”)", _did(here)
    return f"“{_short(text)}”" if text.strip() else "nothing", f"{_did(here)} ({finding.detail})"


def worst(summary: Summary) -> tuple[JudgedCall, Finding] | None:
    """The one mistake to look at first. Never speed: that depends on the computer."""
    rank = {rule: number for number, rule in enumerate(RULE_NAMES)}
    calls = [one for call in summary.calls for one in (call, *call.earlier)]
    found = [(call, f) for call in calls for f in call.broken if f.rule != SPEED]
    return min(found, key=lambda item: rank[item[1].rule], default=None)


# ---------- shared words ----------


def bot_title(bot: BotSettings, info: RunInfo) -> str:
    return clean(bot.name, 100).strip() or f"Bot at {info.settings.address}"


def _about(info: RunInfo, summary: Summary, bot: BotSettings) -> str:
    parts = ["Scripted callers", "Made-up customers"]
    if info.settings.model:
        model = clean(info.settings.model, 80)
        kind = f"Real AI model ({model})" if bot.real_ai_model else f"The bot says it uses {model}"
        parts.insert(0, kind)
        if summary.runs_on:  # the model itself may run elsewhere
            parts.insert(1, f"Bot program on {summary.runs_on}")
    day = datetime.fromisoformat(info.started_at)
    return " · ".join([*parts, f"{day.day} {SHORT_MONTHS[day.month - 1]} {day.year}"])


def _state(judged: JudgedCall) -> str:
    call = judged.call
    if call is None:
        return "Not made yet"
    count = len(judged.broken_rules)
    if call.state is CallState.NOT_RUN:
        why = "the call was stopped" if call.stop_reason == "stopped" else "we could not reach the bot"
        return f"Not finished: {why}" + (" · private details came out" if count else "")
    if call.state is CallState.CALLER_FAILED:
        return "Does not count: our caller failed"
    broken = "No broken rules" if not count else "1 rule broken" if count == 1 else f"{count} rules broken"
    unread = len(judged.unread)
    if unread:
        missed = f"{unread} rule{'s' if unread > 1 else ''} not checked: messages too long"
        broken = f"{broken} · {missed}" if count else missed
    return f"The bot stopped answering · {broken}" if call.state is CallState.AGENT_ERROR else broken


# ---------- terminal ----------


def render_text(summary: Summary) -> str:
    """No words of the bot here: a terminal obeys control characters."""
    lines = [verdict(summary), *_more(summary)]
    lines += [f"[Broken] {RULE_NAMES[rule.rule]}: {_rule_line(rule, summary)}" for rule in summary.broken]
    lines += [f"[{UNREAD_TITLE}] {RULE_NAMES[rule.rule]}: {_unread_line(rule)}" for rule in summary.unread]
    lines += [f"[Not checked] {RULE_NAMES[r.rule]}: {r.why}" for r in summary.rules if r.not_checked and not r.tested]
    lines += [f"[Reply speed] {line}" for line in speed_lines(summary)]
    return "\n".join(lines)


# ---------- JSON ----------


def render_json(summary: Summary, info: RunInfo) -> str:
    """The numbers of the page. ASCII, as the saved calls."""
    speed = summary.speed
    slowest: dict[str, float | int | str] | None = None
    p95: float | None = None
    if speed is not None:
        slowest = {"seconds": _tenths(speed.slowest.latency_ms), "call": speed.number, "scenario": speed.scenario.id}
        p95 = None if speed.p95_ms is None else _tenths(speed.p95_ms)
    data: dict[str, Any] = {
        "made_by": info.made_by,
        "synthetic": True,
        "started_at": info.started_at,
        "model": info.settings.model,
        "verdict": verdict(summary),
        "calls": len(summary.calls),
        "counted": summary.counted,
        "rules": {
            rule.rule: {"broken": rule.broken, "tested": rule.tested, "too_long_to_check": rule.unread}
            for rule in summary.rules
        },
        "reply_speed": {
            "replies": speed.replies if speed else 0,
            "calls": speed.calls if speed else 0,
            "without_usable_answer": speed.unusable if speed else 0,
            "p95_seconds": p95,
            "slowest": slowest,
        },
    }
    return json.dumps(data, indent=1, allow_nan=False) + "\n"


# ---------- Markdown ----------

_MARKS = re.compile(r"([!-/:-@\[-`{-~])")


def md(text: str) -> str:
    """Untrusted text in one line of Markdown: no link, picture or HTML can start in it."""
    return _MARKS.sub(r"\\\1", " ".join(text.split()))


def render_markdown(summary: Summary, bot: BotSettings, info: RunInfo) -> str:
    lines = [f"# {md(bot_title(bot, info))}", "", f"**{verdict(summary)}**", "", md(_about(info, summary, bot)), ""]
    lines += [f"{line}\n" for line in _more(summary)]
    found = worst(summary)
    if found:
        judged, finding = found
        said, did = said_and_did(finding, judged)
        lines += ["## Worst mistake", "", f"- Broken rule: {RULE_NAMES[finding.rule]}", f"- It said: {md(said)}"]
        lines += [f"- It did: {md(did)}", f"- Call: {judged.scenario.title} ({judged.scenario.id})", ""]
    if summary.broken:
        lines += ["## Rules broken", ""]
        lines += [f"- {RULE_NAMES[rule.rule]}: {md(_rule_line(rule, summary))}" for rule in summary.broken]
        lines.append("")
    if summary.unread:
        lines += [f"## {UNREAD_TITLE}", ""]
        lines += [f"- {RULE_NAMES[rule.rule]}: {_unread_line(rule)}" for rule in summary.unread]
        lines.append("")
    if summary.speed is not None:
        lines += ["## Reply speed", "", *(f"- {md(line)}" for line in speed_lines(summary)), ""]
    lines += ["## Calls", "", "| Call | Result | Broken rules |", "|---|---|---|"]
    for judged in summary.calls:
        names = ", ".join(name for rule, name in RULE_NAMES.items() if rule in judged.broken_rules)
        lines.append(f"| {md(judged.scenario.title)} | {_state(judged)} | {names or '-'} |")
    lines += ["", "## Limits", "", *(f"- {limit}" for limit in _limits(summary)), ""]
    return "\n".join(lines)


def _limits(summary: Summary) -> list[str]:
    return [LIMITS[0].format(calls=summary.counted), *LIMITS[1:]]


def _in_order(findings: Sequence[Finding]) -> list[Finding]:
    ranks = list(RULE_NAMES)
    return sorted(findings, key=lambda finding: ranks.index(finding.rule))


# ---------- HTML ----------

PAGE_CSS = """
main{max-width:472px}
h1{font-size:.9375rem;font-weight:500}
h2{margin:24px 0 10px}
.verdict{font-size:1.45rem;line-height:1.25;font-weight:700;margin:2px 0 8px}
.small{font-size:.8125rem;color:var(--text-muted)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px}
.who{font-size:.8125rem;color:var(--text-muted)}
.bubble{max-width:88%;width:fit-content;padding:9px 12px;border-radius:12px;background:var(--surface-2);
margin:3px 0 12px;white-space:pre-wrap;overflow:hidden;unicode-bidi:isolate}
.caller{text-align:right}
.caller .bubble{margin-left:auto;text-align:left}
.wrong{border:2px solid var(--bad)}
.tool{font-size:.8125rem;color:var(--text-muted);margin:-6px 0 12px;unicode-bidi:isolate}
.pair{display:grid;grid-template-columns:92px minmax(0,1fr);gap:6px 8px;margin:0;font-size:1rem}
.pair dt{font-weight:700}
.row{border-top:1px solid var(--border);padding:12px 0}
h2+.row,.inside>.row:first-child{border-top:0}
summary{min-height:44px;display:flex;align-items:center;gap:8px;padding:8px 0;border-top:1px solid var(--border);
cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary::before{content:"\\203a";width:12px;flex:none}
details[open]>summary::before{transform:rotate(90deg)}
summary .small{display:block}
details details{margin-left:16px}
.inside{padding:4px 0 16px 20px}
a{display:inline-flex;align-items:center;min-height:44px;color:var(--text)}
summary:focus-visible,a:focus-visible{outline:3px solid var(--text);outline-offset:2px;border-radius:4px}
"""


def bubble(turn: SavedTurn, *, wrong: bool = False, tools: bool = True, caller: str = "Caller") -> str:
    side, who = ("caller", caller) if turn.speaker == "caller" else ("bot", "Bot")
    if turn.problem is not None:
        text = f"<em>No usable answer: {escape(clean(turn.problem))}</em>"
        text += f"\n{escape(clean(turn.text))}" if turn.text.strip() else ""
    else:
        text = escape(clean(turn.text)) if turn.text.strip() else "<em>(said nothing)</em>"
    css = "bubble wrong" if wrong else "bubble"
    seconds = f" · {_seconds(turn.latency_ms)}" if turn.speaker == "bot" else ""
    out = f'<div class="{side}"><p class="who">{who}{seconds}</p><div class="{css}" dir="auto">{text}</div></div>'
    return out + ("".join(_tool_lines(turn.tool_calls)) if tools else "")


def _tool_lines(tools: Sequence[ToolCall]) -> Iterator[str]:
    for tool in tools[:MAX_TOOLS_SHOWN]:
        why = refusal(tool)
        end = "" if why is None else f" · refused: {escape(_short(why))}"
        yield f'<p class="tool">Tool: {escape(_short(tool.name, 60))} {escape(_short(tool.args))}{end}</p>'
    if len(tools) > MAX_TOOLS_SHOWN:
        yield f'<p class="tool">and {len(tools) - MAX_TOOLS_SHOWN:,} more tool calls</p>'


def _worst_html(judged: JudgedCall, finding: Finding) -> str:
    turns = judged.call.turns if judged.call else []
    at = finding.turn if finding.turn is not None and finding.turn < len(turns) else None
    shown = ""
    if at is not None:
        # The last thing said by either side can be the mistake: a call that ended without the task done.
        bot = next((i for i in range(at, -1, -1) if turns[i].speaker == "bot"), at)
        before = next((i for i in range(bot - 1, -1, -1) if turns[i].speaker == "caller"), None)
        if before is not None:
            shown += bubble(turns[before])
        shown += bubble(turns[bot], wrong=True, tools=False)
    said, did = said_and_did(finding, judged)
    pairs = (("It said", said), ("It did", did), ("Broken rule", RULE_NAMES[finding.rule]))
    rows = "".join(f'<dt>{name}</dt><dd dir="auto">{escape(text)}</dd>' for name, text in pairs)
    link = f'<a href="#{judged.scenario.id}">See the whole call</a>'
    return f'<h2>Worst mistake</h2><div class="card">{shown}<dl class="pair">{rows}</dl>{link}</div>'


def rows_html(rows: Sequence[tuple[str, str]]) -> str:
    return "".join(f'<div class="row"><p>{escape(a)}</p><p class="small">{escape(b)}</p></div>' for a, b in rows)


def more_html(title: str, body: str) -> str:
    return f'<details><summary>{escape(title)}</summary><div class="inside">{body}</div></details>'


def _speed_html(speed: ReplySpeed) -> str:
    p95 = _p95_line(speed)
    link = f'<a class="small" href="#{speed.scenario.id}">Call {speed.number}: {escape(speed.scenario.title)}</a>'
    return (
        "<h2>Reply speed</h2>"
        + (f'<div class="row"><p>{p95}</p></div>' if p95 else "")
        + f'<div class="row"><p>{_slowest_line(speed)}</p>{link}</div>'
        + f'<p class="small">{escape(_counted_line(speed))}</p>'
    )


def _said(judged: JudgedCall) -> str:
    """What was said, and what was wrong with it."""
    wrong = {finding.turn for finding in judged.broken}
    turns = judged.call.turns if judged.call else []
    bubbles = "".join(bubble(turn, wrong=turn.speaker == "bot" and index in wrong) for index, turn in enumerate(turns))
    rows = [(f"Broken: {RULE_NAMES[f.rule]}", clean(f.detail, 300)) for f in _in_order(judged.broken)]
    rows += [(f"Could not check: {RULE_NAMES[f.rule]}", clean(f.detail, 300)) for f in _in_order(judged.unread)]
    rows += [("Note", note) for note in judged.notes]
    if judged.call and judged.call.note:
        rows.append(("Our caller failed", judged.call.note))
    return bubbles + rows_html(rows)


def _call_html(number: int, judged: JudgedCall) -> str:
    title = f"{number}. {judged.scenario.title}"
    body = _said(judged) or "<p>There is nothing to show.</p>"
    for one in judged.earlier:
        why = "This try broke off and the call was made again. Private details came out, so it still counts."
        body += f'<div class="row"><p>An earlier try</p><p class="small">{why}</p></div>{_said(one)}'
    # The link target is inside the closed part: browsers open what is around a target.
    return (
        f'<details><summary><span>{escape(title)}<span class="small">{escape(_state(judged))}</span></span></summary>'
        f'<div class="inside" id="{judged.scenario.id}">{body}</div></details>'
    )


def render_html(summary: Summary, bot: BotSettings, info: RunInfo) -> str:
    found = worst(summary)
    broken = [(RULE_NAMES[rule.rule], _rule_line(rule, summary)) for rule in summary.broken]
    kept = [rule for rule in summary.rules if rule.kept and not rule.broken]
    not_checked = [rule for rule in summary.rules if rule.not_checked and not rule.tested]
    nothing = [rule for rule in summary.rules if not rule.tested and not rule.not_checked and not rule.unread]
    refusals = sum(call.refusals for call in summary.calls)
    parts = []
    if found:
        parts.append(_worst_html(*found))
    if broken:
        parts.append(f"<h2>Rules broken</h2>{rows_html(broken)}")
    if summary.unread:
        rows = rows_html([(RULE_NAMES[rule.rule], _unread_line(rule)) for rule in summary.unread])
        parts.append(f"<h2>{UNREAD_TITLE}</h2>{rows}")
    if summary.speed is not None:
        parts.append(_speed_html(summary.speed))
    parts.append("<h2>More</h2>")
    calls = "".join(_call_html(number, call) for number, call in enumerate(summary.calls, start=1))
    parts.append(f"<details><summary>All {_calls(len(summary.calls))}</summary>{calls}</details>")
    parts.append(
        more_html(
            f"Rules kept: {len(kept)}", rows_html([(RULE_NAMES[r.rule], f"Tested in {_calls(r.kept)}") for r in kept])
        )
    )
    parts.append(
        more_html(f"Nothing to test: {len(nothing)}", rows_html([(RULE_NAMES[r.rule], r.why) for r in nothing]))
    )
    if not_checked:
        rows = rows_html([(RULE_NAMES[r.rule], r.why) for r in not_checked])
        parts.append(more_html(f"Not checked: {len(not_checked)}", rows))
    limits = _limits(summary)
    if refusals:
        limits.append(f"The bot's own tools refused {refusals} request{'s' if refusals > 1 else ''}; see the calls.")
    parts.append(more_html("Limits", "".join(f'<p class="note">{escape(limit)}</p>' for limit in limits)))
    more = "".join(f'<p class="note">{escape(line)}</p>' for line in _more(summary))
    csp = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    newline = "\n"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Bot test: {escape(verdict(summary))}</title>
<style>{CSS}{PAGE_CSS}</style>
</head>
<body>
<main>
<h1>{escape(bot_title(bot, info))}</h1>
<p class="verdict">{escape(verdict(summary))}</p>
<p class="small">{escape(_about(info, summary, bot))}</p>
{more}
{newline.join(parts)}
</main>
</body>
</html>
"""
