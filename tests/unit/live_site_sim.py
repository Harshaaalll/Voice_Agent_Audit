"""A made-up copy of the website in memory, with planted faults, for the tests of scripts/check_live_site.py.

SYNTHETIC: no real site is asked. `make_cases` draws site states from a fixed seed. What the check must say follows from
the planted faults and is written down here when they are drawn; it is never taken from the check itself.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from html import escape
from http.client import IncompleteRead

from scripts.check_live_site import PRIVACY, ROUTES, SITE, UNKNOWN, Answer, Page

HEADERS = {
    "content-security-policy": "default-src 'none'; script-src 'self' 'sha256-TEST='",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
}
JS, CSS = "/assets/index-T3st.js", "/assets/index-T3st.css"
LABEL_JS, LABEL_CSS, RULES_JS = "/assets/LabelPage-T3st.js", "/assets/LabelPage-T3st.css", "/assets/Rules-T3st.js"
LAZY = (LABEL_JS, LABEL_CSS, RULES_JS)
"""Files only the main script names, in the two ways the real build writes them."""
CUT = IncompleteRead(b"TEST", 9)
HTTP = SITE.replace("https", "http") + "/"
PAGES = {page.path: page for page in (*ROUTES, PRIVACY, UNKNOWN)}
FILES = {
    JS: (
        "text/javascript; charset=utf-8",
        'd=["assets/Rules-T3st.js","assets/LabelPage-T3st.js","assets/LabelPage-T3st.css"];import(`./Rules-T3st.js`)',
    ),
    CSS: ("text/css; charset=utf-8", "b{color:red}"),
    LABEL_JS: ("application/javascript; charset=utf-8", "export{l as default}"),
    LABEL_CSS: ("text/css; charset=utf-8", "i{color:red}"),
    RULES_JS: ("text/javascript; charset=utf-8", "export{r as Rules}"),
    "/robots.txt": ("text/plain; charset=utf-8", f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n"),
    "/sitemap.xml": (
        "application/xml",
        "<urlset>"
        + "".join(f"<url><loc>{SITE}{p.path}</loc></url>" for p in (*ROUTES, PRIVACY) if p.path != "/label")
        + "</urlset>",
    ),
    "/llms.txt": ("text/plain; charset=utf-8", "# Voice Agent Audit\n\n> TEST\n"),
}
TARGETS = [*PAGES, *FILES]
CLOSED = [
    "User-agent: *\nDisallow: /\n",
    "User-agent: *\nDisallow:/\n",
    "user-agent:*\nDISALLOW: /*\n",
    "User-agent: OneBot\nUser-agent: *\nCrawl-delay: 1\n\nDisallow: / # all\n",
    "User-agent: OneBot\nDisallow:\n\nUSER-AGENT: *\ndisallow : /\n",
]
OPEN = [
    "User-agent: OneBot\nDisallow: /\n\n",
    "User-agent: *\nDisallow:\n\nUser-agent: OneBot\nDisallow: /*\n\n",
    "User-agent: *\nDisallow: /private\n# Disallow: /\n\n",
]


def html(page: Page, **change: str | None) -> str:
    title = change.get("title", escape(page.title))
    canonical = change.get("canonical", page.canonical)
    robots = change.get("robots", "noindex" if page.noindex else None)
    both = f'<script type="module" crossorigin src="{JS}"></script><link rel="stylesheet" href="{CSS}">'
    files = change.get("files", both if page in ROUTES else "")
    return (
        "<!doctype html><html><head>"
        + (f"<title>{title}</title>" if title is not None else "")
        + (f'<link rel="canonical" href="{canonical}" />' if canonical else "")
        + (f'<meta name="robots" content="{robots}" />' if robots else "")
        + (files or "")
        + "</head><body><svg><path/></svg></body></html>"
    )


def good(target: str) -> Answer:
    if target == HTTP:
        return Answer(308, {"location": SITE + "/"})
    if target in PAGES:
        page = PAGES[target]
        return Answer(page.status, {**HEADERS, "content-type": "text/html; charset=utf-8"}, html(page))
    content_type, body = FILES[target]
    return Answer(200, {**HEADERS, "content-type": content_type}, body)


@dataclass
class Case:
    faults: list[str] = field(default_factory=list)
    """In words. The case is distinct when this list is."""
    answers: dict[str, list[tuple[Answer | Exception | None, float]]] = field(default_factory=dict)
    """What a target answers, one entry per try (the last one stays), with the seconds it takes.
    None: no answer; an exception: that one."""
    problems: set[tuple[str, str]] = field(default_factory=set)
    slow: set[str] = field(default_factory=set)


class Site:
    """The fetcher and the clock of one case."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.now = 1000.0
        self.asked: list[str] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def fetch(self, url: str, seconds: float) -> Answer:
        target = url if url == HTTP else url.removeprefix(SITE)
        tries = self.case.answers.get(target) or [(good(target), 0.1)]
        answer, takes = tries[min(self.asked.count(target), len(tries) - 1)]
        self.asked.append(target)
        self.now += min(takes, seconds)
        if takes > seconds:
            raise TimeoutError("TEST too slow")
        if answer is None:
            raise ConnectionResetError("TEST no answer")
        if isinstance(answer, Exception):
            raise answer
        return answer


def _bad_headers(rng: random.Random, headers: dict[str, str]) -> tuple[str, dict[str, str], str]:
    name = rng.choice(list(HEADERS))
    how = rng.choice(["missing", "loose", "empty", "twice"])
    out = dict(headers)
    if how == "missing":
        del out[name]
    else:
        out[name] = {"loose": f"{out[name]} 'unsafe-inline'", "empty": "", "twice": f"{out[name]}, {out[name]}"}[how]
    return name, out, how


def _plant(rng: random.Random, case: Case, target: str) -> None:
    """One fault on one address, and what it must lead to."""
    ok = good(target)
    say = lambda text: case.faults.append(f"{target}: {text}")  # noqa: E731
    headers = dict(ok.headers)
    general = ["status", "redirect", "5xx", "network", "cut", "slow"]
    if target == HTTP:
        kind = rng.choice(["5xx", "network", "slow", "stays on http", "elsewhere"])
    elif target in PAGES:
        kind = rng.choice([*general, "header", "type", "title", "robots", "canonical", "files", "html", "fine"])
    else:
        kind = rng.choice([*general, "header", "type", "content"])
        if target == "/robots.txt" and rng.random() < 0.3:
            kind = "fine"
    if (kind == "files" and PAGES[target] not in ROUTES) or (kind == "canonical" and target == UNKNOWN.path):
        kind = "title"

    if kind in ("5xx", "network", "cut"):
        times = rng.choice([1, 2, 3])
        status = rng.choice([500, 502, 503, 504])
        takes = rng.choice([0.2, 9.0, 10.5]) if kind == "network" else 0.2
        bad: Answer | Exception | None = {"network": None, "cut": CUT, "5xx": Answer(status, {}, "TEST broken")}[kind]
        case.answers[target] = [*[(bad, takes)] * times, (ok, 0.1)]
        say(f"{ {'network': f'no answer in {takes} s', 'cut': 'cut off', '5xx': status}[kind] }, {times} times")
        if times == 3:
            wrong = "no answer" if kind != "5xx" else "https" if target == HTTP else "status"
            case.problems.add((wrong, target))
        return
    if kind == "slow":
        takes = round(rng.uniform(0.2, 9.9), 1)
        case.answers[target] = [(ok, takes)]
        say(f"takes {takes} s")
        if takes > 3:
            case.slow.add(target)
        return

    if kind == "fine":
        number = rng.randrange(3)
        if target == "/robots.txt":
            body = OPEN[number] + f"Sitemap: {SITE}/sitemap.xml\n"
        else:
            page = PAGES[target]
            body = [
                ok.body.replace("<svg>", "<svg><title>TEST drawing</title>"),
                ok.body.replace("<head>", "<head><svg><g><title>TEST</title></g><title>TEST</title></svg>"),
                html(page, robots="NoIndex, NoFollow" if page.noindex else "all, max-image-preview: none"),
            ][number]
        case.answers[target] = [(Answer(ok.status, headers, body), 0.1)]
        say(f"other but fine {number}")
        return

    new = ok
    wrong = kind
    if kind == "stays on http":
        new, wrong = Answer(200, {}, "TEST"), "https"
    elif kind == "elsewhere":
        status, to = rng.choice([301, 308]), rng.choice([HTTP, "https://other.example/", SITE + "/login"])
        new, wrong = Answer(status, {"location": to}), "https"
        kind = f"{status} to {to}"
    elif kind == "status":
        status = rng.choice([200, 401, 403, 410, 429] if target == UNKNOWN.path else [204, 401, 403, 404, 410, 429])
        new = Answer(status, headers, ok.body)
        kind = f"answers {status}"
    elif kind == "redirect":
        status, to = rng.choice([301, 302, 307, 308]), rng.choice([target, target + "/", "/", "https://other.example/"])
        new, wrong = Answer(status, {**headers, "location": to}), "status"
        kind = f"{status} to {to}"
    elif kind == "header":
        name, headers, how = _bad_headers(rng, headers)
        new, wrong = Answer(ok.status, headers, ok.body), f"header {name}"
        kind = f"{name} {how}"
    elif kind == "type":
        given = rng.choice(["application/octet-stream", "text/html" if target in FILES else "text/plain", ""])
        headers["content-type"] = given
        new = Answer(ok.status, headers, html(ROUTES[0]))
        kind = f"sent as {given!r}"
    elif kind == "content":
        bodies = {
            JS: ["", "<!doctype html><p>TEST", "console.log(1)", ok.body.replace("LabelPage", "Label")],
            LABEL_JS: ["", "<!doctype html><p>TEST"],
            LABEL_CSS: ["", "<!doctype html><p>TEST"],
            RULES_JS: [" \n", "<!doctype html><p>TEST"],
            CSS: ["", "\n<!doctype html><p>TEST"],
            "/robots.txt": ["", "User-agent: *\nAllow: /\n", *(rules + ok.body for rules in CLOSED)],
            "/sitemap.xml": ["<urlset/>", ok.body + f"<loc>{SITE}/label</loc>", ok.body.replace("/rules<", "/rule<")],
            "/llms.txt": ["", "<!doctype html>", ok.body + "- [Label](/label)"],
        }[target]
        number = rng.randrange(len(bodies))
        new = Answer(200, headers, bodies[number])
        kind = f"wrong content {number}"
    elif kind == "html":
        name, text = rng.choice(
            [
                ("too big", "<p>TEST</p>" * 5000),
                ("too big, tags never closed", "<b " * 20_000),
                ("broken tag", "<![x y"),
                ("broken tag, closed", "<![x y>"),
            ]
        )
        new = Answer(ok.status, headers, ok.body.replace("<head>", "<head>" + text))
        kind = name
    else:
        page = PAGES[target]
        value: str | None
        if kind == "title":
            others = [p.title for p in PAGES.values() if p is not page]
            value = rng.choice([None, "", "404: NOT_FOUND", "only in a drawing", *others])
        elif kind == "canonical":
            others = [p.canonical for p in PAGES.values() if p.canonical and p is not page]
            value = rng.choice([None, "https://other.example" + page.path, *others])
        elif kind == "robots":
            value = None if page.noindex else rng.choice(["noindex", "noindex, nofollow", "NOINDEX", "none", "None"])
        else:
            script, style = f'<script type="module" src="{JS}"></script>', f'<link rel="stylesheet" href="{CSS}">'
            value = rng.choice(["", script, style, f'<script src="{JS}"></script>{style}'])
            if rng.random() < 0.5:
                address = rng.choice(["http://[x", "/é.js", "//[x/a.js", "/a b.js"])
                value = f'{script}{style}<script type="module" src="{address}"></script>'
        body = html(page, **{kind: value})
        if value == "only in a drawing":
            body = html(page, title=None).replace("<svg>", f"<svg><title>{escape(page.title)}</title>")
        if kind == "robots" and not page.noindex and rng.random() < 0.5:
            body, headers["x-robots-tag"] = ok.body, value or ""
            kind = "x-robots-tag"
        new = Answer(ok.status, headers, body)
        kind = f"{kind} {value!r}"
    case.answers[target] = [(new, 0.1)]
    case.problems.add((wrong, target))
    say(kind)


def make_cases(count: int, seed: int = 61) -> list[Case]:
    """Distinct site states: the good site, then 1 to 4 faults on different addresses, some on every address."""
    rng = random.Random(seed)
    cases: dict[tuple[str, ...], Case] = {(): Case()}
    while len(cases) < count:
        case = Case()
        for target in rng.sample([*TARGETS, HTTP], rng.choice([1, 1, 2, 2, 3, 4])):
            _plant(rng, case, target)
        if rng.random() < 0.15:
            _everywhere(rng, case)
        if any((kind, JS) in case.problems for kind in ("status", "no answer", "type", "content")):
            # Nobody can know the names of the lazy files then, so nothing is said about them.
            case.problems = {(kind, path) for kind, path in case.problems if path not in LAZY}
            case.slow -= set(LAZY)
        cases.setdefault(tuple(sorted(case.faults)), case)
    return list(cases.values())


def _everywhere(rng: random.Random, case: Case) -> None:
    """One header is gone or changed on the whole site: vercel.json was lost, or somebody loosened it."""
    name, headers, how = _bad_headers(rng, HEADERS)
    for target in TARGETS:
        tries = case.answers.get(target, [(good(target), 0.1)])
        swapped = []
        for answer, takes in tries:
            if isinstance(answer, Answer) and name in answer.headers:
                rest = {k: v for k, v in answer.headers.items() if k != name}
                answer = Answer(answer.status, rest | ({name: headers[name]} if name in headers else {}), answer.body)
            swapped.append((answer, takes))
        case.answers[target] = swapped
        if not any(kind in ("status", "no answer") and where == target for kind, where in case.problems):
            case.problems.add((f"header {name}", target))
    case.faults.append(f"every address: {name} {how}")
