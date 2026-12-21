"""Tracing. Ported to `vaa.observability.tracing` (V1.1); re-exported here for legacy callers.

Langfuse: one test trace was accepted by a live project (see README). LangSmith: unit-tested request
shape only, NOT verified against a live LangSmith project. Run `vaa trace-check` with real keys to verify.
"""
from vaa.observability.tracing import (  # noqa: F401
    CompositeTracer, LangfuseTracer, LangSmithTracer, NoopTracer, _iso, _latency, _tokens, get_tracer,
)
