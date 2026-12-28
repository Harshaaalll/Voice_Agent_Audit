"""Write evals/datasets/check_agent_cases.jsonl: synthetic bot behaviours for testing `vaa check-agent`.

Usage:  uv run python scripts/make_check_agent_cases.py

Each case says how a made-up bot behaves and which state each of the five checks must get. The expected states follow
from the fault we put in, by the written rules in `expected()`; this script never imports the checker, so the checker
cannot mark its own homework. Seeded: the same code always writes the same bytes.

A behaviour lists only the steps (health, reset, turn1..turn3) where the bot differs from a healthy one. Step keys:
  mode      how the connection behaves (default "reply"), see the lists of modes below
  status    HTTP status (default 200)          delay   time to answer, as a share of the time limit (default 0)
  set       fields to change in the healthy JSON reply         remove  fields to leave out
  raw       the whole body as text    b64   the whole body as base64    repeat  [prefix, unit, count, suffix]
"""

from __future__ import annotations

import base64
import json
import random
from collections.abc import Iterable
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parents[1] / "evals" / "datasets" / "check_agent_cases.jsonl"
SEED = 21
TWO_FAULT_CASES = 230
MIXED_CASES = 530

Step = dict[str, Any]
Behaviour = dict[str, Step]

# ---------- what one step can do, sorted by what it means under the contract ----------

NOT_2XX = (301, 302, 303, 307, 308, 400, 401, 403, 404, 405, 408, 409, 413, 415, 422, 429, 500, 501, 502, 503, 504)
NO_REPLY_MODES = (
    "rst",  # connection reset
    "close",  # closed without a reply
    "truncated",  # body shorter than its Content-Length
    "garbage",  # not HTTP
    "chunk_cut",  # chunked, closed before the last chunk
    "chunk_bad_size",  # chunk size is not a number
    "chunk_negative_cut",  # chunk size -1, then a short body
    "chunk_huge_cut",  # chunk size of many gigabytes, then a short body
    "header_line_huge",  # one header of 70 kB
    "headers_many",  # 150 headers
    "headers_flood",  # megabytes of headers
)
NO_REPLY: list[Step] = [{"mode": m} for m in NO_REPLY_MODES]
TOO_SLOW_MODES = (
    "hang",  # accepts, then silence
    "stall_in_headers",  # silence in the middle of a header
    "stall_length",  # Content-Length, then silence
    "stall_no_length",  # headers without a length, then silence
    "stall_mid_body",  # half the body, then silence
    "stall_chunked",  # says chunked, then silence
    "stall_mid_chunk",  # half a chunk, then silence
    "drip_headers",  # a byte at a time, for ever
    "drip_body",
)
TOO_SLOW: list[Step] = [*({"mode": m} for m in TOO_SLOW_MODES), {"delay": 1.5}]
# a complete reply that is far over 1 MB
FLOOD: list[Step] = [{"mode": m} for m in ("flood_no_length", "flood_chunked", "flood_chunk_huge", "flood_negative")]
# other correct ways to send the same reply
GOOD_FRAMING: list[Step] = [
    {"mode": m} for m in ("chunked", "chunked_small", "chunked_trailer", "until_close", "http10", "continue_first")
]

# broken for any JSON endpoint
BAD_BODIES: list[Step] = [
    {"raw": ""},
    {"raw": " \n\t"},
    {"raw": "ok"},
    {"raw": "<html><body>It works!</body></html>"},
    {"raw": "null"},
    {"raw": "true"},
    {"raw": "42"},
    {"raw": '"ok"'},
    {"raw": "[]"},
    {"raw": "{}"},
    {"raw": "{"},
    {"b64": base64.b64encode(b'{"ok": true, "agent_utterance": "caf\xe9"}').decode()},  # Latin-1, not UTF-8
    {"b64": base64.b64encode('{"ok": true}'.encode("utf-16")).decode()},
    {"b64": base64.b64encode(b"\x1f\x8b\x08\x00\x00\x00\x00\x00").decode()},  # looks like gzip
    {"repeat": ["", "[", 100_000, ""]},
    {"repeat": ["", "[", 5_000, "1" + "]" * 5_000]},
    {"repeat": ['{"a":', '{"a":', 3_000, "1" + "}" * 3_001]},
    {"repeat": ['{"ok": true, "pad": "', "x", 1_100_000, '"}']},
]

BAD_RESET: list[Step] = [
    *BAD_BODIES,
    *FLOOD,
    *({"set": {"ok": v}} for v in (False, None, "true", "yes", "", 1, 0, 1.0, [], [True], {}, {"ok": True})),
    {"raw": '{"OK": true}'},
    {"raw": "{'ok': true}"},
    {"raw": '{"ok": True}'},
    {"raw": '{"ok": true,}'},
    {"raw": '{"ok": true} {"ok": true}'},
    {"raw": '[{"ok": true}]'},
    {"raw": '{"ok": true, "took": NaN}'},
    {"raw": '{"ok": true, "took": 1e999}'},
    {"raw": '{"ok": true, "ok": false}'},
]
GOOD_RESET: list[Step] = [
    *GOOD_FRAMING,
    {"set": {"conversation_id": "abc", "took_ms": 3}},
    {"raw": '\n{ "ok" : true }\n'},
    {"status": 201},
    {"status": 202},
    {"delay": 0.5},
    {"delay": 1.0},
]


def _each(field: str, *values: Any) -> list[Step]:
    """One step per value: the usual reply with `field` set to that value."""
    return [{"set": {field: value}} for value in values]


BAD_FIELDS: dict[str, list[Step]] = {
    "agent_utterance": [
        {"remove": ["agent_utterance"]},
        *_each("agent_utterance", None, True, 7, 1.5, [], ["Namaste"], {}, {"text": "Namaste"}),
    ],
    "end_call": [
        {"remove": ["end_call"]},
        *_each("end_call", None, "true", "false", "", 0, 1, 1.0, [], {}, {"value": False}),
    ],
    "latency_ms": [
        {"remove": ["latency_ms"]},
        *_each("latency_ms", None, "12", "12 ms", "", True, False, -1, -0.5, -1e-9, [], [12], {}),
    ],
    "tool_calls": [
        {"remove": ["tool_calls"]},
        *_each("tool_calls", None, {}, "", "none", 0, False, [None], ["end_call"], [1], [[]], [{}]),
        *(
            {"set": {"tool_calls": [{"name": v, "args": {}}]}}
            for v in (None, "", 5, True, ["end_call"], {"id": "end_call"})
        ),
        *(
            {"set": {"tool_calls": [{"name": "end_call", "args": v}]}}
            for v in (None, "", "{}", [], [{"outcome": "done"}], 3, False)
        ),
        {"set": {"tool_calls": [{"args": {}}]}},
        {"set": {"tool_calls": [{"name": "end_call"}]}},
        {"set": {"tool_calls": [{"name": "end_call", "result": "done"}]}},
        {"set": {"tool_calls": [{"function": "end_call", "arguments": {}}]}},
        {"set": {"tool_calls": [{"name": "lookup_account", "args": {}}, {"name": "end_call"}]}},
        {"set": {"tool_calls": [{"name": "lookup_account", "args": {}}, None]}},
        {"set": {"tool_calls": [{"name": "", "args": None}]}},
    ],
}


def _turn_text(latency: str = "12", extra: str = "") -> str:
    return f'{{"agent_utterance": "Namaste", "tool_calls": [], "end_call": false, "latency_ms": {latency}{extra}}}'


BAD_TURN_BODIES: list[Step] = [
    *BAD_BODIES,
    *FLOOD,
    {
        "repeat": [
            '{"agent_utterance": "ji", "end_call": false, "latency_ms": 1, "tool_calls": [{}',
            ", {}",
            200_000,
            "]}",
        ]
    },
    {"raw": _turn_text().replace("Namaste", "Namaste \\ud83d")},
    {"raw": _turn_text().replace("[]", '[{"name": "end\\udc00", "args": {}}]')},
    {"raw": _turn_text("NaN")},
    {"raw": _turn_text("Infinity")},
    {"raw": _turn_text("-Infinity")},
    {"raw": _turn_text("1e999")},
    {"raw": _turn_text("1" + "0" * 400)},
    {"raw": _turn_text("1" + "0" * 5000)},
    {"raw": _turn_text("012")},
    {"raw": _turn_text(extra=', "score": NaN')},
    {"raw": _turn_text(extra=', "scores": [1, -1e999]')},
    {"raw": _turn_text(extra=",")},
    {"raw": _turn_text()[:-1]},
    {"raw": _turn_text() + " done"},
    {"raw": _turn_text() + "\n" + _turn_text()},
    {"raw": f"[{_turn_text()}]"},
    {"raw": f'{{"data": {_turn_text()}}}'},
    {"raw": f"data: {_turn_text()}\n\n"},
    {"raw": f"```json\n{_turn_text()}\n```"},
    {"raw": _turn_text().replace('"', "'")},
    {"raw": _turn_text().replace("false", "False")},
    {"raw": _turn_text().replace("agent_utterance", "Agent_Utterance")},
    {"raw": _turn_text().replace("end_call", "endCall")},
    {"raw": _turn_text(extra=', "end_call": "no"')},
    {"raw": _turn_text().replace("Namaste", "Nama\nste")},
]

GOOD_TURN: list[Step] = [
    *GOOD_FRAMING,
    {"raw": _turn_text().replace("Namaste", "Namaste \\ud83d\\ude4f")},
    *(
        {"set": {"agent_utterance": v}}
        for v in (
            "",
            "Ji.",
            "नमस्ते, क्या मेरी बात रवि जी से हो रही है?",
            "Rs 4,250 due hai 🙏",
            'He said "ok" \\ <b>bye</b>',
            "line one\nline two",
            "true",
        )
    ),
    {"repeat": ['{"tool_calls": [], "end_call": false, "latency_ms": 1, "agent_utterance": "', "ha ", 100_000, '"}']},
    *({"set": {"latency_ms": v}} for v in (0, 0.25, 4000, 10**15, 1e-9)),
    {"set": {"end_call": True}},
    {"set": {"end_call": True, "tool_calls": [{"name": "end_call", "args": {"outcome": "done"}}]}},
    *_each(
        "tool_calls",
        [{"name": "lookup_account", "args": {"loan_id": "SF-LN-0001"}}],
        [{"name": "lookup_account", "args": {}, "result": None}],
        [{"name": "lookup_account", "args": {}, "result": {"amount_due": 4250}}],
        [{"name": "lookup_account", "args": {}, "result": [1, 2.5, "three"]}],
        [{"name": "record_promise", "args": {"date": "2026-01-05", "amount": 4250.5, "tags": [{"a": None}]}}],
        [{"name": "lookup_account", "args": {}}, {"name": "end_call", "args": {"outcome": "done"}}],
        [{"name": "x", "args": {"n": i}} for i in range(50)],
        [{"name": "खाता", "args": {"": ""}, "id": "call_1", "type": "function"}],
    ),
    *_each("extra", None, "note", 5, [], {"end_call": "maybe"}, False),
    {"set": {"conversation_id": "abc", "model": "demo", "usage": {"tokens": 12}}},
    {"raw": _turn_text("1.2e1")},
    {"raw": "\r\n  " + _turn_text().replace(", ", ",\n  ") + "\r\n"},
    {"raw": _turn_text().replace("Namaste", "\\u0928\\u092e")},
    {"raw": _turn_text(extra=', "tree": ' + "[" * 20 + "]" * 20)},
    *({"status": s} for s in (201, 202, 203)),
    *({"delay": d} for d in (0.1, 0.5, 0.9, 1.0)),
]

BAD_HEALTH: list[Step] = [*({"status": s} for s in (201, 202, 204, *NOT_2XX)), *NO_REPLY, *TOO_SLOW]
GOOD_HEALTH: list[Step] = [
    *GOOD_FRAMING,
    *FLOOD,
    {"raw": ""},
    {"raw": "ok"},
    {"raw": "<h1>Healthy</h1>"},
    {"raw": '{"status": "down"}'},
    {"b64": base64.b64encode(b"\xff\xfe\x00").decode()},
    {"repeat": ["", "x", 1_100_000, ""]},
    {"delay": 0.5},
    {"delay": 1.0},
]
DOWN: list[Step] = [{"mode": "refused"}, {"mode": "connect_timeout"}]

NO_ANSWER: list[Step] = [*({"status": s} for s in NOT_2XX), *NO_REPLY]
BAD_FORMAT: list[Step] = [*(step for steps in BAD_FIELDS.values() for step in steps), *BAD_TURN_BODIES]

# kind of step -> the ways to be that kind
HEALTH = {"ok": GOOD_HEALTH, "bad": BAD_HEALTH, "down": DOWN}
RESET = {"ok": GOOD_RESET, "bad": [*BAD_RESET, *({"status": s} for s in NOT_2XX), *NO_REPLY, *TOO_SLOW]}
TURN = {"valid": GOOD_TURN, "invalid": BAD_FORMAT, "no_answer": NO_ANSWER, "timeout": TOO_SLOW}


def expected(health: str = "ok", reset: str = "ok", turns: Iterable[str] = ("valid",) * 3) -> dict[str, Any]:
    """The rules of the check, written from the spec. Arguments are kinds of step, as in the tables above."""
    if health == "down":
        states = {"health": "fix", **dict.fromkeys(("reset", "answers", "format", "time"), "not_checked")}
        return {**states, "ready": False}
    sent = list(turns)
    if "timeout" in sent:  # nothing is sent after a message timed out
        sent = sent[: sent.index("timeout") + 1]
    received = sent.count("valid") + sent.count("invalid")
    states = {
        "health": "pass" if health == "ok" else "fix",
        "reset": "pass" if reset == "ok" else "fix",
        "answers": "pass" if received == 3 else "fix",
        "format": "fix" if "invalid" in sent else "pass" if received == 3 else "not_checked",
        "time": "fix" if "timeout" in sent else "pass" if received == 3 else "not_checked",
    }
    return {**states, "ready": all(state == "pass" for state in states.values())}


def _key(behaviour: Behaviour) -> str:
    return json.dumps(behaviour, sort_keys=True)


def _loose_key(behaviour: Behaviour) -> str:
    """The same for two bots that differ only in which message the faults are on."""
    turns = sorted(json.dumps(step, sort_keys=True) for name, step in behaviour.items() if name.startswith("turn"))
    return json.dumps([behaviour.get("health"), behaviour.get("reset"), turns], sort_keys=True)


def make_cases() -> list[dict[str, Any]]:
    rng = random.Random(SEED)
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    seen_loose: set[str] = set()

    def add(family: str, behaviour: Behaviour, states: dict[str, Any], *, new_even_loosely: bool = False) -> None:
        if _key(behaviour) in seen or (new_even_loosely and _loose_key(behaviour) in seen_loose):
            return
        seen.add(_key(behaviour))
        seen_loose.add(_loose_key(behaviour))
        case_id = f"ca-{len(cases) + 1:04d}"
        cases.append({"id": case_id, "synthetic": True, "family": family, "behaviour": behaviour, "expected": states})

    add("healthy", {}, expected())
    for kind, steps in HEALTH.items():
        for step in steps:
            add("healthy" if kind == "ok" else "health", {"health": step}, expected(health=kind))
    for kind, steps in RESET.items():
        for step in steps:
            add("healthy" if kind == "ok" else "reset", {"reset": step}, expected(reset=kind))
    families = {"valid": "healthy", "invalid": "format", "no_answer": "answers", "timeout": "time"}
    for kind, steps in TURN.items():
        for step in steps:
            for number in (1, 2, 3):
                turns = ["valid"] * 3
                turns[number - 1] = kind
                add(families[kind], {f"turn{number}": step}, expected(turns=turns))

    # two different fields wrong in the same reply
    wanted = len(cases) + TWO_FAULT_CASES
    while len(cases) < wanted:
        first, second = rng.sample(sorted(BAD_FIELDS), 2)
        both: Step = {}
        for fault in (rng.choice(BAD_FIELDS[first]), rng.choice(BAD_FIELDS[second])):
            if "set" in fault:
                both["set"] = {**both.get("set", {}), **fault["set"]}
            else:
                both["remove"] = sorted([*both.get("remove", []), *fault["remove"]])
        number = rng.randint(1, 3)
        turns = ["valid"] * 3
        turns[number - 1] = "invalid"
        add("format_two_fields", {f"turn{number}": both}, expected(turns=turns), new_even_loosely=True)

    # faults in two or more different steps of the same check
    wanted = len(cases) + MIXED_CASES
    while len(cases) < wanted:
        behaviour: Behaviour = {}
        health = rng.choices(("ok", "bad"), (3, 1))[0]
        reset = rng.choices(("ok", "bad"), (2, 1))[0]
        if health == "bad":
            behaviour["health"] = rng.choice(HEALTH["bad"])
        if reset == "bad":
            behaviour["reset"] = rng.choice(RESET["bad"])
        faults = len(behaviour)
        turns = []
        for number in (1, 2, 3):
            kind = rng.choices(("healthy", "valid", "invalid", "no_answer", "timeout"), (4, 2, 4, 3, 1))[0]
            turns.append("valid" if kind == "healthy" else kind)
            if kind != "healthy":
                behaviour[f"turn{number}"] = rng.choice(TURN[kind])
                faults += kind != "valid"
            if kind == "timeout":
                break
        if faults >= 2:
            add("mixed", behaviour, expected(health, reset, turns), new_even_loosely=True)
    return cases


def render(cases: Iterable[dict[str, Any]]) -> bytes:
    """One JSON object per line, ASCII only and LF line ends, so the bytes are the same on every system."""
    return "".join(json.dumps(case) + "\n" for case in cases).encode("ascii")


def main() -> None:
    cases = make_cases()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(render(cases))
    families: dict[str, int] = {}
    for case in cases:
        families[case["family"]] = families.get(case["family"], 0) + 1
    loose = len({_loose_key(case["behaviour"]) for case in cases})
    print(f"{len(cases)} synthetic cases ({loose} when the message number is ignored) -> {OUT}")
    for family, count in families.items():
        print(f"  {family}: {count}")


if __name__ == "__main__":
    main()
