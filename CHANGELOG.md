# Changelog

## 0.1.0 - 2026-12-22
First tagged release (roadmap V1, "Apply the standard"). Work in progress; no measured quality numbers yet.

### V1: layout, tooling, tests, Docker, CI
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
- Docker (V1.3): `deploy/Dockerfile` (harness) and `deploy/Dockerfile.agent` (reference agent stub), non-root; an
  allow-list `.dockerignore` keeps label files out of images; `deploy/docker-compose.yml` with pgvector Postgres and
  Phoenix, all ports on 127.0.0.1. Images built and smoke-tested in CI, not on the maintainer's laptop.
- Reference agent stub (`python -m vaa.agent`): `POST /turn`, `GET /healthz`, `/reset`; deterministic replies; strict
  input checks (422 on bad shapes or non-finite numbers, 413 on big bodies, 405 on wrong methods), 10 s socket timeout.
- CI (V1.4): `.github/workflows/ci.yml` runs lint, typecheck, unit, legacy, web (vitest + build) and docker (image size
  gate under 600 MB, `/healthz` smoke on both images). `eval.yml` moved to uv.
- Docs (V1.5): `docs/DATA_CARD.md`, `SECURITY.md`, root `.env.example`.

### Web demo (live at https://voice-agent-audit-y1g9.vercel.app/)
- Browser-only Test Studio with a guided tour, Bot Studio and Monitor; no key needed, optional Gemini key kept in memory.
- Verdict over 4 dimensions (task, conduct, quality, operational); any leak, including telling a third party about the
  debt, is a firm Red; checks with nothing to test show "n/a" and are left out of scores.
- New checks: "did what it said it did" (claims vs tool results), call memory (no re-asking known facts, no leaking
  earlier-call details), no unauthorised promises (waivers, discounts). Each failure is tagged as a fact fix or a skill fix.
- "Break it like a buyer" callers: vague amounts, bargain hunter, language switcher. Amounts spoken in digits or words
  ("15 hazaar", "1.2 lakh") are parsed; part payments are confirmed before they are recorded.
- Checks are word-list rules: they miss phrasings not in their lists.

### Before V1 (pre-v1 code, now `src/vaa_legacy`)
- Synthetic Hinglish payment-reminder scenarios, `static`/`pruned`/`rag` prompt variants, mock/Ollama/Gemini backends.
- Rule checks (`checks.py`) that return a failure detail instead of raising on malformed output; lakh-grouped amounts (1,50,000) are caught.
- LLM judge with Cohen's kappa against human labels, plus position and verbosity bias probes.
- Translation metrics (BLEU, chrF, fact check), metamorphic tests, RAG retrieval evaluation, 13 policy-rule checks.
- FastAPI service with PostgreSQL/pgvector, Redis worker, Langfuse and LangSmith tracing, dashboard, optional TTS spike.
- Not yet measured: judge-vs-human agreement, translation metric-vs-human correlation, reviewed retrieval gold.
