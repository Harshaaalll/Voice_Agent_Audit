"""vaa.observability.tracing: payload shapes and never-raise behaviour, with injected fake posts."""

from __future__ import annotations

from typing import Any

import pytest

from vaa.observability import CompositeTracer, LangfuseTracer, LangSmithTracer, NoopTracer, get_tracer

pytestmark = pytest.mark.unit

KW: dict[str, Any] = {
    "name": "turn",
    "model": "m",
    "input": "hi",
    "output": "ok",
    "usage": {"input_tokens": 3, "output_tokens": 2},
    "latency_s": 0.5,
}

ENV = [
    "LANGSMITH_API_KEY",
    "LANGSMITH_TRACING",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
]


@pytest.fixture
def clean_env(monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_noop_by_default(clean_env):
    assert isinstance(get_tracer(), NoopTracer)


def test_both_configured_gives_composite(clean_env):
    clean_env.setenv("LANGSMITH_API_KEY", "ls-test")
    clean_env.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    clean_env.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    assert isinstance(get_tracer(), CompositeTracer)


def test_langsmith_tracing_false_disables(clean_env):
    clean_env.setenv("LANGSMITH_API_KEY", "ls-test")
    clean_env.setenv("LANGSMITH_TRACING", "false")
    assert isinstance(get_tracer(), NoopTracer)


def test_langfuse_batch_shape():
    sent: list[tuple[str, dict[str, Any], Any]] = []

    def post(url: str, payload: dict[str, Any], auth: Any) -> int:
        sent.append((url, payload, auth))
        return 207

    t = LangfuseTracer("https://lf.example/", "pk", "sk", post=post, background=False)
    t.record(**KW)
    url, payload, auth = sent[0]
    assert url == "https://lf.example/api/public/ingestion" and auth == ("pk", "sk")
    types = [e["type"] for e in payload["batch"]]
    assert types == ["trace-create", "generation-create"]
    assert payload["batch"][1]["body"]["usage"] == {"input": 3, "output": 2, "unit": "TOKENS"}
    assert t.failures == 0 and t.last_status == 207


def test_langsmith_url_and_key_header():
    seen: dict[str, Any] = {}

    def post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> int:
        seen.update(url=url, headers=headers, payload=payload)
        return 200

    t = LangSmithTracer("ls-key", endpoint="https://ls.example/runs/", post=post, background=False)
    t.record(**KW, trace_id="abc")
    assert seen["url"] == "https://ls.example/runs"
    assert seen["headers"] == {"x-api-key": "ls-key"}
    assert seen["payload"]["extra"]["metadata"]["trace_id"] == "abc"
    assert "ls-key" not in str(seen["payload"])


def test_failures_are_counted_not_raised():
    def boom(*_: Any) -> int:
        raise RuntimeError("down")

    t = LangfuseTracer("h", "pk", "sk", post=boom, background=False)
    t.record(**KW)
    t.record(name="missing fields")  # bad kwargs: counted, never raised
    assert t.failures == 2 and t.last_status is None
    bad = LangfuseTracer("h", "pk", "sk", post=lambda *a: 500, background=False)
    bad.record(**KW)
    assert bad.failures == 1


def test_bad_latency_is_zero_not_error():
    t = LangSmithTracer("k", post=lambda *a: 200, background=False)
    p = t.build_run(**{**KW, "latency_s": float("nan")})
    assert p["start_time"] == p["end_time"]
