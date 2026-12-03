import json
import uuid

import pytest

from voice_agent_audit.service.tracing import (
    CompositeTracer, LangfuseTracer, LangSmithTracer, NoopTracer, get_tracer)

KEY = "ls-secret-key-123"
KW = dict(name="chat", model="m1", input="hi", output="yo", usage={"input_tokens": 3, "output_tokens": 5},
          latency_s=0.5, metadata={"k": "v"})


def _capture(status=200):
    calls = []

    def post(url, payload, headers):
        calls.append((url, payload, headers))
        return status
    return calls, post


def test_request_shape():
    calls, post = _capture()
    t = LangSmithTracer(KEY, "https://x.example/", "proj", post=post, background=False)
    t.record(**KW)
    url, body, headers = calls[0]
    assert url == "https://x.example/runs"
    assert headers == {"x-api-key": KEY}
    uuid.UUID(body["id"])
    assert body["name"] == "chat" and body["run_type"] == "llm"
    assert body["inputs"] == {"input": "hi"} and body["outputs"] == {"output": "yo"}
    assert body["start_time"].endswith("Z") and body["end_time"].endswith("Z")
    assert body["start_time"] < body["end_time"]
    assert body["session_name"] == "proj"
    assert body["extra"]["metadata"] == {"k": "v", "model": "m1", "input_tokens": 3, "output_tokens": 5}
    assert t.last_status == 200 and t.failures == 0


def test_key_not_in_body():
    calls, post = _capture()
    LangSmithTracer(KEY, post=post, background=False).record(**KW)
    assert KEY not in json.dumps(calls[0][1])


def test_swallows_exception_and_500():
    def boom(*_):
        raise RuntimeError("net down")
    t = LangSmithTracer(KEY, post=boom, background=False)
    t.record(**KW)
    assert t.failures == 1 and t.last_status is None
    calls, post = _capture(500)
    t2 = LangSmithTracer(KEY, post=post, background=False)
    t2.record(**KW)
    assert t2.failures == 1 and t2.last_status == 500


def test_background_sends():
    calls, post = _capture()
    t = LangSmithTracer(KEY, post=post, background=True)
    t.record(**KW)
    for _ in range(100):
        if calls:
            break
        import time
        time.sleep(0.02)
    assert len(calls) == 1


def test_composite_fanout_one_raises():
    class Bad:
        def record(self, **_):
            raise RuntimeError("x")
    calls, post = _capture()
    good = LangSmithTracer(KEY, post=post, background=False)
    c = CompositeTracer([Bad(), good])
    assert c.enabled
    c.record(**KW)
    assert len(calls) == 1


def _env(monkeypatch, **kw):
    for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "LANGFUSE_BASE_URL",
              "LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT", "LANGSMITH_TRACING"):
        monkeypatch.delenv(k, raising=False)
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


LF = dict(LANGFUSE_PUBLIC_KEY="pk", LANGFUSE_SECRET_KEY="sk")


def test_selection_matrix(monkeypatch):
    _env(monkeypatch)
    assert isinstance(get_tracer(), NoopTracer)
    _env(monkeypatch, **LF)
    assert isinstance(get_tracer(), LangfuseTracer)
    _env(monkeypatch, LANGSMITH_API_KEY=KEY)
    t = get_tracer()
    assert isinstance(t, LangSmithTracer)
    assert t.url == "https://api.smith.langchain.com/runs" and t.project == "voice-agent-audit"
    _env(monkeypatch, LANGSMITH_API_KEY=KEY, **LF)
    t = get_tracer()
    assert isinstance(t, CompositeTracer) and t.enabled
    assert {type(x) for x in t.tracers} == {LangSmithTracer, LangfuseTracer}
    _env(monkeypatch, LANGSMITH_API_KEY=KEY, LANGSMITH_TRACING="false")
    assert isinstance(get_tracer(), NoopTracer)
    _env(monkeypatch, LANGSMITH_API_KEY=KEY, LANGSMITH_TRACING="false", **LF)
    assert isinstance(get_tracer(), LangfuseTracer)


def test_endpoint_and_project_env(monkeypatch):
    _env(monkeypatch, LANGSMITH_API_KEY=KEY, LANGSMITH_ENDPOINT="https://eu.example", LANGSMITH_PROJECT="p")
    t = get_tracer()
    assert t.url == "https://eu.example/runs" and t.project == "p"
