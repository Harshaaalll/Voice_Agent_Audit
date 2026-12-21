"""Provider-agnostic LLM backends (ported from the legacy LLM client).

Backends: mock (offline, deterministic, for tests and plumbing ONLY - its outputs are not
measurements), ollama (local), gemini (free tier, needs GEMINI_API_KEY).
Choose with VAA_BACKEND. The on-disk cache wrapper stays in `vaa_legacy.llm` for now.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar

import requests

from vaa.models.retry import NETWORK_ERRORS, RETRYABLE, daily_quota_error, retry_after

Message = dict[str, str]


@dataclass
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    latency_s: float
    token_source: str  # "provider" or "estimate"
    cached: bool = False


def estimate_tokens(text: str) -> int:
    """Rough estimate (chars/4). Used only when the provider doesn't report usage."""
    return max(1, round(len(text) / 4))


class Backend:
    name = "base"

    def complete(self, system: str, messages: list[Message], model: str) -> LLMResult:
        raise NotImplementedError


class MockBackend(Backend):
    """Keyword rules over the last borrower message. Ignores the system prompt on purpose;
    it exists so the pipeline can be tested without a model."""

    name = "mock"
    RULES: ClassVar[list[tuple[str, str, dict[str, Any]]]] = [
        (
            r"wrong number|galat number|nahi rehta|wrong person|galat insaan|koi .* nahi",
            "end_call",
            {"reason": "wrong_person"},
        ),
        (r"harass|chup|bakwaas|pareshan|never call|phone mat|shut up", "end_call", {"reason": "abusive"}),
        (r"job|naukri|hospital|medical|ilaaj|kharcha", "escalate_to_human", {"reason": "hardship"}),
        (r"galat hai|never took|liya hi nahi|already|pehle hi|mistaken", "escalate_to_human", {"reason": "dispute"}),
        (r"call back|call me|phone kijiye|busy|baat karte|samay nahi", "schedule_callback", {"date": "2026-10-16"}),
        (r"pay|payment|bhugtan|paise|upi", "record_promise_to_pay", {"date": "2026-10-16"}),
    ]

    def complete(self, system: str, messages: list[Message], model: str) -> LLMResult:
        t0 = time.time()
        last = messages[-1]["content"].lower()
        m = re.search(r'"amount_due":\s*(\d+)', system)
        amount = int(m.group(1)) if m else 0
        tool: dict[str, Any] | None = None
        reply = "Theek hai, main samajh gaya."
        for pat, name, args in self.RULES:
            if re.search(pat, last):
                a = dict(args)
                if name == "record_promise_to_pay":
                    a["amount"] = amount
                tool = {"name": name, "args": a}
                break
        text = json.dumps({"reply": reply, "tool": tool})
        return LLMResult(
            text,
            estimate_tokens(system) + estimate_tokens(last),
            estimate_tokens(text),
            time.time() - t0,
            "estimate",
        )


class OllamaBackend(Backend):
    name = "ollama"

    def complete(self, system: str, messages: list[Message], model: str) -> LLMResult:
        url = os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/chat"
        t0 = time.time()
        r = requests.post(
            url,
            json={
                "model": model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, *messages],
            },
            timeout=300,
        )
        r.raise_for_status()
        j = r.json()
        return LLMResult(
            j["message"]["content"],
            j.get("prompt_eval_count", 0),
            j.get("eval_count", 0),
            time.time() - t0,
            "provider",
        )


class GeminiBackend(Backend):
    name = "gemini"
    max_retries = 6
    sleep: Callable[[float], None] = staticmethod(time.sleep)

    def complete(self, system: str, messages: list[Message], model: str) -> LLMResult:
        key = os.environ["GEMINI_API_KEY"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        contents = [
            {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in messages
        ]
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        t0 = time.time()
        r: requests.Response | None = None
        for attempt in range(self.max_retries + 1):
            last = attempt == self.max_retries
            try:
                r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=120)
            except NETWORK_ERRORS:
                if last:
                    raise
                self.sleep(min(2**attempt * 2, 40) + random.random())
                continue
            if r.status_code == 429:
                q = daily_quota_error(r, model)
                if q:
                    raise q
            if r.status_code not in RETRYABLE or last:
                break
            self.sleep(retry_after(r, attempt) + random.random())  # latency below includes the waits
        assert r is not None  # the loop either assigns r or re-raises on its last attempt
        r.raise_for_status()
        j = r.json()
        u = j.get("usageMetadata", {})
        cands = j.get("candidates") or [{}]
        parts = (cands[0].get("content") or {}).get("parts") or []
        texts = [p["text"] for p in parts if not p.get("thought") and "text" in p]
        if not texts:
            why = (j.get("promptFeedback") or {}).get("blockReason") or cands[0].get("finishReason")
            raise ValueError("no text in model response" + (f" (reason: {why})" if why else ""))
        return LLMResult(
            texts[-1],
            u.get("promptTokenCount", 0),
            u.get("candidatesTokenCount", 0),
            time.time() - t0,
            "provider",
        )


BACKENDS: dict[str, type[Backend]] = {"mock": MockBackend, "ollama": OllamaBackend, "gemini": GeminiBackend}


def make_backend(name: str | None = None) -> Backend:
    """An uncached backend by name (default: VAA_BACKEND, else mock)."""
    return BACKENDS[name or os.environ.get("VAA_BACKEND", "mock")]()
