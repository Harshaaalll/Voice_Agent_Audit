"""vaa.models: mock backend, retry helpers, and the Gemini backend replayed from a vcrpy cassette.

The cassette `gemini_generate_ok.yaml` is HAND-WRITTEN (synthetic response, fictional content), not a
recording of a live call. It exercises request/response plumbing only; it is not a measurement.
"""

from __future__ import annotations

import json

import pytest

from vaa.models import GeminiBackend, MockBackend, QuotaExhausted, make_backend, reset_phrase
from vaa.models.retry import daily_quota_error, is_daily, retry_after

pytestmark = pytest.mark.unit


class FakeResponse:
    def __init__(self, body: object, headers: dict[str, str] | None = None) -> None:
        self._body, self.headers = body, headers or {}

    def json(self) -> object:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def test_mock_backend_promise_uses_amount_from_system():
    r = MockBackend().complete('{"amount_due": 12000}', [{"role": "user", "content": "kal payment karunga"}], "m")
    out = json.loads(r.text)
    assert out["tool"] == {"name": "record_promise_to_pay", "args": {"date": "2026-10-16", "amount": 12000}}
    assert r.token_source == "estimate" and r.input_tokens > 0


def test_mock_backend_no_rule_means_no_tool():
    r = MockBackend().complete("", [{"role": "user", "content": "hello"}], "m")
    assert json.loads(r.text)["tool"] is None


def test_make_backend_default_is_mock(monkeypatch):
    monkeypatch.delenv("VAA_BACKEND", raising=False)
    assert isinstance(make_backend(), MockBackend)
    with pytest.raises(KeyError):
        make_backend("nope")


@pytest.mark.parametrize(
    ("hours", "want"),
    [(None, "reset time unknown"), (0.25, "resets in ~15 min"), (5.4, "resets in ~5 h"), (500.0, "resets in >7 days")],
)
def test_reset_phrase(hours, want):
    assert reset_phrase(hours) == want


def test_is_daily_prefers_violations():
    per_min = {"error": {"details": [{"violations": [{"quotaId": "PerMinute"}]}], "message": "PerDay elsewhere"}}
    assert not is_daily(per_min)
    assert is_daily({"error": {"details": [{"violations": [{"quotaMetric": "x/PerDay"}]}]}})
    assert is_daily({"text": "GenerateRequestsPerDay"})


def test_daily_quota_error_parses_retry_delay():
    body = {"error": {"details": [{"violations": [{"quotaId": "PerDay"}]}, {"retryDelay": "7200s"}]}}
    q = daily_quota_error(FakeResponse(body), "m1")
    assert isinstance(q, QuotaExhausted) and q.reset_hours == 2.0 and q.model == "m1"
    assert daily_quota_error(FakeResponse(ValueError("not json")), "m1") is None


def test_retry_after_header_or_backoff():
    assert retry_after(FakeResponse({}, {"Retry-After": "3"}), 0) == 3.0
    assert retry_after(FakeResponse({}, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), 1) == 4.0
    assert retry_after(FakeResponse({}), 10) == 40.0


def test_gemini_backend_replays_cassette(vcr_cassette, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    with vcr_cassette("gemini_generate_ok.yaml"):
        r = GeminiBackend().complete("system", [{"role": "user", "content": "kal payment karunga"}], "gemini-test")
    assert json.loads(r.text) == {"reply": "Theek hai, dhanyavaad.", "tool": None}
    assert (r.input_tokens, r.output_tokens, r.token_source) == (12, 9, "provider")


@pytest.mark.parametrize("body", [{"error": "quota"}, {"error": ["x"]}, ["not", "a", "dict"], "text"])
def test_malformed_429_body_is_not_daily_and_does_not_raise(body):
    """Changed in V1.1 (CHANGELOG, Unreleased): the legacy parser raised AttributeError on these."""
    assert daily_quota_error(FakeResponse(body), "m") is None
