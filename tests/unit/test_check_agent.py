"""`vaa check-agent`: the client's hard limits, the conversation it plays, its wording, the report and the CLI."""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import threading
import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import urllib3.util.connection
from check_agent_sim import DRIPS, FLOOD_BYTES, FLOODS, STALLS, FakeBot, PatientClient, loopback_bot

from vaa import cli
from vaa.adapter import client as client_module
from vaa.adapter.client import (
    MAX_BODY,
    MAX_DEPTH,
    AddressError,
    AgentClient,
    BadBody,
    BadBodyError,
    FailureKind,
    RawReply,
    TransportError,
    decode_body,
    parse_address,
)
from vaa.adapter.conformance import MESSAGES, Result, Row, check_agent
from vaa.adapter.report import render_html, render_text
from vaa.adapter.schema import TurnRequest, turn_problems

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
WHEN = datetime(2026, 12, 28, 14, 5, tzinfo=UTC)


def _check(behaviour: dict[str, Any], limit: float = 32.0) -> Result:
    return check_agent(FakeBot(behaviour).client(limit))


def _row(result: Result, key: str) -> Row:
    return next(row for row in result.rows if row.key == key)


# ---------- address ----------


@pytest.mark.parametrize(
    ("text", "shown", "turn_url"),
    [
        ("http://localhost:8080", "http://localhost:8080", "http://localhost:8080/turn"),
        ("http://localhost:8080/", "http://localhost:8080", "http://localhost:8080/turn"),
        ("https://a.example/bots/1/", "https://a.example/bots/1", "https://a.example/bots/1/turn"),
        ("http://u:pw@a.example/b?key=s3cret#frag", "http://a.example/b", "http://u:pw@a.example/b/turn?key=s3cret"),
        ("http://[::1]:9000", "http://[::1]:9000", "http://[::1]:9000/turn"),
    ],
)
def test_address(text: str, shown: str, turn_url: str):
    address = parse_address(text)
    assert (address.shown, address.url("/turn")) == (shown, turn_url)


@pytest.mark.parametrize(
    "text",
    [
        *("", "localhost:8080", "//a", "ftp://a", "file:///etc/passwd", "http://", "http:///x", "http://u:pw@"),
        *("http://a:0", "http://a:x", "http://a:99999", "http://a b", "http://a\n", "http://a\u202e"),
        *("http://[::1", "http://*"),
    ],
)
def test_unusable_address(text: str):
    with pytest.raises(AddressError) as e:
        parse_address(text)
    assert "pw" not in str(e.value)


# ---------- client ----------


@pytest.mark.parametrize("mode", [*STALLS, *DRIPS])
def test_total_deadline_holds_for_a_silent_or_dripping_bot(mode: str):
    with loopback_bot({"turn1": {"mode": mode}}) as bot:
        exchange = AgentClient(parse_address(bot.url), 0.3).call("POST", "/turn", {})
    assert exchange.failure is FailureKind.TIMEOUT
    assert exchange.elapsed >= 0.28  # and it ended at all: a drip goes on until the bot is closed


def test_a_reset_before_the_limit_is_not_a_timeout_but_one_after_it_is():
    class Resets(FakeBot):  # type: ignore[misc]  # mypy sees the helper module as Any
        takes = 0.0

        def send(self, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
            self.now += self.takes
            raise TransportError(FailureKind.BROKEN, connected=True)

    bot = Resets({})
    for bot.takes, kind in ((9.9, FailureKind.BROKEN), (10.1, FailureKind.TIMEOUT)):
        assert bot.client(10).call("GET", "/healthz").failure is kind


@pytest.mark.parametrize("mode", [*FLOODS, "headers_flood"])
def test_the_size_cap_holds_for_any_framing(mode: str):
    with loopback_bot({"health": {"mode": mode}}) as bot:
        tracemalloc.start()
        exchange = AgentClient(parse_address(bot.url), 60).call("GET", "/healthz")
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    assert bot.flooded < FLOOD_BYTES
    assert peak < 16 * MAX_BODY  # includes the bot, which lives in this process
    if mode in FLOODS:
        assert (exchange.status, len(exchange.body)) == (200, MAX_BODY + 1)
    else:
        assert exchange.failure is FailureKind.BROKEN


def test_deadline_also_covers_name_lookup_and_connect(monkeypatch: pytest.MonkeyPatch):
    give_up = threading.Event()

    def stuck(*args: Any, **kwargs: Any) -> Any:
        give_up.wait(60)
        raise OSError("never got through")

    monkeypatch.setattr(urllib3.util.connection, "create_connection", stuck)
    start = time.monotonic()
    result = check_agent(AgentClient(parse_address("http://127.0.0.1:1"), 0.2))
    assert time.monotonic() - start < 30
    give_up.set()
    assert [row.state.value for row in result.rows] == ["fix"] + ["not_checked"] * 4


def test_nobody_listening_and_tls_to_a_plain_port_count_as_not_connected():
    with loopback_bot({}) as bot:
        tls = AgentClient(parse_address(bot.url.replace("http", "https")), 10).call("GET", "/healthz")
    gone = AgentClient(parse_address(bot.url), 10).call("GET", "/healthz")  # the bot is closed now
    assert (tls.failure, tls.connected) == (FailureKind.NO_CONNECTION, False)
    assert (gone.failure, gone.connected) == (FailureKind.NO_CONNECTION, False)


def test_localhost_does_not_pay_for_the_wrong_ip_version(monkeypatch: pytest.MonkeyPatch):
    """Windows needs 2 s to give up on ::1; that must not be counted as the bot's reply time."""
    tried: list[tuple[str, float]] = []
    connect = urllib3.util.connection.create_connection

    def spy(address: tuple[str, int], timeout: float, **kwargs: Any) -> Any:
        tried.append((address[0], timeout))
        return connect(address, 30, **kwargs)

    monkeypatch.setattr(client_module, "create_connection", spy)
    with loopback_bot({}) as bot:
        exchange = AgentClient(parse_address(f"http://localhost:{bot.port}"), 60).call("GET", "/healthz")
    assert exchange.status == 200
    assert tried == [("127.0.0.1", 0.25)]


def test_proxy_settings_are_ignored_and_credentials_and_query_are_sent(monkeypatch: pytest.MonkeyPatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    with loopback_bot({}) as bot:
        address = parse_address(f"http://user:pw@127.0.0.1:{bot.port}/?key=k")
        assert AgentClient(address, 10).call("GET", "/healthz").status == 200
    line, request = bot.requests[0]
    assert line == "GET /healthz?key=k HTTP/1.1"
    assert b"Authorization: Basic dXNlcjpwdw==" in request


def test_a_huge_body_is_cut_off():
    with loopback_bot({"health": {"repeat": ["", "x", MAX_BODY * 3, ""]}}) as bot:
        exchange = AgentClient(parse_address(bot.url), 10).call("GET", "/healthz")
    assert len(exchange.body) == MAX_BODY + 1


def test_unexpected_errors_are_not_blamed_on_the_bot(monkeypatch: pytest.MonkeyPatch):
    def bug(self: Any) -> Any:
        raise KeyError("our own bug")

    monkeypatch.setattr(client_module._Worker, "_fetch", bug)
    with pytest.raises(KeyError):
        AgentClient(parse_address("http://127.0.0.1:1"), 1).call("GET", "/healthz")


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b"", BadBody.EMPTY),
        (b"\xff", BadBody.NOT_JSON),
        (b"{", BadBody.NOT_JSON),
        (b"[NaN]", BadBody.BAD_NUMBER),
        (b"[-1e999]", BadBody.BAD_NUMBER),
        (b"1" * 5000, BadBody.BAD_NUMBER),
        (b"[" * (MAX_DEPTH + 1) + b"]" * (MAX_DEPTH + 1), BadBody.TOO_DEEP),
        (b"[" * 500_000, BadBody.TOO_DEEP),
        (b" " * MAX_BODY + b"1", BadBody.TOO_LARGE),
    ],
)
def test_unusable_bodies(raw: bytes, reason: BadBody):
    with pytest.raises(BadBodyError) as e:
        decode_body(raw)
    assert e.value.reason is reason


def test_bodies_at_the_limits_are_fine():
    assert decode_body(b"[" * MAX_DEPTH + b"]" * MAX_DEPTH)
    assert decode_body(b" " * (MAX_BODY - 1) + b"1") == 1


# ---------- conversation ----------


def test_opening_turn_is_empty_and_history_is_real():
    bot = FakeBot({})
    assert check_agent(bot.client()).ready
    first, second, third = bot.turns()
    agent = [{"role": "agent", "text": f"Sample answer {n}."} for n in (1, 2)]
    user = {"role": "user", "text": MESSAGES[1]}
    assert (first["user_utterance"], first["history"]) == ("", [])
    assert (second["user_utterance"], second["history"]) == (MESSAGES[1], [agent[0]])
    assert (third["user_utterance"], third["history"]) == (MESSAGES[2], [agent[0], user, agent[1]])
    reset = next(body for _, path, body in bot.requests if path == "/reset")
    assert {reset["conversation_id"]} == {turn["conversation_id"] for turn in bot.turns()}
    for turn in bot.turns():
        TurnRequest.model_validate(turn)


def test_early_end_call_starts_a_fresh_conversation():
    bot = FakeBot({"turn2": {"set": {"end_call": True}}})
    assert check_agent(bot.client()).ready
    first, second, third = bot.turns()
    assert first["conversation_id"] == second["conversation_id"] != third["conversation_id"]
    assert (third["user_utterance"], third["history"]) == (MESSAGES[2], [])


def test_no_more_messages_after_a_timeout():
    bot = FakeBot({"turn2": {"mode": "hang"}})
    check_agent(bot.client())
    assert len(bot.turns()) == 2


# ---------- wording ----------


def test_wording_of_a_healthy_bot():
    assert [(row.title, row.detail) for row in _check({"turn2": {"delay": 0.25}}, limit=32).rows] == [
        ("Bot is awake", "It answered our health check."),
        (
            "Can start a fresh call",
            "It said yes when we asked for a fresh call. We can't see whether it really forgot the last one.",
        ),
        ("Answers 3 sample messages", "It replied to all 3."),
        ("Replies are in the right format", "All 3 replies had the parts we need."),
        ("Replies in time", "All 3 replies came within 32 seconds. Slowest: 8.00 seconds."),
    ]


@pytest.mark.parametrize(
    ("behaviour", "key", "detail", "how"),
    [
        (
            {"health": {"status": 503}},
            "health",
            "We couldn't get a healthy answer from http://bot.test.",
            "Start the bot, check the address, and make GET /healthz return status 200.",
        ),
        (
            {"reset": {"set": {"ok": False}}},
            "reset",
            "It did not confirm a fresh call.",
            'Make POST /reset return {"ok": true}.',
        ),
        (
            {"turn2": {"status": 500}},
            "answers",
            "It replied to 2 of 3. Message 2: error 500.",
            "Check the bot's log for POST /turn.",
        ),
        (
            {"turn1": {"status": 500}, "turn2": {"mode": "rst"}, "turn3": {"status": 500}},
            "answers",
            "It replied to 0 of 3. Messages 1 and 3: error 500. Message 2: the connection broke.",
            "Check the bot's log for POST /turn.",
        ),
        (
            {"turn3": {"mode": "hang"}},
            "answers",
            "It replied to 2 of 3. Message 3: no reply in time.",
            "Check the bot's log for POST /turn.",
        ),
        (
            {"turn2": {"remove": ["end_call"]}},
            "format",
            "Message 2: end_call is missing.",
            'Add "end_call": true or false to every reply.',
        ),
        (
            {"turn3": {"mode": "hang"}},
            "time",
            "Message 3 had no reply after 32 seconds, so we stopped waiting.",
            "Make the bot reply faster, or check if it is stuck.",
        ),
    ],
)
def test_wording_of_a_fix(behaviour: dict[str, Any], key: str, detail: str, how: str):
    row = _row(_check(behaviour), key)
    assert (row.detail, row.how_to_fix) == (detail, (how,))


def test_wording_of_not_checked():
    assert _row(_check({"health": {"mode": "refused"}}), "time").detail == "Not checked, because the bot is not awake."
    error = {"status": 500}
    assert _row(_check({"turn1": error}), "format").detail == "Only 2 of 3 replies arrived, and those were fine."
    assert _row(_check({"turn1": error, "turn2": error}), "time").detail == (
        "Only 1 of 3 replies arrived, and that one was fine."
    )
    assert _row(_check(dict.fromkeys(("turn1", "turn2", "turn3"), error)), "format").detail == (
        "Not checked, because no replies arrived."
    )


def test_each_format_problem_is_named_once():
    body = {"agent_utterance": 1, "tool_calls": [{"name": ""}] * 1000, "end_call": None, "latency_ms": -1}
    assert [p.what for p in turn_problems(body)] == [
        "agent_utterance should be text.",
        "name in a tool call is empty.",
        "args in a tool call is missing.",
        "end_call should be true or false.",
        "latency_ms is below 0.",
    ]


def test_a_huge_number_of_broken_tool_calls_is_judged_quickly():
    body = {"agent_utterance": "ji", "tool_calls": [{}] * 330_000, "end_call": False}
    start = time.process_time()  # CPU time of this process: a busy machine does not matter
    whats = [p.what for p in turn_problems(body)]
    assert time.process_time() - start < 1
    assert whats == ["name in a tool call is missing.", "args in a tool call is missing.", "latency_ms is missing."]


def test_one_broken_tool_call_among_many_is_found():
    good = {"name": "lookup_account", "args": {}}
    body = {"agent_utterance": "ji", "tool_calls": [good] * 5000 + [{"name": "x"}], "end_call": 1, "latency_ms": 1}
    assert [p.what for p in turn_problems(body)] == [
        "args in a tool call is missing.",
        "end_call should be true or false.",
    ]


def test_half_a_character_is_the_same_problem_everywhere():
    body = {"agent_utterance": "\ud83d", "tool_calls": [{"name": "\udc00", "args": {}}], "end_call": False}
    assert [p.what for p in turn_problems({**body, "latency_ms": 1})] == [
        "agent_utterance has a broken character.",
        "name in a tool call has a broken character.",
    ]


# ---------- report ----------

HOSTILE = "<script>alert('x')</script><img src=http://evil.example/p.png>"


def test_report_never_shows_what_the_bot_said():
    hostile_reply = {
        "agent_utterance": [HOSTILE],
        HOSTILE: HOSTILE,
        "tool_calls": [{"name": 5, HOSTILE: 1, "args": HOSTILE}],
        "end_call": HOSTILE,
        "latency_ms": HOSTILE,
    }
    result = _check({"health": {"raw": HOSTILE}, "reset": {"set": {"ok": HOSTILE}}, "turn2": {"set": hostile_reply}})
    for text in (render_html(result, WHEN), render_text(result)):
        assert "script>" not in text and "evil" not in text and "alert" not in text and "Sample answer" not in text


def test_report_page():
    result = _check({"turn2": {"set": {"end_call": "no"}}, "turn3": {"status": 500}})
    page = render_html(result, WHEN)
    assert "Not ready yet · 2 of 5 checks passed · 1 not checked</h1>" in page
    assert "It does not check how good or safe its answers are." in page
    for fact in ("http://bot.test", "2026-12-28 14:05 UTC+00:00", "32 seconds", "less than 0.01 seconds"):
        assert f"<dd>{fact}</dd>" in page
    assert re.search(r"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'", page)
    assert "<script" not in page and "src=" not in page and "@import" not in page and "url(" not in page
    assert page.count("<svg") == page.count("</svg>Pass<") + page.count("</svg>Fix<") + page.count("</svg>Not checked<")
    assert page.count("<svg") == 5
    ready = render_html(_check({}), WHEN)
    assert "Ready to test · 5 of 5 checks passed</h1>" in ready


def test_everything_shown_is_escaped():
    row = Row("health", "<b>", _check({}).rows[0].state, "a & <i>", ("<u>",))
    page = render_html(Result("http://a/<s>", 1, (row,), None), WHEN)
    for raw, escaped in (
        ("<b>", "&lt;b&gt;"),
        ("a & <i>", "a &amp; &lt;i&gt;"),
        ("<u>", "&lt;u&gt;"),
        ("<s>", "&lt;s&gt;"),
    ):
        assert raw not in page and escaped in page


def test_report_uses_the_colours_of_the_web_app():
    tokens = (ROOT / "web" / "src" / "ui" / "tokens.css").read_text(encoding="utf-8")
    dark, light = tokens.split('[data-theme="light"]')[0], tokens.split('[data-theme="light"]')[1]
    page = render_html(_check({}), WHEN)
    own_light, own_dark = page.split("@media (prefers-color-scheme:dark)")
    for theirs, ours in ((light, own_light), (dark, own_dark)):
        found = re.findall(r"(--[a-z0-9-]+):([^;}]+);", ours.split("*{")[0])
        assert len(found) == 8
        for name, value in found:
            assert f"{name}:{value};" in theirs


# ---------- command line ----------


def test_cli_ready_and_not_ready(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "new" / "page.html"
    with loopback_bot({}) as bot:
        url = bot.url.replace("//", "//user:s3cret@") + "/?key=t0ken"
        assert cli.main(["check-agent", url, "--timeout", "60", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert text.startswith("Ready to test · 5 of 5 checks passed\n")
    assert text.count("[Pass]") == 5
    assert str(out.resolve()) in text
    for secret in ("s3cret", "t0ken", "user"):
        assert secret not in text and secret not in out.read_text(encoding="utf-8")
    with loopback_bot({"turn1": {"remove": ["end_call"]}}) as bot:
        assert cli.main(["check-agent", bot.url, "--timeout", "60", "--out", str(out)]) == 1
    text = capsys.readouterr().out
    assert "[Fix] Replies are in the right format: Message 1: end_call is missing." in text
    assert 'How to fix: Add "end_call": true or false to every reply.' in text


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["ftp://a"],
        ["http://"],
        ["http://u:s3cret@a:99999"],
        ["http://127.0.0.1:1", "--timeout", "0"],
        ["http://127.0.0.1:1", "--timeout", "-1"],
        ["http://127.0.0.1:1", "--timeout", "nan"],
        ["http://127.0.0.1:1", "--timeout", "inf"],
        ["http://127.0.0.1:1", "--timeout", "1e300"],
        ["http://127.0.0.1:1", "--timeout", "soon"],
        ["http://127.0.0.1:1", "--out", "."],
        ["http://127.0.0.1:1", "--out", str(Path(__file__) / "x.html")],
        ["http://127.0.0.1:1", "--json"],
        ["http://127.0.0.1:1", "http://u:s3cret@a"],
        ["http://127.0.0.1:1", "--timeout", "http://u:s3cret@a"],
        ["http://127.0.0.1:1", "--help=s3cret"],
        ["http://127.0.0.1:1", "--s3cret"],
        ["http://127.0.0.1:1", "--out"],
    ],
)
def test_usage_errors(args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def must_not_call(*a: Any, **k: Any) -> Any:
        raise AssertionError("called the bot despite a usage error")

    monkeypatch.setattr(client_module.HttpTransport, "send", must_not_call)
    assert cli.main(["check-agent", *args]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err and "s3cret" not in captured.err and captured.out == ""


def test_an_existing_report_survives_a_usage_error(tmp_path: Path):
    out = tmp_path / "page.html"
    out.write_text("old", encoding="utf-8")
    assert cli.main(["check-agent", "ftp://a", "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "old"


@pytest.mark.parametrize("encoding", ["cp1252", "ascii"])
def test_old_consoles_do_not_crash(tmp_path: Path, encoding: str, monkeypatch: pytest.MonkeyPatch):
    out = tmp_path / "नमस्ते.html"
    console = io.TextIOWrapper(io.BytesIO(), encoding=encoding)  # strict, like a Windows console
    monkeypatch.setattr(sys, "stdout", console)
    with loopback_bot({}) as bot:
        assert cli.main(["check-agent", bot.url, "--timeout", "60", "--out", str(out)]) == 0
    assert out.exists()


def test_real_reference_agent_is_ready(tmp_path: Path):
    """End to end: `python -m vaa_reference_agent` and `vaa check-agent`, both as real processes."""
    env = {**os.environ, "AGENT_HOST": "127.0.0.1", "AGENT_PORT": "0"}
    code = (
        "from vaa_reference_agent import server\n"
        "make = server.make_server\n"
        "def show_port(host, port):\n"
        "    s = make(host, port)\n"
        "    print(s.server_address[1], flush=True)\n"
        "    return s\n"
        "server.make_server = show_port\n"
        "import runpy; runpy.run_module('vaa_reference_agent', run_name='__main__')\n"
    )
    agent = subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert agent.stdout is not None
        port = int(agent.stdout.readline())
        done = subprocess.run(
            [sys.executable, "-m", "vaa.cli", "check-agent", f"http://localhost:{port}/"],
            env={**env, "PYTHONIOENCODING": "cp1252"},
            cwd=tmp_path,
            capture_output=True,
            timeout=60,
        )
    finally:
        agent.kill()
        agent.communicate()
    assert done.returncode == 0, done.stdout
    assert done.stdout.startswith("Ready to test · 5 of 5 checks passed".encode("cp1252"))
    assert (tmp_path / "reports" / "check-agent.html").exists()


def test_following_the_advice_fixes_a_broken_bot():
    broken: dict[str, dict[str, Any]] = {
        "health": {"status": 404},
        "reset": {"raw": "done"},
        "turn2": {"remove": ["end_call"]},
        "turn3": {"mode": "hang"},
    }
    # the step each row's advice is about, applied one at a time as a bot's owner would
    advice = {"health": "health", "reset": "reset", "format": "turn2", "time": "turn3"}
    with loopback_bot(broken) as bot:
        result = check_agent(PatientClient(bot))
    for key, step in advice.items():
        assert _row(result, key).state.value == "fix"
        assert _row(result, key).how_to_fix
        del broken[step]
        with loopback_bot(broken) as bot:
            result = check_agent(PatientClient(bot))
        assert _row(result, key).state.value != "fix"
    assert result.ready
