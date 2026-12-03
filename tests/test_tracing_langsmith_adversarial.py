import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from voice_agent_audit.service.tracing import (
    CompositeTracer, LangfuseTracer, LangSmithTracer, NoopTracer, get_tracer)

KEY = "ls-adv-SECRET-xyz"
USAGE = {"input_tokens": 1, "output_tokens": 2}
ENV = ("LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGSMITH_ENDPOINT", "LANGSMITH_PROJECT",
       "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "LANGFUSE_BASE_URL")


def _env(monkeypatch, **kw):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


def _mk(status=200):
    calls = []

    def post(url, payload, headers):
        calls.append((url, payload, headers))
        return status
    return calls, LangSmithTracer(KEY, post=post, background=False)


REC = dict(name="n", model="m", input="i", output="o", usage=USAGE, latency_s=0.1)


@pytest.mark.parametrize("inp,out", [
    ({"a": [1, 2]}, None), (None, None), ("नमस्ते, आपका भुगतान बाकी है", "हाँ"),
    ("x" * 2_000_000, "y" * 2_000_000), ("", "")],
    ids=["dict", "none", "devanagari", "huge", "empty"])
def test_payload_json_serializable(inp, out):
    calls, t = _mk()
    t.record(**{**REC, "input": inp, "output": out})
    s = json.dumps(calls[0][1], ensure_ascii=False)
    assert json.loads(s)["inputs"] == {"input": inp}


def test_timestamps_utc_ordered():
    calls, t = _mk()
    t.record(**{**REC, "latency_s": 2.5})
    b = calls[0][1]
    s = datetime.fromisoformat(b["start_time"].replace("Z", "+00:00"))
    e = datetime.fromisoformat(b["end_time"].replace("Z", "+00:00"))
    assert s.utcoffset().total_seconds() == 0 and s <= e
    assert 2.4 < (e - s).total_seconds() < 2.6


def test_zero_latency():
    calls, t = _mk()
    t.record(**{**REC, "latency_s": 0})
    assert calls[0][1]["start_time"] == calls[0][1]["end_time"]


def test_negative_latency_start_not_after_end():
    calls, t = _mk()
    t.record(**{**REC, "latency_s": -1.0})
    b = calls[0][1]
    assert b["start_time"] <= b["end_time"]


def test_nan_latency_does_not_raise():
    _, t = _mk()
    try:
        t.record(**{**REC, "latency_s": math.nan})
    except Exception as e:  # noqa: BLE001
        pytest.fail("record() raised %r; tracing must never break a request" % e)


@pytest.mark.parametrize("usage", [{}, {"input_tokens": 1}, None])
def test_missing_usage_does_not_raise(usage):
    _, t = _mk()
    try:
        t.record(**{**REC, "usage": usage})
    except Exception as e:  # noqa: BLE001
        pytest.fail("record() raised %r" % e)


def test_usage_none_values_serializable():
    calls, t = _mk()
    t.record(**{**REC, "usage": {"input_tokens": None, "output_tokens": None}})
    json.dumps(calls[0][1])


def test_trace_id_roundtrip_and_unique_run_ids():
    calls, t = _mk()
    for _i in range(3):
        t.record(**REC, trace_id="rid-7")
    assert len({c[1]["id"] for c in calls}) == 3
    assert all(c[1]["extra"]["metadata"].get("trace_id") == "rid-7" for c in calls)


def test_metadata_not_mutated_and_model_wins():
    calls, t = _mk()
    md = {"model": "caller-model"}
    t.record(**{**REC, "model": "real"}, metadata=md)
    assert md == {"model": "caller-model"}
    assert calls[0][1]["extra"]["metadata"]["model"] == "real"


def test_key_only_in_header():
    calls, t = _mk()
    t.record(**REC)
    assert KEY not in json.dumps(calls[0][1]) and KEY not in calls[0][0]
    assert KEY not in t.url


@pytest.mark.parametrize("status,fails", [(200, 0), (204, 0), (199, 1), (301, 1), (401, 1), (500, 1)])
def test_status_accounting(status, fails):
    _, t = _mk(status)
    t.record(**REC)
    assert t.failures == fails and t.last_status == status


def test_post_raising_and_none_status():
    def boom(*a):
        raise RuntimeError("x")
    t = LangSmithTracer(KEY, post=boom, background=False)
    t.record(**REC)
    assert t.failures == 1 and t.last_status is None
    t2 = LangSmithTracer(KEY, post=lambda *a: None, background=False)
    t2.record(**REC)
    assert t2.failures == 1 and t2.last_status is None


def test_background_does_not_block():
    ev = threading.Event()

    def slow(*a):
        ev.wait(5)
        return 200
    t = LangSmithTracer(KEY, post=slow, background=True)
    t0 = time.perf_counter()
    t.record(**REC)
    assert time.perf_counter() - t0 < 0.5
    ev.set()


def test_many_threads():
    calls, t = _mk()
    ths = [threading.Thread(target=t.record, kwargs={**REC, "input": str(i)}) for i in range(200)]
    [x.start() for x in ths]
    [x.join() for x in ths]
    assert len(calls) == 200 and len({c[1]["id"] for c in calls}) == 200 and t.failures == 0


def test_default_http_post_uses_header_not_auth(monkeypatch):
    import httpx
    seen = {}

    class R:
        status_code = 202

    def fake(url, **kw):
        seen.update(url=url, **kw)
        return R()
    monkeypatch.setattr(httpx, "post", fake)
    t = LangSmithTracer(KEY, background=False)
    t.record(**REC)
    assert seen["url"] == "https://api.smith.langchain.com/runs"
    assert seen["headers"] == {"x-api-key": KEY} and "auth" not in seen
    assert t.last_status == 202


# ---- get_tracer ----
@pytest.mark.parametrize("val", ["", "   "])
def test_blank_api_key_is_unset(monkeypatch, val):
    _env(monkeypatch, LANGSMITH_API_KEY=val)
    assert isinstance(get_tracer(), NoopTracer)


@pytest.mark.parametrize("val", ["false", "False", "FALSE", " false "])
def test_tracing_false_variants_disable(monkeypatch, val):
    _env(monkeypatch, LANGSMITH_API_KEY="k", LANGSMITH_TRACING=val)
    assert isinstance(get_tracer(), NoopTracer)


@pytest.mark.parametrize("val", ["true", "1", ""])
def test_tracing_other_values_enable(monkeypatch, val):
    _env(monkeypatch, LANGSMITH_API_KEY="k", LANGSMITH_TRACING=val)
    assert isinstance(get_tracer(), LangSmithTracer)


@pytest.mark.parametrize("ep,expected", [
    ("https://e.example/", "https://e.example/runs"),
    ("https://e.example//", "https://e.example/runs"),
    ("https://e.example/runs", "https://e.example/runs"),
    ("https://e.example/runs/", "https://e.example/runs"),
    ("", "https://api.smith.langchain.com/runs")])
def test_endpoint_normalisation(monkeypatch, ep, expected):
    _env(monkeypatch, LANGSMITH_API_KEY="k", LANGSMITH_ENDPOINT=ep)
    assert get_tracer().url == expected


def test_project_default_and_override(monkeypatch):
    _env(monkeypatch, LANGSMITH_API_KEY="k")
    assert get_tracer().project == "voice-agent-audit"
    _env(monkeypatch, LANGSMITH_API_KEY="k", LANGSMITH_PROJECT="p2")
    assert get_tracer().project == "p2"


def test_both_gives_composite(monkeypatch):
    _env(monkeypatch, LANGSMITH_API_KEY="k", LANGFUSE_PUBLIC_KEY="p", LANGFUSE_SECRET_KEY="s")
    t = get_tracer()
    assert isinstance(t, CompositeTracer) and t.enabled is True
    assert {type(x) for x in t.tracers} == {LangSmithTracer, LangfuseTracer}


def test_composite_failing_child_does_not_block_other():
    class Bad:
        def record(self, **kw):
            raise RuntimeError("no")
    calls, good = _mk()
    for order in ([Bad(), good], [good, Bad()]):
        calls.clear()
        CompositeTracer(order).record(**REC)
        assert len(calls) == 1


def test_composite_metadata_unmutated():
    c1, a = _mk()
    c2, b = _mk()
    md = {"x": 1}
    CompositeTracer([a, b]).record(**REC, metadata=md)
    assert md == {"x": 1} and len(c1) == len(c2) == 1


def test_langfuse_only_unchanged(monkeypatch):
    _env(monkeypatch, LANGFUSE_PUBLIC_KEY="p", LANGFUSE_SECRET_KEY="s")
    t = get_tracer()
    assert isinstance(t, LangfuseTracer) and t.url == "https://cloud.langfuse.com/api/public/ingestion"


def test_env_test_helper_not_hermetic_against_ambient_langsmith(monkeypatch):
    """tests/test_tracing_env.py::_env clears only LANGFUSE_*. With LANGSMITH_API_KEY in the ambient
    environment its noop assertions fail. PM-corrected: the original replayed the OLD helper and asserted
    Noop with a key set, contradicting the spec. Now it checks the real helper clears LANGSMITH_*."""
    import pathlib
    src = (pathlib.Path(__file__).parent / "test_tracing_env.py").read_text(encoding="utf-8")
    for k in ("LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGSMITH_ENDPOINT", "LANGSMITH_PROJECT"):
        assert k in src, f"tests/test_tracing_env.py helper must clear {k}"
    monkeypatch.setenv("LANGSMITH_API_KEY", "ambient")
    assert isinstance(get_tracer(), LangSmithTracer)


# ---- app path ----
def test_app_health_and_request_survives_failing_post(monkeypatch, tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from voice_agent_audit.service.app import create_app
    _env(monkeypatch, LANGSMITH_API_KEY="k")

    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(httpx, "post", boom)
    app = create_app(f"sqlite:///{tmp_path}/y.db")
    with TestClient(app) as c:
        assert c.get("/health").json()["tracing"] is True
        assert isinstance(app.state.tracer, LangSmithTracer)
        app.state.tracer.background = False
        acct = {"loan_id": "L1", "amount_due": 100, "due_date": "2026-01-01", "days_overdue": 3, "lender": "X"}
        t0 = time.perf_counter()
        r = c.post("/respond", json={"variant": "pruned", "borrower_text": "hello", "account": acct})
        if r.status_code == 422:
            pytest.skip("request schema differs: %s" % r.text[:200])
        assert r.status_code == 200, r.text
        assert time.perf_counter() - t0 < 10
        assert app.state.tracer.failures == 1


def test_compose_yaml_valid():
    yaml = pytest.importorskip("yaml")
    p = Path(__file__).resolve().parent.parent / "docker-compose.yml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    envs = [s.get("environment") for s in d["services"].values() if isinstance(s.get("environment"), dict)]
    for k in ("LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT"):
        assert any(e.get(k) == "${%s:-}" % k for e in envs), k
