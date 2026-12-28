"""Show a check-agent result: plain text for the terminal and one self-contained HTML page (no scripts)."""

from __future__ import annotations

from datetime import datetime
from html import escape

from vaa.adapter.conformance import Result, Row, State, format_elapsed, format_limit

SCOPE_NOTE = "This only checks that we can talk to your bot. It does not check how good or safe its answers are."
WORDS = {State.PASS: "Pass", State.FIX: "Fix", State.NOT_CHECKED: "Not checked"}


def verdict(result: Result) -> str:
    text = "Ready to test" if result.ready else "Not ready yet"
    text += f" · {result.passed} of {len(result.rows)} checks passed"
    return f"{text} · {result.not_checked} not checked" if result.not_checked else text


def _facts(result: Result, checked_at: datetime) -> list[tuple[str, str]]:
    when = f"{checked_at:%Y-%m-%d %H:%M}"
    if checked_at.tzinfo is not None:
        when += f" UTC{checked_at:%:z}"
    return [
        ("Tested address", result.address),
        ("Date and time", when),
        ("Time limit per reply", format_limit(result.limit)),
        ("Slowest reply", "No reply arrived" if result.slowest is None else format_elapsed(result.slowest)),
    ]


def render_text(result: Result) -> str:
    lines = [verdict(result), SCOPE_NOTE, ""]
    for row in result.rows:
        lines.append(f"[{WORDS[row.state]}] {row.title}: {row.detail}")
        lines += [f"    How to fix: {how}" for how in row.how_to_fix]
    return "\n".join(lines)


# Colour tokens copied from web/src/ui/tokens.css (a unit test keeps them equal).
_LIGHT = (
    "--bg:#f6f8f7;--surface:#ffffff;--surface-2:#eef2f1;--border:rgba(15,20,24,.10);"
    "--text:#0f1418;--text-muted:#4a5a63;--ok:#17754a;--bad:#b42318;"
)
_DARK = (
    "--bg:#0f1418;--surface:#151c21;--surface-2:#1b242a;--border:rgba(255,255,255,.08);"
    "--text:#e6edf0;--text-muted:#9aa8b1;--ok:#5fd39a;--bad:#ff8a80;"
)
_CSS = f"""
:root{{{_LIGHT}color-scheme:light dark}}
@media (prefers-color-scheme:dark){{:root{{{_DARK}}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--text);line-height:1.55;overflow-wrap:anywhere;
font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:720px;margin:0 auto;padding:32px 16px}}
h1,h2,p,ul,dl,dd{{margin:0;padding:0}}
h1{{font-size:1.5rem;line-height:1.25}}
h2{{font-size:1rem;line-height:1.4}}
.muted{{color:var(--text-muted)}}
.note{{margin-top:8px}}
.ok{{color:var(--ok)}}
.bad{{color:var(--bad)}}
dl{{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 16px;margin-top:24px;font-size:.875rem}}
ul{{list-style:none;margin-top:24px;background:var(--surface);border:1px solid var(--border);border-radius:12px}}
li{{padding:16px}}
li+li{{border-top:1px solid var(--border)}}
.head{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px}}
.state{{display:inline-flex;align-items:center;gap:6px;font-size:.875rem;font-weight:600;white-space:nowrap}}
svg{{width:16px;height:16px;flex:none}}
.detail{{margin-top:4px}}
.fix{{margin-top:8px;padding:8px 12px;border-radius:8px;background:var(--surface-2)}}
"""
_ICONS = {
    State.PASS: ("ok", "M3 9.5l4 4 8-9"),
    State.FIX: ("bad", "M4 4l10 10M14 4L4 14"),
    State.NOT_CHECKED: ("muted", "M4 9h10"),
}


def _row_html(row: Row) -> str:
    css, path = _ICONS[row.state]
    icon = (
        '<svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
        f'aria-hidden="true"><path d="{path}"/></svg>'
    )
    fixes = "".join(f'<p class="fix"><strong>How to fix:</strong> {escape(how)}</p>' for how in row.how_to_fix)
    return (
        f'<li><div class="head"><h2>{escape(row.title)}</h2>'
        f'<span class="state {css}">{icon}{WORDS[row.state]}</span></div>'
        f'<p class="detail muted">{escape(row.detail)}</p>{fixes}</li>'
    )


def render_html(result: Result, checked_at: datetime) -> str:
    facts = "".join(f'<dt class="muted">{escape(k)}</dt><dd>{escape(v)}</dd>' for k, v in _facts(result, checked_at))
    rows = "\n".join(_row_html(row) for row in result.rows)
    csp = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Bot check: {verdict(result)}</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<h1 class="{"ok" if result.ready else "bad"}">{verdict(result)}</h1>
<p class="note muted">{SCOPE_NOTE}</p>
<dl>{facts}</dl>
<ul>
{rows}
</ul>
</main>
</body>
</html>
"""
