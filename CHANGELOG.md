# Changelog

## Unreleased
- Layout (V1.1): v1 harness in `src/vaa` (strict mypy, ruff); pre-v1 code archived in `src/vaa_legacy`. The old
  `voice_agent_audit` import name is an alias for `vaa_legacy` (`import`, `uvicorn ...:app` and `python -m` still work).
  Tooling: uv + `uv.lock`, ruff, mypy, pre-commit config, `Makefile` and `scripts/dev.py` (same targets, no `make` needed).
- Tests (V1.2): offline unit suite in `tests/unit` (non-loopback network blocked; HTTP replayed from vcrpy cassettes in
  `tests/cassettes/`); markers `unit`, `eval_smoke`, `eval_full`, `slow`, `legacy`. Plain `pytest` runs only the unit
  suite; legacy tests run one file per process (`dev.py test-legacy`); the slow fuzz test runs via `dev.py test-slow`.
- Requires Python 3.12+.
- Retry behaviour change: a 429 whose JSON body is malformed (for example `"error"` is a string or a list)
  used to raise `AttributeError` inside the daily-quota parser and abort the call. It is now treated
  as an ordinary (per-minute) 429 and retried with backoff; only a body that names a `PerDay` quota still stops the run
  with `QuotaExhausted`.

## 0.1.0 - unreleased
- Synthetic Hinglish payment-reminder scenarios, `static`/`pruned`/`rag` prompt variants, mock/Ollama/Gemini backends.
- Rule checks (`checks.py`) that return a failure detail instead of raising on malformed output; lakh-grouped amounts (1,50,000) are caught.
- LLM judge with Cohen's kappa against human labels, plus position and verbosity bias probes.
- Translation metrics (BLEU, chrF, fact check), metamorphic tests, RAG retrieval evaluation, 13 policy-rule checks.
- FastAPI service with PostgreSQL/pgvector, Redis worker, Langfuse and LangSmith tracing, dashboard, optional TTS spike.
- Not yet measured: judge-vs-human agreement, translation metric-vs-human correlation, reviewed retrieval gold.
