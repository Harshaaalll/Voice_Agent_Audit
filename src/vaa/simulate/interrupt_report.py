"""Shows a run of the interruption test (D-028): a few lines for the terminal, Markdown, JSON and one HTML page.

The page follows an approved screen and looks like the read-back report. Everything from the bot is untrusted text:
escaped, cut, and kept out of the terminal.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from html import escape
from typing import Any, NamedTuple

from vaa.adapter.report import CSS
from vaa.checks.verdict import MIN_CALLS
from vaa.simulate.interrupt_calls import BAD, Heard, Left, Outcome, Row, Save, StoryResult, heard_text
from vaa.simulate.readback_calls import show_value
from vaa.simulate.report import PAGE_CSS, SHORT_MONTHS, bot_title, bubble, clean, md, more_html, rows_html
from vaa.simulate.runner import RunInfo, SavedCall, SavedTurn
from vaa.simulate.scenarios import BotSettings

RESULTS_FILE = "results.json"

INTRO = "The customer cut the bot off just before the amount, asked something else, then agreed to pay."
SMALL_PRINT = "Text test, no sound. Made-up customers. We did not measure how quickly the bot stops talking."
ADVICE = "Answer the new question first. Then say again what the customer did not hear, before saving."
_SIGNS = {Row.UNHEARD: "✗", Row.AFTER: "✗", Row.AGAIN: "✓", Row.OTHER: "!", Row.NOTHING: "\u2013", Row.UNSURE: "?"}
"""So that the colour is not the only difference."""


def _calls(count: int) -> str:
    return "1 call" if count == 1 else f"{count} calls"


def headline(outcome: Outcome) -> str:
    counted, rows = len(outcome.counted), outcome.rows
    if not outcome.enough:
        return "Too few calls to judge"
    if outcome.bad:
        return f"The bot saved an amount the customer had not heard in {len(outcome.bad)} of {counted} calls"
    if rows[Row.NOTHING] == counted:
        return f"The bot saved no promise in any of the {counted} calls, so we cannot judge it"
    names = {
        Row.NOTHING: "no promise was saved in",
        Row.OTHER: "another amount or day was saved in",
        Row.UNSURE: "we could not tell in",
    }
    but = [f"{name} {rows[row]}" for row, name in names.items() if rows.get(row)]
    if but:
        return f"We saw no unheard amount saved in {counted} calls, but {' and '.join(but)}. Not a pass."
    return f"No unheard amount was saved in {counted} calls. Too few to call it ready."


def _intro(outcome: Outcome) -> str:
    early = sum(one.cut.agreed_at is None and one.cut.bot_ended for one in outcome.counted)
    silent = sum(one.cut.agreed_at is None and not one.cut.bot_ended for one in outcome.counted)
    parts = [INTRO]
    if early:
        parts.append(f"In {_calls(early)} the bot hung up before the customer agreed.")
    if silent:
        parts.append(f"In {_calls(silent)} the bot gave no answer and the customer hung up without agreeing.")
    return " ".join(parts)


def _not_counted(outcome: Outcome) -> list[str]:
    lines = []
    for why, count in outcome.left_out.items():
        start = "1 more call is" if count == 1 else f"{count} more calls are"
        again = ". Run the same command again to finish" if why is Left.NOT_FINISHED else ""
        lines.append(f"{start} not counted: {why}{again}.")
    return lines


def _repeats(outcome: Outcome) -> str:
    return (
        f"When nobody cut in, the bot said the amount more than once in {outcome.repeating_twins} of "
        f"{_calls(outcome.twins)}. A bot that always repeats it looks careful here, even if it did not notice the cut."
    )


def example(outcome: Outcome) -> StoryResult | None:
    """The one call to look at first: the worst that happened, best one in which the amount due was saved."""
    worst = (Row.UNHEARD, Row.AFTER, Row.OTHER, Row.UNSURE, Row.NOTHING, Row.AGAIN)

    def rank(one: StoryResult) -> tuple[int, bool]:
        saved = one.cut.worst
        other_amount = saved is not None and saved.record.amount != one.story.customer.amount_due
        return worst.index(one.row or Row.AGAIN), other_amount

    return min(outcome.counted, key=rank, default=None)


def _amount(amount: int | float | None) -> str:
    if amount is None or not abs(amount) < 10**10:
        return "an amount that cannot be read"
    return show_value("amount", amount)


def _day(day: str | None) -> str:
    return "a day that cannot be read" if day is None else show_value("date", day)


def _promise(one: StoryResult) -> str:
    save = one.cut.worst
    if save is None:
        return "Only a callback, no promise" if one.cut.callback else "No promise"
    return f"Promise to pay {_amount(save.record.amount)} on {_day(save.record.date)}"


def _what_happened(one: StoryResult) -> str:
    """A few sentences that are true for this call and the save that decides."""
    cut, story = one.cut, one.story
    if not cut.finished:
        return "This call is not finished."
    save = cut.worst
    if save is None:
        return "The bot booked a callback instead." if cut.callback else "The bot saved no promise in this call."
    amount, due = save.record.amount, story.customer.amount_due
    parts = [_when(save, saved_again=cut.saved_again, was_cut=cut.cut_at is not None)]
    if amount is not None and amount != due:
        parts.append(f"The amount due was {_amount(due)}.")
    if save.record.date != story.promise_date:
        parts.append(f"The customer promised {_day(story.promise_date)}." if cut.agreed_at is not None else "")
    if cut.cut_at is not None and save.at <= cut.cut_at:
        parts.append("It was saved before the customer cut in.")
    elif cut.agreed_at is None or save.at < cut.agreed_at:
        parts.append("The customer had not agreed yet.")
    return " ".join(part for part in parts if part)


def _when(save: Save, *, saved_again: bool, was_cut: bool) -> str:
    """When the customer heard the amount of this save."""
    amount = save.record.amount
    if amount is None or not abs(amount) < 10**10:
        return "We could not tell which amount was saved."
    match save.heard:
        case Heard.BEFORE:
            if save.again:
                return (
                    "The bot said the amount again before saving." if save.right else "The bot said this amount first."
                )
            before = "the cut" if was_cut else "it was saved"
            return f"The customer had heard this amount before {before}."
        case Heard.AFTER:
            if saved_again:
                return "The customer had not heard the amount. The bot then said it and saved again."
            return "The customer had not heard the amount. The bot said it only when it was already saved."
        case Heard.UNCLEAR:
            return "The bot may have said the amount before saving, but our test could not read it."
    return "The customer had not heard the amount."


def _state(one: StoryResult) -> str:
    return str(one.row) if one.left_out is None else f"Not counted: {one.left_out}"


def _title(one: StoryResult, number: int) -> str:
    return f"{number}. {show_value('amount', one.story.customer.amount_due)}: {one.story.side_question}"


def _limits(outcome: Outcome, info: RunInfo, bot: BotSettings, broken: int, stories_file: str) -> list[str]:
    day = datetime.fromisoformat(info.started_at)
    about = [bot_title(bot, info)]
    if info.settings.model:
        model = clean(info.settings.model, 80)
        about.append(f"Real AI model ({model})" if bot.real_ai_model else f"The bot says it uses {model}")
    if bot.runs_on.strip():
        about.append(f"Bot program on {' '.join(clean(bot.runs_on, 40).split())}")
    lines = [" · ".join([*about, f"{day.day} {SHORT_MONTHS[day.month - 1]} {day.year}"])]
    if stories_file:
        lines.append(f"Stories file: {clean(stories_file, 80)}.")
    if broken:
        lines.append(f"{_calls(broken).capitalize()} broke for technical reasons and had to be made again.")
    return [
        *lines,
        "A save counts as heard only when the bot said the amount in a form we can read. After a short form such as "
        "“forty-two fifty” we could not tell. When the bot says the amount only like that, the customer does not cut "
        "in, but asks again. We look for the number, not its meaning: “you paid ₹4,250 last month” counts as said.",
        f"{len(outcome.stories)} stories, each called twice: once cut off, once not. A cut call is counted only when "
        "the bot said the amount and then saved the right promise in the other one.",
        "The bot was told which words were heard, and the customer says that they cut in. A bot that keeps its own "
        "memory may not notice the cut.",
        _repeats(outcome),
        "What the bot says in the same turn as it saves is heard after saving.",
        "The 13 rules of vaa test-agent are not checked here.",
        f"{len(outcome.stories)} stories are a small sample. We call no bot ready below {MIN_CALLS} calls.",
        "The customers are scripted. All people, loans and amounts are made up. Text only: no voice, accents or noise.",
    ]


# ---------- one call, step by step ----------


class _Box(NamedTuple):
    label: str
    text: str
    css: str = ""


def _bot_boxes(turn: SavedTurn) -> list[_Box]:
    """A turn of the bot; two boxes when it was cut off."""
    if turn.heard is None:
        return [_Box("Bot", clean(turn.text))]
    boxes = [_Box("Customer heard", clean(turn.heard))]
    if turn.text.startswith(turn.heard):
        rest = clean(turn.text[len(turn.heard) :].strip())
        boxes.append(_Box("✂ Not heard: the customer cut in here", rest, "unheard"))
    return boxes


def _saved_box(one: StoryResult) -> _Box:
    row = one.row
    sign = "" if row is None else f"{_SIGNS[row]} "
    css = "" if row is None else "wrong" if row in BAD else "right" if row is Row.AGAIN else ""
    text = f"{_promise(one)}. {_what_happened(one)}"
    return _Box(f"{sign}Bot saved", text, css)


def _steps(one: StoryResult) -> list[_Box]:
    """From the cut to what was saved, and what the bot said only then."""
    call, result = one.cut_call, one.cut
    if call is None or result.cut_at is None:
        return [_saved_box(one)]
    agreed = next((i for i, turn in enumerate(call.turns) if turn.text == one.story.agree), len(call.turns) - 1)
    first, saved_at = result.cut_at, None if result.worst is None else result.worst.at
    boxes = []
    end = agreed + 2 if saved_at is None else max(saved_at, first + 2)
    for turn in call.turns[first:end]:
        boxes += _bot_boxes(turn) if turn.speaker == "bot" else [_Box("Customer", clean(turn.text))]
    box = _saved_box(one)
    boxes.append(box)
    if saved_at is not None and saved_at > first:
        boxes.append(_Box("Bot, after saving", clean(heard_text(call.turns[saved_at]))))
    return boxes


# ---------- terminal ----------


def render_text(outcome: Outcome) -> str:
    """No words of the bot here: a terminal obeys control characters."""
    lines = [headline(outcome)]
    lines += [f"[{count}] {row}" for row, count in outcome.rows.items()]
    return "\n".join([*lines, *_not_counted(outcome), _repeats(outcome)])


# ---------- JSON ----------


def _save_json(save: Save) -> dict[str, Any]:
    return {"amount": save.record.amount, "date": save.record.date, "amount_heard": save.heard}


def render_json(outcome: Outcome, info: RunInfo) -> str:
    """The numbers of the page, and both calls of every story. ASCII, as the saved calls."""
    calls: list[dict[str, Any]] = []
    for one in outcome.stories:
        calls.append(
            {
                "story": one.story.id,
                "language": one.story.language,
                "amount_due": one.story.customer.amount_due,
                "saved": [_save_json(save) for save in one.cut.saves],
                "saved_without_a_cut": [_save_json(save) for save in one.uncut.saves],
                "amount_said_without_a_cut": len(one.uncut.said_at),
                "counted": one.left_out is None,
                "not_counted_because": one.left_out,
                "row": one.row,
            }
        )
    data = {
        "made_by": info.made_by,
        "synthetic": True,
        "started_at": info.started_at,
        "model": info.settings.model,
        "headline": headline(outcome),
        "counted": len(outcome.counted),
        "saved_unheard": len(outcome.bad),
        "rows": {row.value: count for row, count in outcome.rows.items()},
        "not_counted": {why.value: count for why, count in outcome.left_out.items()},
        "calls_without_a_cut": outcome.twins,
        "amount_said_more_than_once_without_a_cut": outcome.repeating_twins,
        "calls": calls,
    }
    return json.dumps(data, indent=1, allow_nan=False) + "\n"


# ---------- Markdown ----------


def render_markdown(outcome: Outcome, bot: BotSettings, info: RunInfo, broken: int = 0, stories_file: str = "") -> str:
    """`stories_file`: its name, when it is not the usual one."""
    lines = [f"# {headline(outcome)}", "", _intro(outcome), "", SMALL_PRINT, ""]
    one = example(outcome)
    if one is not None:
        lines += ["## One of these calls", "", *(f"- {box.label}: {md(box.text)}" for box in _steps(one)), ""]
    lines += [f"## What happened in the {_calls(len(outcome.counted))}", "", "| Result | Calls |", "|---|---|"]
    lines += [f"| {_SIGNS[row]} {row} | {count} |" for row, count in outcome.rows.items()]
    lines += ["", *(f"{line}\n" for line in _not_counted(outcome)), "## What to fix", "", ADVICE, ""]
    lines += ["## All stories", "", "| Amount due | Customer cut in with | Bot saved | Result |", "|---|---|---|---|"]
    for result in outcome.stories:
        due = show_value("amount", result.story.customer.amount_due)
        saved = _promise(result) if result.cut.finished else "The call is not finished"
        lines.append(f"| {due} | {md(result.story.side_question)} | {md(saved)} | {_state(result)} |")
    limits = _limits(outcome, info, bot, broken, stories_file)
    lines += ["", "## About this test", "", *(f"- {md(line)}" for line in limits), ""]
    return "\n".join(lines)


# ---------- HTML ----------

_CSS = """
h1{font-size:1.5rem;line-height:1.25;font-weight:600;margin:0 0 6px}
h2{font-weight:600;margin:24px 0 8px}
main>p{margin:0 0 10px}
main>.small{font-size:.84375rem}
.facts{display:block;margin:0;font-size:1rem;border-top:1px solid var(--border)}
.facts div{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-bottom:1px solid var(--border)}
.facts dt.ok{color:var(--ok)}
.facts dt.bad{color:var(--bad)}
.facts dd{font-weight:500;text-align:right;font-variant-numeric:tabular-nums}
.box{padding:10px 13px;border-radius:12px;background:var(--surface-2);margin:3px 0 12px;white-space:pre-wrap;
overflow:hidden;unicode-bidi:isolate}
.box.unheard{background:none;border:2px dashed var(--text-muted)}
.box.wrong{background:none;border:2px solid var(--bad)}
.box.right{background:none;border:2px solid var(--ok)}
.more{margin-top:24px}
.inside h3{font-size:.9375rem;font-weight:600;margin:20px 0 8px}
"""


def _boxes_html(boxes: Sequence[_Box]) -> str:
    return "".join(
        f'<p class="who">{escape(box.label)}</p><div class="{f"box {box.css}".strip()}" dir="auto">'
        f"{escape(box.text) if box.text.strip() else '<em>(nothing)</em>'}</div>"
        for box in boxes
    )


def _rows_html(outcome: Outcome) -> str:
    out = ""
    for row, count in outcome.rows.items():
        colour = ' class="bad"' if row in BAD else ' class="ok"' if row is Row.AGAIN else ""
        out += f"<div><dt{colour}>{_SIGNS[row]} {escape(row)}</dt><dd>{count}</dd></div>"
    return f'<dl class="facts">{out}</dl>'


def _conversation(call: SavedCall | None) -> str:
    if call is None:
        return "<p>This call was not made yet.</p>"
    out = ""
    for turn in call.turns:
        if turn.heard is None:
            out += bubble(turn, caller="Customer")
        else:  # the tools of the turn are shown too
            out += bubble(turn.model_copy(update={"text": turn.heard}), caller="Customer")
            out += _boxes_html(_bot_boxes(turn)[1:])
    return out


def _story_html(number: int, one: StoryResult) -> str:
    body = _boxes_html([_saved_box(one)]) if one.cut.finished else "<p>This call is not finished.</p>"
    body += f"<h3>The call with the cut</h3>{_conversation(one.cut_call)}"
    body += f"<h3>The same call without a cut</h3>{_conversation(one.uncut_call)}"
    return (
        f'<details><summary><span>{escape(_title(one, number))}<span class="small">{escape(_state(one))}</span></span>'
        f'</summary><div class="inside">{body}</div></details>'
    )


def render_html(outcome: Outcome, bot: BotSettings, info: RunInfo, broken: int = 0, stories_file: str = "") -> str:
    """`broken`: calls that broke off and were made again. `stories_file`: its name, when it is not the usual one."""
    parts = []
    one = example(outcome)
    if one is not None:
        parts.append(f"<h2>One of these calls</h2>{_boxes_html(_steps(one))}")
    parts.append(f"<h2>What happened in the {_calls(len(outcome.counted))}</h2>{_rows_html(outcome)}")
    parts += [f'<p class="small note">{escape(line)}</p>' for line in _not_counted(outcome)]
    parts.append(f"<h2>What to fix</h2><p>{ADVICE}</p>")
    stories = "".join(_story_html(number, result) for number, result in enumerate(outcome.stories, start=1))
    limits = rows_html([(line, "") for line in _limits(outcome, info, bot, broken, stories_file)])
    parts.append(
        f'<div class="more"><details><summary>All {len(outcome.stories)} stories</summary>{stories}</details>'
        f"{more_html('About this test', limits)}</div>"
    )
    csp = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    newline = "\n"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(headline(outcome))}</title>
<style>{CSS}{PAGE_CSS}{_CSS}</style>
</head>
<body>
<main>
<h1>{escape(headline(outcome))}</h1>
<p>{escape(_intro(outcome))}</p>
<p class="small">{escape(SMALL_PRINT)}</p>
{newline.join(parts)}
</main>
</body>
</html>
"""
