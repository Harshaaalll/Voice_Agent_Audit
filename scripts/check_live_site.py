"""Is the live website up and complete? Reads it like a visitor and changes nothing.

Usage:  python scripts/check_live_site.py [URL]        (default: the live site; only the standard library is needed)

It asks for every page, robots.txt, sitemap.xml, llms.txt, the JavaScript and CSS files (also the ones the main
script loads later), an address that does not exist and the http:// address, and compares the safety headers with
web/vercel.json.
Exit code: 0 all good (slow answers are only a warning), 1 something is wrong, 2 the check could not start.
Every request has 10 seconds, a network error or a 5xx answer is tried 2 more times, and the whole check stops after
110 seconds.
"""

from __future__ import annotations

import http.client
import json
import queue
import re
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

SITE = "https://voice-agent-audit-y1g9.vercel.app"
"""The address in the canonical tags and the sitemap, also when another URL is checked."""
VERCEL_JSON = Path(__file__).resolve().parents[1] / "web" / "vercel.json"

TIME_LIMIT = 10.0
RETRIES = 2
PAUSE = 1.0
SLOW = 3.0
TOTAL_LIMIT = 110.0
MAX_BYTES = 10_000_000
MAX_HTML = 20_000
"""Characters. Our biggest page has about 6,400."""
MAX_LAZY = 200
SCRIPT, STYLE = "text/javascript|application/javascript", "text/css"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class Page:
    path: str
    title: str
    canonical: str | None = None
    noindex: bool = False
    status: int = 200


def _page(path: str, title: str, noindex: bool = False) -> Page:
    return Page(path, title, SITE + path, noindex)


# A unit test keeps these equal to web/src/app/routes.ts, privacy.html and 404.html.
ROUTES = (
    _page("/", "Voice Agent Audit"),
    _page("/how-it-works", "How it works · Voice Agent Audit"),
    _page("/callers", "AI callers · Voice Agent Audit"),
    _page("/rules", "Rules · Voice Agent Audit"),
    _page("/checklist", "Go-live checklist · Voice Agent Audit"),
    _page("/test-studio", "Test Studio · Voice Agent Audit"),
    _page("/bot-studio", "Bot Studio · Voice Agent Audit"),
    _page("/monitor", "Monitor · Voice Agent Audit"),
    _page("/connect", "Connect your bot · Voice Agent Audit"),
    _page("/label", "Label chats · Voice Agent Audit", noindex=True),
)
PRIVACY = _page("/privacy.html", "Privacy and terms · Voice Agent Audit")
UNKNOWN = Page("/no-such-page", "Page not found · Voice Agent Audit", noindex=True, status=404)
SITEMAP = [page.canonical for page in (*ROUTES, PRIVACY) if not page.noindex]


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Mapping[str, str]
    """Names in lower case. A header that came twice is joined with ", "."""
    body: str = ""


Fetch = Callable[[str, float], Answer]
"""(address, seconds) -> the answer, redirects not followed. Raises OSError when there is none in time."""


@dataclass
class Report:
    problems: list[tuple[str, str, str]] = field(default_factory=list)
    """(what is wrong, address, in words)"""
    warnings: list[tuple[str, float]] = field(default_factory=list)
    checked: int = 0


def _hides(robots: str) -> bool:
    """Does a robots tag or header keep the page out of search engines? "max-image-preview: none" does not."""
    text = re.sub(r"max-image-preview\s*:\s*none", "", robots.lower())
    return re.search(r"(?<![\w-])(noindex|none)(?![\w-])", text) is not None


class _Head(HTMLParser):
    """Title, canonical address, robots tag and the files a page loads."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.title = ""
        self.canonical: str | None = None
        self.noindex = False
        self.scripts: list[str] = []
        self.styles: list[str] = []
        self._in_title = False
        self._svg = 0
        self.feed(html)  # no close(): on tags that never end it takes seconds, and it adds nothing we need

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: value or "" for name, value in attrs}
        self._svg += tag == "svg"
        self._in_title = tag == "title" and not self._svg
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "link" and a.get("rel") == "stylesheet":
            self.styles.append(a.get("href", ""))
        elif tag == "meta" and a.get("name", "").lower() == "robots" and _hides(a.get("content", "")):
            self.noindex = True
        elif tag == "script" and a.get("type") == "module" and "src" in a:
            self.scripts.append(a["src"])

    def handle_endtag(self, tag: str) -> None:
        self._in_title = False
        if tag == "svg" and self._svg:
            self._svg -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


def closes_site(robots_txt: str) -> bool:
    """Do the rules for every search engine (User-agent: *) forbid the whole site? Rules for one bot do not count."""
    agents: list[str] = []
    in_rules = False
    for line in robots_txt.splitlines():
        name, _, value = (part.strip().lower() for part in line.split("#")[0].partition(":"))
        if name == "user-agent":
            agents = [value] if in_rules else [*agents, value]
            in_rules = False
        elif name in ("allow", "disallow"):
            in_rules = True
            if name == "disallow" and "*" in agents and re.fullmatch(r"/|/?\*+\$?", value):
                return True
    return False


def expected_headers(vercel_json: str) -> dict[str, str]:
    """The headers web/vercel.json sets on every address, names in lower case."""
    (rule,) = json.loads(vercel_json)["headers"]
    return {h["key"].lower(): h["value"] for h in rule["headers"]}


class Checker:
    def __init__(
        self,
        base: str,
        headers: Mapping[str, str],
        fetch: Fetch,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base = base
        self.headers = headers
        self.fetch = fetch
        self.clock = clock
        self.sleep = sleep
        self.end = clock() + TOTAL_LIMIT
        self.report = Report()

    def problem(self, kind: str, path: str, words: str) -> None:
        self.report.problems.append((kind, path, words))

    def ask(self, url: str, path: str) -> Answer | None:
        """The answer, after retries. None when there is none; that is then already in the report."""
        why = "the check ran out of time"
        answer: Answer | None = None
        for attempt in range(RETRIES + 1):
            if attempt:
                self.sleep(max(0.0, min(PAUSE, self.end - self.clock())))
            left = self.end - self.clock()
            if left <= 0:
                break
            start = self.clock()
            try:
                answer = self.fetch(url, min(TIME_LIMIT, left))
            except (OSError, ValueError, http.client.HTTPException) as e:
                answer, why = None, f"no answer ({type(e).__name__}: {e})"
                continue
            took = self.clock() - start
            if answer.status < 500:
                if took > SLOW:
                    self.report.warnings.append((path, took))
                break
        if answer is None:
            self.problem("no answer", path, why)
        else:
            self.report.checked += 1
        return answer

    def get(self, path: str, content_type: str, status: int = 200) -> Answer | None:
        """An answer with the right status, headers and type; None when what is in it does not count."""
        answer = self.ask(self.base + path, path)
        if answer is None:
            return None
        if answer.status != status:
            to = f" (to {answer.headers['location']})" if "location" in answer.headers else ""
            self.problem("status", path, f"answered {answer.status}{to}, expected {status}")
            return None
        for name, value in self.headers.items():
            got = answer.headers.get(name)
            if got is None:
                self.problem(f"header {name}", path, f"header {name} is missing")
            elif got != value:
                self.problem(f"header {name}", path, f"header {name} is not the one in web/vercel.json: {got}")
        got_type = answer.headers.get("content-type", "no type").split(";")[0].strip().lower()
        if not re.fullmatch(content_type, got_type):
            self.problem("type", path, f"sent as {got_type}, expected {content_type.replace('|', ' or ')}")
            return None
        return answer

    def page(self, page: Page) -> list[tuple[str, str]]:
        """Checks one page. Returns the files it loads, with their types."""
        answer = self.get(page.path, "text/html", page.status)
        if answer is None:
            return []
        if len(answer.body) > MAX_HTML:
            self.problem("html", page.path, f"page is far bigger than expected (over {MAX_HTML} characters)")
            return []
        if "<![" in answer.body:  # never in our pages, and HTMLParser stops with an AssertionError on some of them
            self.problem("html", page.path, "page has a broken tag: <![")
            return []
        head = _Head(answer.body)
        if head.title != page.title:
            self.problem("title", page.path, f'title is "{head.title}", expected "{page.title}"')
        if head.canonical != page.canonical:
            self.problem("canonical", page.path, f"canonical is {head.canonical}, expected {page.canonical}")
        noindex = head.noindex or _hides(answer.headers.get("x-robots-tag", ""))
        if noindex != page.noindex:
            self.problem("robots", page.path, "hidden from search engines" if noindex else "noindex is missing")
        if page not in ROUTES:
            return []
        if not head.scripts or not head.styles:
            self.problem("files", page.path, "does not load the main JavaScript and CSS files")
        files = []
        for address, content_type in [(s, SCRIPT) for s in head.scripts] + [(s, STYLE) for s in head.styles]:
            try:
                path = urljoin(page.path, address)
                if not re.fullmatch(r"[!-~]+", path):
                    raise ValueError
                files.append((path, content_type))
            except ValueError:
                self.problem("files", page.path, f"loads a file from a broken address: {address}")
        return files

    def file(self, path: str, content_type: str) -> str:
        """Checks one JavaScript or CSS file. Returns what is in it, "" when it is not good."""
        answer = self.get(path, content_type)
        if answer is None:
            return ""
        if not answer.body.strip() or answer.body.lstrip().startswith("<"):
            self.problem("content", path, "is empty or a web page, not the file")
            return ""
        return answer.body

    def lazy_files(self, path: str, script: str) -> list[str]:
        """The files the main script loads later, the ones /label needs first. None at all when the list looks wrong."""
        names = set(re.findall(r"""["'`](?:assets|\.)/([\w.-]+\.(?:js|css))["'`]""", script, re.ASCII))
        if not any(re.fullmatch(r"LabelPage-.*\.js", name) for name in names):
            self.problem("content", path, "does not name the file that /label needs (LabelPage-*.js)")
            return []
        if len(names) > MAX_LAZY:
            self.problem("content", path, f"names far more files than expected ({len(names)})")
            return []
        return [f"/assets/{name}" for name in sorted(names, key=lambda n: (not n.startswith("LabelPage-"), n))]

    def run(self) -> Report:
        files: dict[str, str] = {}
        lazy: dict[str, None] = {}  # a set that keeps the order
        for page in (*ROUTES, PRIVACY, UNKNOWN):
            files.update(self.page(page))
        for path, content_type in files.items():
            if not path.startswith("/") or path.startswith("//"):
                self.problem("files", path, "a page loads this from another site")
                continue
            body = self.file(path, content_type)
            if body and content_type == SCRIPT:
                lazy.update(dict.fromkeys(self.lazy_files(path, body)))
        for path in lazy:
            if path not in files:
                self.file(path, SCRIPT if path.endswith(".js") else STYLE)
        if (answer := self.get("/robots.txt", "text/plain")) is not None:
            lines = [line.strip() for line in answer.body.splitlines()]
            if f"Sitemap: {SITE}/sitemap.xml" not in lines or closes_site(answer.body):
                self.problem(
                    "content", "/robots.txt", "does not name the sitemap, or closes the site to search engines"
                )
        answer = self.get("/sitemap.xml", "application/xml|text/xml")
        if answer is not None and re.findall(r"<loc>([^<]*)</loc>", answer.body) != SITEMAP:
            self.problem("content", "/sitemap.xml", "does not list exactly the public pages")
        answer = self.get("/llms.txt", "text/plain")
        if answer is not None and (not answer.body.startswith("# Voice Agent Audit\n") or "/label" in answer.body):
            self.problem("content", "/llms.txt", "is not our file")
        if self.base.startswith("https://"):
            self.http_goes_to_https()
        return self.report

    def http_goes_to_https(self) -> None:
        url = self.base.replace("https://", "http://", 1) + "/"
        answer = self.ask(url, url)
        if answer is None:
            return
        to = answer.headers.get("location", "")
        if answer.status not in (301, 302, 307, 308) or to.rstrip("/") != self.base:
            self.problem(
                "https", url, f"answered {answer.status} {to}".rstrip() + f", expected to be sent to {self.base}/"
            )


# ---------- the real network ----------


def _get(url: str, seconds: float) -> Answer:
    parts = urlsplit(url)
    connection = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = connection(parts.hostname or "", parts.port, timeout=seconds)
    try:
        # no-cache: a browser would not send it, but the check must not be fooled by an old copy on the way.
        conn.request("GET", parts.path or "/", headers={"User-Agent": "live-check", "Cache-Control": "no-cache"})
        response = conn.getresponse()
        headers: dict[str, str] = {}
        for name, value in response.getheaders():
            key = name.lower()
            headers[key] = f"{headers[key]}, {value}" if key in headers else value
        body = response.read(MAX_BYTES)
        if response.length or len(body) == MAX_BYTES:  # cut off: read() with a size does not say so itself
            raise http.client.IncompleteRead(body, response.length)
        return Answer(response.status, headers, body.decode("utf-8", "replace"))
    finally:
        conn.close()


def fetch(url: str, seconds: float) -> Answer:
    """One request. The limit is for all of it, also for the name lookup and an answer that comes in drops."""
    done: queue.Queue[Answer | Exception] = queue.Queue()

    def work() -> None:
        try:
            done.put(_get(url, seconds))
        except Exception as e:  # noqa: BLE001 - handed to the caller, who raises it
            done.put(e)

    threading.Thread(target=work, daemon=True).start()
    try:
        result = done.get(timeout=seconds)
    except queue.Empty:
        raise TimeoutError(f"nothing complete after {seconds:.0f} s") from None
    if isinstance(result, Exception):
        raise result
    return result


# ---------- the command ----------


def base_url(text: str) -> str:
    """The site's address without a path. Raises ValueError with a plain message."""
    parts = urlsplit(text)
    local = parts.hostname in LOCAL_HOSTS
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ValueError("Give an address that starts with https:// (http:// only for this computer).")
    if not parts.hostname or parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
        raise ValueError(f"Give only the address of the site, like {SITE}")
    _ = parts.port  # raises ValueError for a port that is no number
    return f"{parts.scheme}://{parts.netloc}"


def show(base: str, report: Report) -> list[str]:
    lines = [f"Checked {base}: {report.checked} answers"]
    if not base.startswith("https://"):
        lines.append("Not checked: http goes to https (a local address).")
    same: dict[str, list[str]] = {}
    for _kind, path, words in report.problems:
        same.setdefault(words, []).append(path)
    for words, paths in same.items():
        lines.append(f"WRONG  {words}  [{len(paths)}: {', '.join(paths)}]")
    lines += [f"SLOW   {path} took {took:.1f} s (only a warning)" for path, took in report.warnings]
    lines.append(f"Result: {len(report.problems)} problems" if report.problems else "Result: all good")
    return lines


def main(argv: list[str], fetcher: Fetch = fetch, **clocks: Any) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__)
        return 0
    if len(argv) > 1 or (argv and argv[0].startswith("-")):
        print("Usage: python scripts/check_live_site.py [URL]", file=sys.stderr)
        return 2
    try:
        base = base_url(argv[0] if argv else SITE)
        headers = expected_headers(VERCEL_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Cannot start: {e}", file=sys.stderr)
        return 2
    report = Checker(base, headers, fetcher, **clocks).run()
    print("\n".join(show(base, report)))
    return 1 if report.problems else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
