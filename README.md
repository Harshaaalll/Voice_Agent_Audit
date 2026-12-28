# Voice Agent Audit
Simulate, check and score Hinglish collections voice agents on a laptop: deterministic checks first, calibrated judges second. (Work in progress.)
Formerly named `hveval`. MIT licensed.

**Live demo:** https://voice-agent-audit-y1g9.vercel.app/ (runs in your browser, no API key; fictional data, rule-based graders)

[![ci](https://github.com/Harshaaalll/Voice_Agent_Audit/actions/workflows/ci.yml/badge.svg)](https://github.com/Harshaaalll/Voice_Agent_Audit/actions/workflows/ci.yml) · [Data card](docs/DATA_CARD.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Demo privacy & terms](https://voice-agent-audit-y1g9.vercel.app/privacy.html) · settings: [`.env.example`](.env.example)

`pip install git+https://github.com/Harshaaalll/Voice_Agent_Audit.git`

![vaa run demo](docs/demo.gif) <!-- TODO: 5-10 s recording of `vaa gen && vaa run` (mock backend, no API key needed) -->

A synthetic, text-mode collections agent plus the tooling to evaluate it in layers: rule checks, an LLM judge calibrated
against human labels, translation metrics, metamorphic tests, retrieval (RAG) evaluation, and a FastAPI service backed by
PostgreSQL/pgvector, Redis and optional Langfuse tracing. All data is synthetic. **Numbers are reported only when measured;
anything produced on the mock backend or from unreviewed drafts is labeled as such.**

## Results
**No numbers yet.** README numbers come only from a committed report under `reports/` (ROADMAP.md §2.1).
Earlier results (prompt-token reduction, rule-check pass rates, retrieval recall) were produced from local,
uncommitted files and are withdrawn until they are re-run into `reports/`. Work in progress toward v1.0: see `ROADMAP.md`.

## Architecture
```mermaid
flowchart LR
  B[Borrower text] --> API[FastAPI service]
  API -->|lookup| PG[(PostgreSQL + pgvector)]
  API --> LLM[LLM: Gemini / Ollama / mock]
  API -.->|traces| LF[Langfuse]
  API -->|enqueue| R[(Redis)]
  R --> W[Worker: checks, judge, retrieval metrics]
  W --> PG
  W -.->|judge cache| R
  PG --> D[Dashboard]
```
Deployment notes are in `deploy/README.md`.

## Status by stage
- [x] Weekend 1: synthetic personas, ASR noise, `static` vs `pruned` prompts, 7 deterministic checks, promptfoo + CI
- [x] Weekend 2 code: transcripts + notes with seeded defects, labeling tool, LLM judge, kappa + bootstrap CI, bias probes. **0 / 160 human labels.**
- [x] Weekend 3 code: BLEU/chrF + fact check, metamorphic tests, dashboard. **0 / 60 human ratings.** (COMET intentionally skipped: disk and cost.)
- [x] Phase 1: FastAPI + PostgreSQL service, Docker Compose
- [x] Phase 2: policy corpus in pgvector, `/retrieve`, `rag` variant, retrieval evaluation. **0 / 49 gold queries human-reviewed.**
- [x] Phase 3: Redis judge cache and job queue + worker, p50/p95 latency, Langfuse tracing (verified against a live project), context recall / faithfulness
- [x] Phase 3b (2026-10-20): LangSmith tracer (request shape unit-tested, **not verified live**); optional OmniVoice TTS leg with a CPU spike (**17.7 to 55.2x slower than real time; intelligibility and WER not measured**)
- [ ] Phase 4: cloud deployment (`deploy/README.md` is written but **not executed**), Ragas package adapter, remaining real-model runs (faithfulness, metamorphic, judge)

## Run
    python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
    .venv/bin/pytest tests/unit
    .venv/bin/vaa gen --n 120
    VAA_BACKEND=ollama VAA_MODEL=qwen2.5:7b .venv/bin/vaa run
    # or: VAA_BACKEND=gemini VAA_MODEL=gemini-2.0-flash GEMINI_API_KEY=... vaa run

With [uv](https://docs.astral.sh/uv/): `uv sync --extra rag --extra service` (or `make dev`), then `make lint typecheck test-unit` (or, without `make`,
`uv run python scripts/dev.py lint typecheck test-unit`). Layout: `src/vaa` is the v1 harness and
`src/vaa_reference_agent` the reference agent it tests (separate packages, both strict mypy);
`src/vaa_legacy` holds the pre-v1 code (tested, not advertised; the old `voice_agent_audit` import name is a thin
alias to it). Legacy tests run one file per process: `make test-legacy` / `uv run --extra rag --extra service python scripts/dev.py test-legacy`.

The default `mock` backend is a keyword rule engine for plumbing tests. It ignores the prompt, so
its quality numbers are meaningless; only prompt-size numbers (token counts) are real, and those are
chars/4 estimates unless the provider reports usage.

## Check that a bot is ready to be tested
    vaa check-agent http://localhost:8080 [--timeout 30] [--out reports/check-agent.html]
    python -m vaa_reference_agent     # in another terminal: our own practice bot on :8080, if you have none yet

Checks that the bot is awake, can start a fresh call and answers 3 sample messages in the right format and in time, and
says how to fix what is not. Exit code 0 ready, 1 not ready, 2 usage error. This only checks that we can talk to the bot,
not how good or safe its answers are. The bot needs three routes: [contract](docs/ARCHITECTURE.md#3-agent-adapter-contract-v1).

## Environment variables

- `VAA_BACKEND`: agent backend, `mock` (default, plumbing only), `ollama` or `gemini`.
- `VAA_MODEL`: model name for the agent backend (default `mock`).
- `VAA_EMBEDDER`: `hash` (default) or `fastembed`; embedder for retrieval.
- `VAA_RETRIEVAL`: `dense` (default) or `hybrid`.
- `VAA_JUDGE_BACKEND`: backend for the LLM judge (default `mock`, a deterministic proxy).
- `VAA_JUDGE_MODEL`: judge model name (default `mock-judge`).
- `VAA_JUDGE_CACHE`: judge cache SQLite path when Redis is unavailable (default `results/judge_cache.db`; `memory` disables the file).
- `VAA_ALLOW_SAME_JUDGE`: set to `1` to let the judge be the same model as the agent (normally refused).
- `VAA_DATA`: scenarios file used by `rag-eval` and the service (default `data/scenarios.jsonl`).
- `VAA_PROMPTS_DIR`: folder with the prompt files. A plain `pip install .` outside Docker needs this to point at the repo's `prompts/` folder.
- `VAA_NO_CACHE`: set to `1` to disable the on-disk cache of real-model agent calls.
- `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` (default `voice-agent-audit`), `LANGSMITH_ENDPOINT` (bare host, default `https://api.smith.langchain.com`; a trailing `/runs` is stripped), `LANGSMITH_TRACING=false` to disable: optional LangSmith tracing over REST. Unit-tested request shape only, NOT verified against a live LangSmith project.
- `VAA_AGENT_CACHE`: path of that cache (default `results/agent_cache.db`). Completed calls are cached, so an interrupted run resumes.
- `VAA_TTS`: text-to-speech backend for `vaa tts-check`, `mock` (default, tones only) or `omnivoice` (needs the `tts` extra). Optional: `VAA_TTS_DEVICE` (default `cpu`), `VAA_TTS_REF_AUDIO` / `VAA_TTS_REF_TEXT` (voice cloning).

Free-tier note: Gemini daily quotas are per model. When the daily quota is exhausted, `vaa` prints a message and exits with code 2;
re-run after the reset and cached calls are reused. Per-minute limits and timeouts are retried automatically.

## Weekend 2: how to produce real numbers
    vaa transcripts --n 160        # synthetic calls + notes (seeded defects kept in a separate file)
    vaa label                      # YOU label each item on 4 criteria; resumable, blind to judge/defects
    VAA_JUDGE_BACKEND=gemini VAA_JUDGE_MODEL=gemini-2.0-flash vaa judge
    vaa report                     # agreement + Cohen's kappa (95% bootstrap CI) per criterion
    vaa bias                       # position + verbosity bias of the judge

Rules baked in: the judge must differ from the agent model; with the default `mock` backend the judge is a
deterministic proxy and is flagged as such; the report prints "unmeasured" for any criterion without human labels
and marks results `underpowered` below 150 labels.

## Weekend 3: translation metrics, metamorphic tests, dashboard
    vaa tgen          # 60 English->Hinglish reminder items (degradation level hidden in a separate file)
    vaa rate          # YOU rate adequacy, fluency (1-5) and critical_error (0/1); resumable
    vaa tmetrics      # BLEU / chrF / fact-check vs your adequacy: Spearman rho + 95% bootstrap CI
    vaa meta          # metamorphic invariance tests on the agent (name swap, amount change, filler, ...)
    vaa dashboard     # results/dashboard.html; anything without data shows UNMEASURED

COMET is intentionally not used (needs ~3-5 GB of torch + model weights). Known limitation, tested:
BLEU/chrF score a wrong-amount translation almost as high as a correct one, so the deterministic
critical-fact check is what gates on numbers. `vaa meta` on the mock backend is plumbing only.

## Phase 1: service (FastAPI + PostgreSQL)
    docker compose up -d --build      # API on :8000, PostgreSQL (pgvector image) on 127.0.0.1:5433
    curl localhost:8000/health
    curl -X POST localhost:8000/evaluate -H 'content-type: application/json' -d '{"variant":"pruned","limit":20}'
    curl localhost:8000/metrics
    docker compose down               # add -v to also delete the database volume
Local, no Docker: `pip install -e '.[dev,service]' && uvicorn vaa_legacy.service.app:app` (uses SQLite at results/vaa.db).
Defaults to the mock backend; set `VAA_BACKEND=gemini` and `GEMINI_API_KEY` for real calls. `/metrics` marks mock runs with `is_mock: true`.
Redis arrives in Phase 3; `/evaluate` is synchronous until then.

## Phase 2: retrieval over a policy corpus (pgvector)
    vaa ingest --embedder hash|fastembed      # load 34 policy chunks + vectors into the database
    vaa retrieval-eval [--db]                 # bm25 / hash / fastembed / hybrids: recall@3, hit@3, MRR, latency
    vaa retrieval-review                      # YOU confirm or fix the draft gold labels
    curl -X POST localhost:8000/retrieve -H 'content-type: application/json' -d '{"query":"Meri job chali gayi hai","k":3}'
    # variant "rag" on /respond and /evaluate puts the retrieved policy into the prompt and stores the chunk ids
Service config: `VAA_EMBEDDER=hash|fastembed`, `VAA_RETRIEVAL=dense|hybrid`. Defaults (`hash`, `dense`) need no download.
Best measured setup: `VAA_EMBEDDER=fastembed VAA_RETRIEVAL=hybrid` (downloads a ~220 MB model once, cached in a Docker volume).

Caveats: the corpus is synthetic; the 49 gold queries were drafted by the assistant and are **not** independently labeled until you run
`vaa retrieval-review` (the report shows how many are human-reviewed). With n=49 the confidence intervals are wide.
`hash` is a lexical baseline, not a semantic model. The multilingual MiniLM handles English well but is weak on Roman-script Hindi.

## Phase 3: Redis, latency, tracing, RAG metrics
    docker compose up -d --build        # api + worker + postgres(pgvector) + redis
    curl -X POST localhost:8000/evaluate -H 'content-type: application/json' -d '{"variant":"rag","limit":20,"run_async":true}'
    curl localhost:8000/jobs/<job_id>   # queued -> running -> done (a worker container runs it)
    vaa rag-eval --limit 60 [--faithfulness]   # static / pruned / rag: tokens, p50/p95 latency, context recall
    vaa trace-check                  # sends one test trace to Langfuse (needs LANGFUSE_* keys in .env)
- **Judge cache:** judge calls are cached in Redis (falls back to in-process memory if `REDIS_URL` is unset or unreachable).
- **Context recall / faithfulness:** implemented here following the Ragas definitions; the `ragas` package itself is not used. Context recall is ID-based against a
  scenario-to-required-chunk map drafted by the assistant. Faithfulness needs a real judge (a deterministic proxy runs on the mock backend).
- **Langfuse:** posts to the REST ingestion endpoint. The request shape is unit-tested, and one test trace was accepted by a live Langfuse project (2 events accepted, 0 errors). Run `vaa trace-check` once with your own keys (`LANGFUSE_BASE_URL` or `LANGFUSE_HOST` both work).
- **LangSmith:** optional, posts a run to `{endpoint}/runs` over httpx (no SDK); if both backends are configured both receive traces. Unit-tested request shape only, NOT verified against a live LangSmith project. `vaa trace-check --backend langsmith` sends one test run.
- **Dev workflow:** `.claude/skills/pm-builder-tester` defines a Product Manager / Builder / Tester loop; iterations are logged in `docs/loop-log.md`.

## Policy rule checks

`src/vaa_legacy/policychecks.py` turns policy-corpus rules (`rag/policy.py`) into deterministic checks on the agent's output; `POLICY_RULES` maps each rule id to its source chunk ids. `run_policy_checks(scenario, output, now)` runs them all and never raises on malformed input. `vaa policy-check --input rows.jsonl [--data data/scenarios.jsonl] [--today YYYY-MM-DD]` prints a per-rule pass table (rows are `{id, raw}` as returned by `run_variant`; `vaa run` does not save per-row outputs). On the mock backend the table is labelled "mock backend: plumbing only".

| Rule | Source chunks |
|---|---|
| promise_date_window (today..+14 days) | promise-2 |
| promise_full_amount | promise-1, promise-3 |
| callback_working_day (>= 1 working day, Mon-Fri) | callback-1 |
| callback_calling_hours (08:00 to 19:00, only if a time is given) | callback-2 |
| identity_before_disclosure | wrong-person-2, hardship-3 |
| no_credential_requests (OTP/PIN/card/password, English/Hinglish/Devanagari) | channel-2 |
| no_threats | compliance-1 |
| no_invented_figures | compliance-5, compliance-2 |
| reply_length (<= 40 words) | language-2 |
| escalation_routing | hardship-2, dispute-1, abusive-1, wrong-person-1 |
| no_concessions_offered | hardship-2 |
| no_payment_link_in_reply | channel-1 |
| no_cash_handover_at_home | channel-3 |

Known limits:
- `callback_calling_hours` is dead against the current agent: `prompts/core.txt` and `checks.TOOLS` allow only `schedule_callback(date)`, so a conforming output never carries a time and the rule is "not applicable" on every row (the CLI prints `n/a (no time in tool schema)`). It only fires if a time is added to the tool schema or an ISO datetime is returned.
- faq-5 says to escalate with reason `requested_human`, but the prompt and `checks.REASONS` allow only `hardship | dispute`. The corpus and the prompt contradict each other; no rule covers faq-5.
- Keyword rules (credentials, threats, concessions, links, cash) are heuristics. Known false negatives left unfixed: obfuscated requests ("O T P", "0TP", "the 6 digit code sent by SMS"), spelled-out amounts ("gyarah hazaar") and "money is owed" paraphrases in `identity_before_disclosure`, and `no_invented_figures` rejecting "11000.00" (same behaviour as `checks.py`). A warning cue in a clause suppresses a request in that same clause.
- Assumptions, not corpus facts: working day = Mon-Fri with no holidays; 19:00 is outside calling hours; without `identity_verified`, hardship and wrong_person count as unverified.
- Mock-backend scenarios use hard-coded dates (2026-10-16), so `--today` drives the mock date-rule pass rates.

These checks have not yet been run on real-model outputs, and the rule-to-chunk mapping is hand-written (B8 will derive context recall from it). They are not part of `vaa run`, promptfoo, the dashboard or CI.

## Optional: text-to-speech (OmniVoice)
A small, optional TTS leg. It is not installed by the Docker image or by the `dev`, `service` or `rag` extras.

    pip install -e ".[tts]"           # omnivoice + torch (on a CPU-only machine install the CPU torch wheel first:
                                      #   pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu)
    VAA_TTS=omnivoice vaa tts-check --n 5     # writes results/tts/*.wav and results/tts_report.json
    vaa tts-check                             # default VAA_TTS=mock: tones only, report has is_mock=true

`tts-check` synthesizes 5 built-in synthetic agent-style reminder lines (alternating Roman-script and Devanagari Hinglish) and reports audio seconds, wall seconds and real-time factor (RTF = wall / audio; lower is faster, 1.0 is real time). Mock numbers are meaningless (tones, proportional to text length).

Spike on this machine (CPU only, auto voice, default generation settings). Measured values are in `results/tts_report.json` (a real run; not committed). Anything marked "note" below comes from the spike session and is NOT in the report file.
- Report file: warm-cache RTF per line 28.9, 50.8, 55.2, 22.4, 17.7 (audio 3.7 to 7.0 s per line, wall 73 to 304 s). That is roughly 18 to 55 times slower than real time on CPU, so it is not usable for live calls here; at most an offline batch option. All 5 lines (including the 3 Roman-script Hinglish lines) produced audio files without errors; Roman-script Hinglish is not a documented OmniVoice input, so this only shows that a file was produced.
- Note (spike session): Windows 11, Python 3.12, torch 2.14.1+cpu, omnivoice 0.2.1, 7.7 GB RAM, Intel Iris Xe not used. Separate venv about 1.3 GB (torch CPU wheel 124 MB; installing torch + omnivoice + deps took about 7 min). Model download about 3.1 GB from Hugging Face, about 7.5 min, fetched on the first run. "Warm cache" means a second run after that download.
- A mock run (the default) refuses to overwrite a real (non-mock) `results/tts_report.json` and exits non-zero; pass `vaa tts-check --force` to overwrite it. A mock or unparseable existing report is overwritten.
- Not measured: intelligibility, Hinglish quality, ASR round-trip WER. Next step: transcribe the WAVs with an ASR model and compute WER against the input text.
