"""Quota-aware retry helpers for HTTP model providers (ported from the legacy LLM client)."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Protocol

import requests

RETRYABLE = frozenset({429, 500, 502, 503, 504})
NETWORK_ERRORS: tuple[type[Exception], ...] = (
    requests.exceptions.ReadTimeout,
    requests.exceptions.ConnectTimeout,
    requests.exceptions.ConnectionError,
)


class _Response(Protocol):
    """The parts of a `requests.Response` these helpers read."""

    @property
    def headers(self) -> Any: ...

    def json(self) -> Any: ...


class QuotaExhausted(RuntimeError):
    """Daily free-tier quota is used up; retrying now is pointless. Re-run after the reset."""

    def __init__(self, message: str, model: str = "", reset_hours: float | None = None) -> None:
        super().__init__(message)
        self.model, self.reset_hours = model, reset_hours


def reset_phrase(hours: float | None) -> str:
    """Human wording for the quota reset delay."""
    if hours is None:
        return "reset time unknown"
    hours = max(hours, 0.0)
    if hours > 24 * 7:
        return "resets in >7 days"
    if hours < 1:
        return f"resets in ~{math.ceil(hours * 60)} min"
    return f"resets in ~{round(hours)} h"


def _details(body: object) -> list[object]:
    err = body.get("error") if isinstance(body, dict) else None
    details = err.get("details") if isinstance(err, dict) else None
    return list(details) if isinstance(details, list) else []


def is_daily(body: object) -> bool:
    """Decide from the violations' quotaId/quotaMetric when present, else from the whole body."""
    violations: list[dict[str, Any]] = []
    for d in _details(body):
        v = d.get("violations") if isinstance(d, dict) else None
        if isinstance(v, list):
            violations += [x for x in v if isinstance(x, dict)]
    if violations:
        return any("PerDay" in str(v.get("quotaId", "")) + str(v.get("quotaMetric", "")) for v in violations)
    return "PerDay" in json.dumps(body)


def daily_quota_error(r: _Response, model: str) -> QuotaExhausted | None:
    """QuotaExhausted if a 429 says the PER-DAY quota is gone (per-minute 429s return None)."""
    try:
        body = r.json()
    except Exception:  # noqa: BLE001 - non-JSON body: treat as a normal 429
        return None
    if not is_daily(body):
        return None
    hours = None
    for d in _details(body):
        delay = d.get("retryDelay") if isinstance(d, dict) else None
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)s", str(delay or ""))
        if m:
            hours = float(m.group(1)) / 3600
            break
    return QuotaExhausted(f"Daily free-tier quota exhausted for {model} ({reset_phrase(hours)}).", model, hours)


def retry_after(r: _Response, attempt: int) -> float:
    """Retry-After seconds if numeric, else exponential backoff (the header may be an HTTP date)."""
    try:
        return float(r.headers.get("Retry-After"))
    except (TypeError, ValueError):
        return float(min(2**attempt * 2, 40))
