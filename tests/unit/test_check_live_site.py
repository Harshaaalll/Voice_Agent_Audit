"""scripts/check_live_site.py against made-up sites in memory (synthetic, tests/unit/live_site_sim.py). No internet."""

from __future__ import annotations

import contextlib
import re
import threading
import time
from collections import Counter
from collections.abc import Iterator
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml
from scripts import check_live_site as live
from tests.unit.live_site_sim import (
    CLOSED,
    HEADERS,
    HTTP,
    JS,
    LABEL_JS,
    LAZY,
    OPEN,
    TARGETS,
    Case,
    Site,
    good,
    make_cases,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]
SITE = live.SITE
CASES = make_cases(1200)


def check(case: Case) -> tuple[live.Report, Site]:
    site = Site(case)
    return live.Checker(SITE, HEADERS, site.fetch, site.clock, site.sleep).run(), site


def test_1200_distinct_site_states_give_exactly_the_planted_problems() -> None:
    wrong = []
    for case in CASES:
        report, _ = check(case)
        got = {(kind, path) for kind, path, _ in report.problems}, {path for path, _ in report.warnings}
        if got != (case.problems, case.slow) or len(report.problems) != len(case.problems):
            wrong.append((case.faults, got, case.problems, case.slow))
    assert not wrong, f"{len(wrong)} of {len(CASES)} wrong, first: {wrong[0]}"


def test_the_site_states_are_distinct_and_cover_every_kind_of_problem() -> None:
    assert len({tuple(sorted(c.faults)) for c in CASES}) == len(CASES) == 1200
    kinds = Counter(kind.split()[0] for c in CASES for kind, _ in c.problems)
    expected = {"no", "status", "header", "type", "title", "canonical", "robots", "files", "content", "https", "html"}
    assert set(kinds) == expected
    assert min(kinds.values()) >= 25
    assert sum(not c.problems for c in CASES) >= 50  # slow, or fine after a retry
    assert {path for c in CASES for _, path in c.problems} == {*TARGETS, HTTP}


def test_a_dead_site_is_given_up_in_time() -> None:
    dead = Case(answers={t: [(None, 10.5)] for t in [*TARGETS, HTTP]})
    report, site = check(dead)
    assert site.now - 1000 <= live.TOTAL_LIMIT < 120
    assert {kind for kind, _, _ in report.problems} == {"no answer"}
    assert report.problems[0][2] == "no answer (TimeoutError: TEST too slow)"
    assert report.problems[-1][2] == "the check ran out of time"
    assert Counter(site.asked)["/"] == 1 + live.RETRIES


def test_only_network_errors_and_5xx_are_tried_again() -> None:
    not_found = Case(answers={"/rules": [(live.Answer(404, {}), 0.1), (good("/rules"), 0.1)]})
    report, site = check(not_found)
    assert site.asked.count("/rules") == 1
    assert [(kind, path) for kind, path, _ in report.problems] == [("status", "/rules")]


def test_a_file_from_another_site_is_a_problem_and_is_not_asked_for() -> None:
    page = good("/rules")
    body = page.body.replace(JS, "https://other.example/a.js")
    report, site = check(Case(answers={"/rules": [(live.Answer(200, page.headers, body), 0.1)]}))
    assert [(kind, path) for kind, path, _ in report.problems] == [("files", "https://other.example/a.js")]
    assert not any("other.example" in url for url in site.asked)


def test_the_lazy_files_are_asked_for_once_the_one_of_label_first() -> None:
    gone = Case(answers={LABEL_JS: [(live.Answer(404, {}), 0.1)]})
    report, site = check(gone)
    assert [(kind, path) for kind, path, _ in report.problems] == [("status", LABEL_JS)]
    assert "LabelPage-" in next(path for path in site.asked if path in LAZY)
    assert [site.asked.count(path) for path in LAZY] == [1, 1, 1]


def test_a_main_script_with_endless_files_is_a_problem_and_they_are_not_asked_for() -> None:
    main = good(JS)
    body = main.body + "".join(f'"assets/x{n}.js"' for n in range(100_000))
    report, site = check(Case(answers={JS: [(live.Answer(200, main.headers, body), 0.1)]}))
    assert [(kind, path) for kind, path, _ in report.problems] == [("content", JS)]
    assert len(site.asked) < 30


def test_every_way_to_close_the_site_in_robots_txt() -> None:
    assert [live.closes_site(text) for text in CLOSED] == [True] * len(CLOSED)
    assert [live.closes_site(text) for text in [*OPEN, "", "Disallow: /", good("/robots.txt").body]] == [False] * 6


def test_hostile_pages_are_read_fast() -> None:
    """Real seconds: the made-up clock does not see the time that parsing takes."""
    bits = ["<b ", "<b/", "<b\t\n", "<b a=", '<b "', "<b a='\"", "<", "</b ", "<!--", "<!", "<script>", "<svg>"]
    start = time.monotonic()
    for bit in bits:
        live._Head((bit * live.MAX_HTML)[: live.MAX_HTML])
    assert time.monotonic() - start < 5
    page = good("/")
    for bit in bits:
        for size in (live.MAX_HTML, 3_000_000):
            hostile = live.Answer(200, page.headers, (bit * size)[:size])
            report, _ = check(Case(answers={r.path: [(hostile, 0.1)] for r in live.ROUTES}))
            assert len({path for _, path, _ in report.problems}) >= len(live.ROUTES)
    assert time.monotonic() - start < 30


# ---------- the lists stay equal to the website's files ----------


def test_the_page_list_is_the_one_in_routes_ts() -> None:
    source = (ROOT / "web/src/app/routes.ts").read_text(encoding="utf-8")
    table = source[source.index("export const ROUTES = [") : source.index("export const ALL_ROUTES")]
    entries = re.findall(r"\n  \{\n(.*?)\n  \},", table, re.DOTALL)
    assert len(entries) == len(re.findall(r"\bpath:", table)) == len(live.ROUTES)

    def value(entry: str, key: str) -> str:
        found = re.search(rf"^    {key}: (['\"])(.*)\1,$", entry, re.MULTILINE)
        assert found, (key, entry)
        return found[2]

    expected = [(value(e, "path"), value(e, "title"), "hidden: true" in e) for e in entries]
    assert [(p.path, p.title, p.noindex) for p in live.ROUTES] == expected
    assert f"SITE = '{live.SITE}'" in (ROOT / "web/build/pages.ts").read_text(encoding="utf-8")


def test_the_files_in_the_repo_pass() -> None:
    public = ROOT / "web" / "public"
    headers = live.expected_headers(live.VERCEL_JSON.read_text(encoding="utf-8"))
    assert "content-security-policy" in headers

    def fetch(url: str, _seconds: float) -> live.Answer:
        path = url.removeprefix(SITE)
        name = "/404.html" if path == live.UNKNOWN.path else path
        if (public / name[1:]).is_file():
            answer = good(path)
            body = (public / name[1:]).read_text(encoding="utf-8")
            return live.Answer(answer.status, {**answer.headers, **headers}, body)
        answer = good(url if url == HTTP else path)
        return live.Answer(answer.status, {**answer.headers, **headers}, answer.body)

    assert live.Checker(SITE, headers, fetch).run().problems == []


def test_the_workflow_runs_daily_reads_only_and_has_no_secrets() -> None:
    text = (ROOT / ".github/workflows/live-check.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    assert set(flow[True]) == {"schedule", "workflow_dispatch"}  # YAML reads the key "on" as true
    assert re.fullmatch(r"\d+ \d+ \* \* \*", flow[True]["schedule"][0]["cron"])
    assert flow["permissions"] == {"contents": "read"}
    (job,) = flow["jobs"].values()
    assert job["timeout-minutes"] == 5
    assert "secrets" not in text
    (uv,) = (step for step in job["steps"] if "setup-uv" in step.get("uses", ""))
    assert uv["with"]["enable-cache"] is False
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "check_live_site" not in ci
    for step in job["steps"]:
        assert "uses" not in step or step["uses"] in ci


# ---------- the command ----------


def run(capsys: pytest.CaptureFixture[str], case: Case, *argv: str) -> tuple[int, str, str]:
    site = Site(case)
    headers = live.expected_headers(live.VERCEL_JSON.read_text(encoding="utf-8"))

    def fetch(url: str, seconds: float) -> live.Answer:
        answer = site.fetch(url, seconds)
        extra = headers if "x-frame-options" in answer.headers else {}
        return live.Answer(answer.status, {**answer.headers, **extra}, answer.body)

    code = live.main(list(argv), fetch, clock=site.clock, sleep=site.sleep)
    out, err = capsys.readouterr()
    return code, out, err


def test_exit_codes_and_words(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, Case())
    assert (code, out) == (0, f"Checked {SITE}: 20 answers\nResult: all good\n")
    code, out, _ = run(capsys, Case(answers={"/rules": [(good("/rules"), 4.0)]}), SITE + "/")
    assert code == 0
    assert "SLOW   /rules took 4.0 s (only a warning)" in out
    gone = live.Answer(404, {})
    code, out, _ = run(capsys, Case(answers={"/rules": [(gone, 0.1)], "/callers": [(gone, 0.1)]}), SITE)
    assert code == 1
    assert "WRONG  answered 404, expected 200  [2: /callers, /rules]\nResult: 2 problems\n" in out


@pytest.mark.parametrize(
    "argv", [["x"], ["http://example.org"], ["--fast"], [SITE, SITE], [SITE + "/rules"], [""], ["https://a:b"]]
)
def test_a_wrong_address_is_exit_2_and_asks_nothing(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    code, out, err = run(capsys, Case(), *argv)
    assert (code, out) == (2, "")
    assert err


def test_an_unreadable_vercel_json_is_exit_2(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name, text in {"none": None, "broken": "{", "empty": "{}", "list": "[]", "norule": '{"headers": []}'}.items():
        file = tmp_path / name
        if text is not None:
            file.write_text(text, encoding="utf-8")
        monkeypatch.setattr(live, "VERCEL_JSON", file)
        assert live.main([SITE], Site(Case()).fetch) == 2, name
        assert "Cannot start" in capsys.readouterr().err


# ---------- the real fetcher, on this computer only ----------


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/drops":  # always a little more, never finished
            self.send_response(200)
            self.end_headers()
            for _ in range(20):
                self.wfile.write(b".")
                time.sleep(0.1)
            return
        if self.path in ("/cut", "/cut-chunk"):  # promises more than it sends
            self.send_response(200)
            how = ("Content-Length", "10") if self.path == "/cut" else ("Transfer-Encoding", "chunked")
            self.send_header(*how)
            self.end_headers()
            self.wfile.write(b"abc" if self.path == "/cut" else b"a\r\nabc")
            return
        self.send_response(307 if self.path == "/loop" else 200)
        self.send_header("Location", "/loop")
        self.send_header("X-Twice", "a")
        self.send_header("X-Twice", "b")
        self.send_header("Content-Length", "3")
        self.end_headers()
        self.wfile.write("·a".encode())

    def log_message(self, *args: object) -> None:
        pass

    def handle(self) -> None:
        with contextlib.suppress(OSError):  # the caller did not wait
            super().handle()


@pytest.fixture
def server() -> Iterator[str]:
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as s:
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{s.server_port}"
        s.shutdown()


def test_the_real_fetcher(server: str) -> None:
    answer = live.fetch(server + "/", 5)
    assert (answer.status, answer.body, answer.headers["x-twice"]) == (200, "·a", "a, b")
    assert live.fetch(server + "/loop", 5).status == 307  # redirects are not followed
    for path in ("/cut", "/cut-chunk"):
        with pytest.raises(IncompleteRead):
            live.fetch(server + path, 5)
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        live.fetch(server + "/drops", 0.3)
    assert time.monotonic() - start < 1.5
    with pytest.raises(OSError):
        live.fetch("http://127.0.0.1:1/", 3)
