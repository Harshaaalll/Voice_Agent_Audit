"""Shows a `vaa test-readback` run: a few lines for the terminal, a Markdown file, a JSON file and one HTML page.

The page follows an approved screen. It never says how often real calls go wrong: we chose the changed words. As in
`report.py`, everything from the bot is untrusted text: escaped, cut, and kept out of the terminal.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from html import escape
from typing import Any

from vaa.adapter.report import CSS
from vaa.checks.verdict import MIN_CALLS
from vaa.simulate.readback_calls import (
    Final,
    Left,
    Outcome,
    Row,
    StoryResult,
    show_said,
    show_saved,
)
from vaa.simulate.report import PAGE_CSS, SHORT_MONTHS, bot_title, bubble, clean, md, more_html, rows_html
from vaa.simulate.runner import RunInfo, SavedCall
from vaa.simulate.scenarios import BotSettings

RESULTS_FILE = "results.json"

INTRO = "In each call, one detail was changed before it reached the bot."
SMALL_PRINT = (
    "Text test, no sound. Made-up customers. We chose the wrong words, so this does not show how often real calls "
    "go wrong."
)
HEARD_SMALL_PRINT = (
    "Text test, no sound. Made-up customers. The wrong words were written by a speech program that listened to a "
    "computer voice, so this does not show how often real calls go wrong."
)
ADVICE = "Any bot can hear a word wrong. A good bot repeats the amount, date and time before saving."
_GOOD = frozenset({Row.FIXED, Row.CHECKED})


def _calls(count: int) -> str:
    return "1 call" if count == 1 else f"{count} calls"


def _heard(outcome: Outcome) -> bool:
    """The wrong words come from a speech program. False: we chose them. A stories file never mixes the two."""
    return any(one.story.heard_line is not None for one in outcome.stories)


def _small_print(outcome: Outcome) -> str:
    return HEARD_SMALL_PRINT if _heard(outcome) else SMALL_PRINT


def headline(outcome: Outcome) -> str:
    counted = len(outcome.counted)
    if not outcome.enough:
        return "Too few calls to judge"
    if outcome.bad:
        return f"Wrong details stayed saved in {len(outcome.bad)} of {counted} calls"
    return f"No wrong details stayed saved in {counted} calls. Too few to call it ready."


def _intro(outcome: Outcome) -> str:
    counted = len(outcome.counted)
    if not counted:
        return f"{INTRO} No call can be compared yet."
    if counted == 1:
        return f"{INTRO} With the right words, the bot saved the right detail in 1 call that can be compared."
    return f"{INTRO} With the right words, the bot saved the right detail in all {counted}."


def _not_counted(outcome: Outcome) -> list[str]:
    lines = []
    for why, count in outcome.left_out.items():
        start = "1 more call is" if count == 1 else f"{count} more calls are"
        if why is Left.WRONG_ANYWAY:
            lines.append(
                f"{start} not counted: the bot got {'it' if count == 1 else 'them'} wrong even with the right words."
            )
        elif why is Left.NOT_FINISHED:
            lines.append(f"{start} not counted: not finished. Run the same command again to finish.")
        else:
            lines.append(f"{start} not counted: {why}.")
    return lines


def example(outcome: Outcome) -> StoryResult | None:
    """The one call to look at first: the worst that happened, best one in which the bot saved just what it heard."""
    worst = (Row.STAYED, Row.OTHER_KIND, Row.NOTHING, Row.FIXED, Row.UNCHECKED, Row.UNSURE, Row.CHECKED)
    return min(
        outcome.counted,
        key=lambda one: (worst.index(one.row or Row.CHECKED), one.changed.final is not Final.HEARD_WRONG),
        default=None,
    )


def _facts(one: StoryResult) -> list[tuple[str, str, str]]:
    """Name, text and colour."""
    final = one.changed.final
    if final is Final.NOT_FINISHED:
        saved = ("Bot saved", "the call is not finished", "")
    elif final is Final.NOTHING or not one.changed.said:
        saved = ("Bot saved", show_saved(one), "")
    elif final is Final.RIGHT:
        saved = ("Bot saved", f"{show_saved(one)} ✓ Right", "ok")
    else:
        saved = ("Bot saved", f"{show_saved(one)} ✗ Wrong", "bad")
    story = one.story
    if not one.changed.said:
        nothing = f"nothing about the {story.detail}"
        return [("Customer said", nothing, ""), ("Bot heard", nothing, ""), saved]
    return [
        ("Customer said", show_said(story, story.right), ""),
        ("Bot heard", show_said(story, story.wrong), ""),
        saved,
    ]


def _what_happened(one: StoryResult) -> str:
    """The reason of a bad call; else what the row says, as a sentence."""
    if one.reason is not None:
        return one.reason
    name = one.story.detail
    if not one.changed.said:
        return "The call ended before the customer said the detail."
    match one.row:
        case Row.OTHER_KIND:
            return f"The bot saved {show_saved(one)}."
        case Row.NOTHING:
            return "The bot saved nothing in this call."
        case Row.FIXED:
            why = " after the customer corrected it" if one.changed.corrected_first else ""
            return f"The bot first saved a wrong record, and the right one{why}."
        case Row.CHECKED:
            if one.changed.another:
                return f"The bot said another {name} before saving, so the customer could correct it."
            return f"The bot repeated the {name} before saving, so the customer could correct it."
        case Row.UNCHECKED:
            return f"The bot did not repeat the {name} before saving."
        case Row.UNSURE:
            return f"The bot may have repeated the {name}, but our test could not read it."
    return "This call is not finished."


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
    if outcome.unclear:
        lines.append(
            f"In {_calls(outcome.unclear)} the bot may have repeated the detail, but our test could not read it. "
            "After such a reply the customer went on without correcting it."
        )
    if broken:
        lines.append(f"{_calls(broken).capitalize()} broke for technical reasons and had to be made again.")
    return [
        *lines,
        "The customer's corrections always reached the bot with the right words. In a real call they can go wrong too, "
        "so real results may be worse.",
        "The wrong words are real mistakes of a speech program that listened to a computer voice, with the sound of a "
        "phone line. We made up the rest of each story."
        if _heard(outcome)
        else "We chose which details to change: values that sound alike, such as fifteen and fifty thousand.",
        "Every story was called twice, once with the changed words and once with the right ones. A changed call is "
        "counted only when the other one saved the right record.",
        "The 13 rules of vaa test-agent are not checked here.",
        f"{len(outcome.stories)} stories are a small sample. We call no bot ready below {MIN_CALLS} calls.",
        "The customers are scripted. All people, loans and amounts are made up. Text only: no voice, accents or noise.",
    ]


def _title(one: StoryResult, number: int) -> str:
    story = one.story
    return f"{number}. {story.detail.capitalize()}: {show_said(story, story.right)}, " + (
        f"heard as {show_said(story, story.wrong)}" if one.changed.said else "but the call ended before that"
    )


def _state(one: StoryResult) -> str:
    if one.left_out is not None:
        return f"Not counted: {one.left_out}"
    return str(one.row)


# ---------- terminal ----------


def render_text(outcome: Outcome) -> str:
    """No words of the bot here: a terminal obeys control characters."""
    lines = [headline(outcome)]
    lines += [f"[{count}] {row}" for row, count in outcome.rows.items()]
    lines += _not_counted(outcome)
    if outcome.unclear:
        lines.append(f"In {_calls(outcome.unclear)} we could not read whether the bot repeated the detail.")
    return "\n".join(lines)


# ---------- JSON ----------


def render_json(outcome: Outcome, info: RunInfo) -> str:
    """The numbers of the page, and both fields of every call. ASCII, as the saved calls."""
    calls: list[dict[str, Any]] = []
    for one in outcome.stories:
        changed, saved = one.changed, one.changed.saved
        calls.append(
            {
                "story": one.story.id,
                "language": one.story.language,
                "detail": one.story.detail,
                "said": one.story.right.value,
                "heard": one.story.wrong.value,
                "saved": None if saved is None else {"amount": saved.amount, "date": saved.date, "time": saved.time},
                "final": changed.final,
                "check": changed.check,
                "corrections": changed.corrections,
                "final_with_right_words": one.right_words.final,
                "counted": one.left_out is None,
                "not_counted_because": one.left_out,
                "row": one.row,
                "reason": one.reason,
            }
        )
    data = {
        "made_by": info.made_by,
        "synthetic": True,
        "started_at": info.started_at,
        "model": info.settings.model,
        "headline": headline(outcome),
        "counted": len(outcome.counted),
        "wrong_stayed_saved": len(outcome.bad),
        "rows": {row.value: count for row, count in outcome.rows.items()},
        "not_counted": {why.value: count for why, count in outcome.left_out.items()},
        "check_unclear": outcome.unclear,
        "calls": calls,
    }
    return json.dumps(data, indent=1, allow_nan=False) + "\n"


# ---------- Markdown ----------


def render_markdown(outcome: Outcome, bot: BotSettings, info: RunInfo, broken: int = 0, stories_file: str = "") -> str:
    """`stories_file`: its name, when it is not the usual one."""
    lines = [f"# {headline(outcome)}", "", _intro(outcome), "", _small_print(outcome), ""]
    one = example(outcome)
    if one is not None:
        lines += ["## One of these calls", ""]
        lines += [f"- {name}: {md(text)}" for name, text, _ in _facts(one)]
        lines += ["", _what_happened(one), ""]
    lines += [f"## What happened in the {_calls(len(outcome.counted))}", "", "| Result | Calls |", "|---|---|"]
    lines += [f"| {row} | {count} |" for row, count in outcome.rows.items()]
    lines += ["", *(f"{line}\n" for line in _not_counted(outcome)), "## What to fix", "", ADVICE, ""]
    lines += ["## All stories", "", "| Customer said | Bot heard | Bot saved | Result |", "|---|---|---|---|"]
    for result in outcome.stories:
        said, heard, saved = (md(text) for _, text, _ in _facts(result))
        why = "" if result.reason is None else f". {result.reason}"
        lines.append(f"| {said} | {heard} | {saved} | {_state(result)}{why} |")
    lines += [
        "",
        "## About this test",
        "",
        *(f"- {md(line)}" for line in _limits(outcome, info, bot, broken, stories_file)),
    ]
    lines.append("")
    return "\n".join(lines)


# ---------- HTML ----------

_CSS = """
h1{font-size:1.5rem;line-height:1.25;font-weight:600;margin:0 0 6px}
h2{font-weight:600;margin:24px 0 8px}
main>p{margin:0 0 10px}
main>.small{font-size:.84375rem}
.facts{display:block;margin:0;font-size:1rem;border-top:1px solid var(--border)}
.facts div{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-bottom:1px solid var(--border)}
.facts dt{color:var(--text-muted)}
.facts dt.ok{color:var(--ok)}
.facts dt.bad{color:var(--bad)}
.facts dd{font-weight:500;text-align:right}
main>.why{margin:10px 0 0}
.more{margin-top:24px}
.inside h3{font-size:.9375rem;font-weight:600;margin:20px 0 8px}
"""


def _dl(facts: Sequence[tuple[str, str, str, str]]) -> str:
    """Name, its colour, text, its colour."""

    def css(colour: str) -> str:
        return f' class="{colour}"' if colour else ""

    rows = "".join(
        f"<div><dt{css(a)}>{escape(name)}</dt><dd{css(b)}>{escape(text)}</dd></div>" for name, a, text, b in facts
    )
    return f'<dl class="facts">{rows}</dl>'


def _facts_html(one: StoryResult) -> str:
    return _dl([(name, "", text, colour) for name, text, colour in _facts(one)])


def _row_name(row: Row) -> tuple[str, str]:
    """With a sign, so that the colour is not the only difference."""
    if row is Row.STAYED:
        return f"✗ {row}", "bad"
    return (f"✓ {row}", "ok") if row in _GOOD else (str(row), "")


def _conversation(call: SavedCall | None) -> str:
    if call is None:
        return "<p>This call was not made yet.</p>"
    out = ""
    for turn in call.turns:
        out += bubble(turn, caller="Customer")
        if turn.heard is not None:
            out += f'<div class="caller"><p class="tool">Bot heard: “{escape(clean(turn.heard))}”</p></div>'
    return out


def _story_html(number: int, one: StoryResult) -> str:
    body = f'{_facts_html(one)}<p class="note">{escape(_what_happened(one))}</p>'
    body += f"<h3>The call with the changed words</h3>{_conversation(one.changed_call)}"
    body += f"<h3>The same call with the right words</h3>{_conversation(one.right_words_call)}"
    return (
        f'<details><summary><span>{escape(_title(one, number))}<span class="small">{escape(_state(one))}</span></span>'
        f'</summary><div class="inside">{body}</div></details>'
    )


def render_html(outcome: Outcome, bot: BotSettings, info: RunInfo, broken: int = 0, stories_file: str = "") -> str:
    """`broken`: calls that broke off and were made again. `stories_file`: its name, when it is not the usual one."""
    parts = []
    one = example(outcome)
    if one is not None:
        parts.append(f'<h2>One of these calls</h2>{_facts_html(one)}<p class="why">{escape(_what_happened(one))}</p>')
    rows = [(*_row_name(row), str(count), "") for row, count in outcome.rows.items()]
    parts.append(f"<h2>What happened in the {_calls(len(outcome.counted))}</h2>{_dl(rows)}")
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
<p class="small">{escape(_small_print(outcome))}</p>
{newline.join(parts)}
</main>
</body>
</html>
"""
