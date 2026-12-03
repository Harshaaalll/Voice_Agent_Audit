"""Tracing. Noop by default. LangfuseTracer posts to Langfuse's REST ingestion endpoint.
LangSmithTracer posts a run to LangSmith's REST `/runs` endpoint (httpx, no SDK). If both are
configured, CompositeTracer fans out to both.

Langfuse: one test trace was accepted by a live project (see README). LangSmith: unit-tested request
shape only, NOT verified against a live LangSmith project. Run `vaa trace-check` with real keys to verify.
"""
from __future__ import annotations
import math
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _latency(latency_s) -> float:
    try:
        v = float(latency_s)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) and v > 0 else 0.0


def _tokens(usage, key):
    return (usage or {}).get(key, 0) if isinstance(usage, dict) else 0


class NoopTracer:
    enabled = False

    def record(self, **_):
        return None


class LangfuseTracer:
    enabled = True

    def __init__(self, host: str, public_key: str, secret_key: str, post=None, background: bool = True):
        self.url = host.rstrip("/") + "/api/public/ingestion"
        self.auth = (public_key, secret_key)
        self._post = post or self._http_post
        self.background = background
        self.failures = 0
        self.last_status: int | None = None

    def _http_post(self, url, json, auth):
        import httpx
        return httpx.post(url, json=json, auth=auth, timeout=5.0).status_code

    def build_batch(self, *, name, model, input, output, usage, latency_s, metadata=None, trace_id=None):
        end = datetime.now(timezone.utc)
        start = end - timedelta(seconds=_latency(latency_s))
        tid = trace_id or uuid.uuid4().hex
        return {"batch": [
            {"id": uuid.uuid4().hex, "type": "trace-create", "timestamp": _iso(start),
             "body": {"id": tid, "name": name, "input": input, "output": output, "metadata": metadata or {}}},
            {"id": uuid.uuid4().hex, "type": "generation-create", "timestamp": _iso(end),
             "body": {"id": uuid.uuid4().hex, "traceId": tid, "name": name, "model": model,
                      "startTime": _iso(start), "endTime": _iso(end), "input": input, "output": output,
                      "usage": {"input": _tokens(usage, "input_tokens"), "output": _tokens(usage, "output_tokens"), "unit": "TOKENS"},
                      "metadata": metadata or {}}}]}

    def send(self, payload: dict) -> int | None:
        try:
            self.last_status = self._post(self.url, payload, self.auth)
            if not (200 <= self.last_status < 300):
                self.failures += 1
        except Exception:  # noqa: BLE001  - tracing must never break a request
            self.failures += 1
            self.last_status = None
        return self.last_status

    def record(self, **kw):
        try:
            payload = self.build_batch(**kw)
        except Exception:  # noqa: BLE001  - tracing must never break a request
            self.failures += 1
            return
        if self.background:
            threading.Thread(target=self.send, args=(payload,), daemon=True).start()
        else:
            self.send(payload)


class LangSmithTracer:
    enabled = True

    def __init__(self, api_key: str, endpoint: str = "https://api.smith.langchain.com",
                 project: str = "voice-agent-audit", post=None, background: bool = True):
        base = endpoint.strip().rstrip("/")
        if base.endswith("/runs"):
            base = base[: -len("/runs")].rstrip("/")
        self.url = base + "/runs"
        self._api_key = api_key  # only ever sent in the x-api-key header
        self.project = project
        self._post = post or self._http_post
        self.background = background
        self.failures = 0
        self.last_status: int | None = None

    def _http_post(self, url, json, headers):
        import httpx
        return httpx.post(url, json=json, headers=headers, timeout=5.0).status_code

    def build_run(self, *, name, model, input, output, usage, latency_s, metadata=None, trace_id=None):
        end = datetime.now(timezone.utc)
        start = end - timedelta(seconds=_latency(latency_s))
        meta = dict(metadata or {})
        meta.update({"model": model, "input_tokens": _tokens(usage, "input_tokens"), "output_tokens": _tokens(usage, "output_tokens")})
        if trace_id:
            meta["trace_id"] = trace_id
        return {"id": str(uuid.uuid4()), "name": name, "run_type": "llm",
                "inputs": {"input": input}, "outputs": {"output": output},
                "start_time": _iso(start), "end_time": _iso(end),
                "session_name": self.project, "extra": {"metadata": meta}}

    def send(self, payload: dict) -> int | None:
        try:
            self.last_status = self._post(self.url, payload, {"x-api-key": self._api_key})
            if not (200 <= self.last_status < 300):
                self.failures += 1
        except Exception:  # noqa: BLE001  - tracing must never break a request
            self.failures += 1
            self.last_status = None
        return self.last_status

    def record(self, **kw):
        try:
            payload = self.build_run(**kw)
        except Exception:  # noqa: BLE001  - tracing must never break a request
            self.failures += 1
            return
        if self.background:
            threading.Thread(target=self.send, args=(payload,), daemon=True).start()
        else:
            self.send(payload)


class CompositeTracer:
    enabled = True

    def __init__(self, tracers):
        self.tracers = list(tracers)

    def record(self, **kw):
        for t in self.tracers:
            try:
                t.record(**kw)
            except Exception:  # noqa: BLE001  - one failing backend must not block the other
                pass


def get_tracer():
    tracers = []
    ls_key = (os.environ.get("LANGSMITH_API_KEY") or "").strip()
    if ls_key and os.environ.get("LANGSMITH_TRACING", "").strip().lower() != "false":
        tracers.append(LangSmithTracer(
            ls_key,
            os.environ.get("LANGSMITH_ENDPOINT") or "https://api.smith.langchain.com",
            os.environ.get("LANGSMITH_PROJECT") or "voice-agent-audit"))
    pk, sk = os.environ.get("LANGFUSE_PUBLIC_KEY"), os.environ.get("LANGFUSE_SECRET_KEY")
    if pk and sk:
        host = os.environ.get("LANGFUSE_HOST") or os.environ.get("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com"
        tracers.append(LangfuseTracer(host, pk, sk))
    if not tracers:
        return NoopTracer()
    return tracers[0] if len(tracers) == 1 else CompositeTracer(tracers)
