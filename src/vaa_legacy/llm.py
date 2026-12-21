"""Provider-agnostic LLM client.

Backends: mock (offline, deterministic, for tests/CI plumbing ONLY - its outputs are not
measurements), ollama (local), gemini (free tier, needs GEMINI_API_KEY).
Choose with VAA_BACKEND and VAA_MODEL.
"""
from __future__ import annotations
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
from dataclasses import dataclass

import requests


# Ported to `vaa.models` in V1.1; re-exported here so legacy callers and tests keep working.
from vaa.models.backends import (  # noqa: E402,F401
    Backend, GeminiBackend, LLMResult, MockBackend, OllamaBackend, estimate_tokens,
)
from vaa.models.retry import (  # noqa: E402,F401
    NETWORK_ERRORS, RETRYABLE, QuotaExhausted, reset_phrase,
    daily_quota_error as _daily_quota_error, is_daily as _is_daily, retry_after as _retry_after,
)


class CachedBackend(Backend):
    """Wraps a backend with an on-disk cache so an interrupted run resumes where it stopped.
    Errors are never cached. A hit returns the original text, tokens and latency."""

    def __init__(self, inner: Backend, cache):
        self.inner, self.cache = inner, cache
        self.name = inner.name
        self.hits = self.misses = 0

    def _warn(self, what: str, e: Exception) -> None:
        if not getattr(self, "_warned", False):
            self._warned = True
            print(f"warning: agent cache {what} failed ({e.__class__.__name__}); continuing without it", file=sys.stderr)

    def complete(self, system, messages, model):
        from .service.cache import make_key
        key = make_key(self.inner.name, model, system, json.dumps(messages, sort_keys=True, ensure_ascii=False),
                       prefix="vaa:agent:")
        try:
            v = self.cache.get(key)
        except Exception as e:  # noqa: BLE001  - a broken cache is a miss, never a crash
            self._warn("read", e)
            v = None
        if v is not None:
            try:
                r = LLMResult(v["text"], v["input_tokens"], v["output_tokens"], v["latency_s"],
                              v["token_source"], cached=True)
                self.hits += 1
                return r
            except (KeyError, TypeError):
                pass                              # stale/partial entry: treat as a miss and overwrite
        r = self.inner.complete(system, messages, model)
        self.misses += 1
        try:
            self.cache.set(key, {"text": r.text, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                                 "latency_s": r.latency_s, "token_source": r.token_source})
        except Exception as e:  # noqa: BLE001
            self._warn("write", e)
        return r


def get_backend(name: str | None = None, cached: bool = True) -> Backend:
    name = name or os.environ.get("VAA_BACKEND", "mock")
    b = {"mock": MockBackend, "ollama": OllamaBackend, "gemini": GeminiBackend}[name]()
    if cached and name != "mock" and os.environ.get("VAA_NO_CACHE") != "1":
        from .service.cache import DiskCache
        path = os.environ.get("VAA_AGENT_CACHE", "results/agent_cache.db")
        try:
            b = CachedBackend(b, DiskCache(path))
        except (sqlite3.DatabaseError, OSError) as e:
            print(f"warning: agent cache disabled ({e.__class__.__name__}: {path})", file=sys.stderr)
    return b
