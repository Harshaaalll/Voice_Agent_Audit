# Voice Agent Audit — ROADMAP (v1.2, Dec 2026)

v1.3 (2026-12-21): V3.6 and V4.4 added from public research (docs/COMPETITOR_*.md). v1.2 changes (approved 2026-12-03): positioning against TestMu AI (`docs/COMPETITOR_TESTMU.md`); added V3.1 personas, V3.5 scenarios from docs, V7.5 go-live verdict, V11 monitoring mode; staged releases (§6a); 8 GB tier decisions (V6, V8 skipped).

Self-contained. Save as `ROADMAP.md` in the Voice Agent Audit repo root, then paste the block below into the Voice Agent Audit Claude CLI chat. §2 is the engineering standard for this repo; no other file is needed.

---

## KICKOFF PROMPT (paste into the Voice Agent Audit chat)

```
You are the engineering lead for Voice Agent Audit in this repo. I (Harshal) review and approve; you do the work.

Read ROADMAP.md fully before anything else. §2 is the engineering standard this repo must follow, §5 lists what docs/ARCHITECTURE.md must cover, §6 is the phase plan. Then inspect the repo read-only (tree, pyproject/requirements, src, tests, README, CI, Docker files, existing eval data and results) and report in under 300 words: what exists today, what the current kit can evaluate and against which agent, what ROADMAP.md assumes that is not true, and what you would change. Detect the laptop tier with `nproc`, `free -h`, `df -h .` and state it — it decides whether audio mode is in scope. Do not write or change code yet.

Deliverable 1 — docs/ARCHITECTURE.md covering every item in ROADMAP.md §5.
Deliverable 2 — docs/PLAN.md: the phases in §6 as tasks with ID, files touched, acceptance command + expected result, estimate in hours, dependencies, risks. Mark audio-mode tasks as conditional on the 16 GB tier.
Wait for my approval of both before changing any source file.

Then implement one phase per branch. After each task: run its acceptance command, paste the command and the result summary, update the status table in ROADMAP.md §10, commit with a conventional message.

Rules (non-negotiable):
- Scope: this repo only.
- Stop and ask before: deleting files, adding a dependency not in the allowlist (§2.3), pulling any model over 5 GB, any paid API call outside a budgeted eval run, pushing to main, publishing anywhere (PyPI included), or anything irreversible.
- Never fabricate a metric. README numbers come only from a committed report under reports/.
- No employer data, lender names, prompts, call scenes or numbers. The reference agent, personas and scenarios are synthetic and fictional.
- Only make changes the plan asks for. No extra features, refactors or abstractions.
- Report conclusions, evidence and verification results, not hidden reasoning. State assumptions. If this chat's earlier history conflicts with the repo, the repo wins; list the conflicts.
```

---

## 1. Why this project exists
Flagship for voice-AI roles. Open frameworks now simulate bot-to-bot calls with an LLM user simulator and score task completion, faithfulness, turn-taking and latency (EVA-Bench, τ-Voice, DeepEval voice metrics). None cover Hinglish, Indian collections conduct rules, or run on a laptop. v1.0 is the open evaluation layer for Indian-language collections voice agents: simulator + deterministic checks + calibrated judges + regression tracking, with a reference agent anyone can run locally, installable from PyPI.

## 2. Engineering standard for this repo

### 2.1 Hard constraints
- **Laptop-first, two tiers.** Detect at kickoff (`nproc`, `free -h`, `df -h .`, OS). 8 GB → text mode only, `qwen3:4b`, no audio. 16 GB → audio mode allowed, `qwen3:8b` allowed, faster-whisper `small` int8 + Piper/Kokoro on CPU. Never pull a model over 5 GB without asking. Publish the CPU latency breakdown instead of hiding it.
- **Money.** INR 0 target. Simulator, judges and reference agent default to local models; Gemini only inside budgeted runs (`RUN_BUDGET_MAX_CALLS`, `RUN_BUDGET_MAX_USD`, abort + partial report). A 60-scenario live run's expected call count is written in PLAN.md before it runs.
- **Data.** Nothing from any employer: no scenes, prompts, lender names, call rows, numbers. The "lender", accounts, personas and scripts are fictional and marked so in `docs/DATA_CARD.md`.
- **Honesty.** No number in the README unless a report under `reports/` produced it. Simulator failures are reported separately and never counted against the agent. Judges below the agreement floor are labelled "advisory", not hidden.
- **Licence.** MIT. Third-party model licences listed in README §7.
- **Disk.** Models (LLM, STT, TTS) + images + data under ~8 GB on the 16 GB tier, ~4 GB on 8 GB; `docker system prune -f` weekly.

### 2.2 Repository layout
```
.
├── src/vaa/                      # the harness (PyPI package: voice-agent-audit, CLI: vaa)
│   ├── adapter/                  # agent adapter contract + conformance check
│   ├── scenarios/                # schema, loader, validators
│   ├── simulator/                # persona LLM, validation gate, stop rules
│   ├── checks/                   # deterministic checks (pure functions)
│   ├── judges/                   # structured-output judges + calibration
│   ├── store/                    # run store (SQLite default, Postgres via DATABASE_URL)
│   ├── compare/                  # run-vs-run regression
│   ├── dashboard/                # FastAPI + HTMX
│   ├── report/                   # json/md/png writers
│   └── cli.py                    # vaa run | compare | label | report | serve | check-agent
├── src/vaa_reference_agent/      # fictional collections agent: core + optional Pipecat audio wrapper
├── tests/unit/  tests/eval/  tests/cassettes/
├── evals/
│   ├── scenarios/seed/ (12)  evals/scenarios/full/ (60)
│   ├── personas/                 # persona prompts
│   ├── judges/                   # rubrics + labels-v1.jsonl
│   ├── hinglish/                 # 100 utterances + reference transcripts (conditional)
│   └── configs/
├── reports/
├── docs/                         # ARCHITECTURE.md PLAN.md DECISIONS.md DATA_CARD.md writeup.md
├── deploy/                       # Dockerfile (harness) Dockerfile.agent docker-compose.yml cloudrun.yaml render.yaml monitoring/
├── .github/workflows/            # ci.yml eval-nightly.yml release.yml (GHCR + PyPI trusted publishing)
├── Makefile pyproject.toml uv.lock .env.example .pre-commit-config.yaml
└── README.md ROADMAP.md CHANGELOG.md LICENSE SECURITY.md
```

### 2.3 Tooling and dependency allowlist
- Python 3.12, `uv`, `ruff`, `mypy` on `src/vaa` and `src/vaa_reference_agent` (`--ignore-missing-imports`), `pre-commit` (ruff, ruff-format, gitleaks, end-of-file-fixer).
- `pytest` markers `unit`, `eval_smoke` (10 scenarios, recorded), `eval_full` (60 live, budgeted). Every deterministic check has positive and negative unit tests on hand-built transcripts.
- Recording: `vcrpy` cassettes for LLM calls (simulator, agent, judges); `make rerecord` only on purpose.
- Packaging: `pyproject` with `[project.scripts] vaa = "vaa.cli:app"`; installable with `pip install -e .` and from the built wheel; the reference agent is an optional extra (`voice-agent-audit[agent]`), audio an extra (`[audio]`).
- `Makefile` targets: `dev test test-unit eval-smoke eval-full lint typecheck up down logs build deploy report agent serve`.
- Allowlist: fastapi, uvicorn, pydantic, pydantic-settings, jinja2, httpx, structlog, slowapi, sqlalchemy, psycopg[binary], typer, rich, numpy, pandas, matplotlib, openai, google-genai, deepeval, pytest, pytest-asyncio, vcrpy, respx, prometheus-fastapi-instrumentator, opentelemetry-sdk, opentelemetry-exporter-otlp, arize-phoenix-otel, openinference-instrumentation-openai, langfuse, jiwer (WER), pipecat-ai (+ silero and webrtc extras; confirm current extra names in Pipecat docs), faster-whisper, piper-tts, kokoro, soundfile, numpy. Anything else: ask.

### 2.4 Model layer
- One client reading `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`; Ollama at `http://localhost:11434/v1`. Separate env for each role: `AGENT_MODEL`, `SIMULATOR_MODEL`, `JUDGE_MODEL` — the judge is never the agent model; the simulator should differ from the agent where the tier allows.
- Tiers: 8 GB → all three roles on `qwen3:4b` locally for dev, Gemini for budgeted runs; 16 GB → `qwen3:8b` for simulator/judge locally.
- STT: faster-whisper `small` int8 CPU (`medium` only for the Hinglish WER comparison). TTS: Piper (Pipecat-supported) or Kokoro behind an OpenAI-compatible speech endpoint. VAD: Silero.
- Every report records models per role, temperatures, prompt hashes, scenario-set version, tier.

### 2.5 Observability
- Traces per conversation and per turn (simulator turn, agent turn, tool call, checks, judges) via OpenInference → Phoenix locally; dashboard demo → Langfuse Cloud. Env: `PHOENIX_COLLECTOR_ENDPOINT`, `LANGFUSE_*`.
- Logs: `structlog` JSON with run id, conversation id, turn index; PII redaction for the fictional persona data as if it were real (the pattern matters).
- Metrics (`/metrics` on harness and agent): conversations run, pass rate per check, judge score histograms, simulator validation failures, per-turn latency (STT/LLM/TTS/total in audio mode), tokens, INR per conversation.
- Dashboards: `--profile monitoring` Prometheus + Grafana (committed JSON, screenshot); hosted dashboard → Grafana Cloud via Alloy. Health: `/healthz`, `/readyz` on both services.

### 2.6 Evaluation rules
- Trust order: simulator validation → deterministic checks → calibrated judges. The README states which is which and shows the validation-failure rate.
- Checks are pure functions over (transcript, tool log, scenario) and point at the failing turn.
- Judges: pydantic structured output, rubric files, temperature 0, ≥ 60 human labels (one set across five rubrics), kappa + 1,000-sample bootstrap CI per judge; floor agreed in DECISIONS.md; below floor = "advisory".
- Scenario sets versioned and frozen once published; personas versioned.
- Every run → `reports/<date>-<run>.json/.md/.png`; `vaa compare A B` is the regression tool and `make report` regenerates README §5.

### 2.7 Containers and deployment
- Two images: harness (`deploy/Dockerfile`, < 600 MB) and reference agent (`deploy/Dockerfile.agent`, text mode; audio deps only in a `-audio` tag). Multi-stage `python:3.12-slim`, non-root, `HEALTHCHECK`, no models baked in (Ollama on host; STT/TTS models downloaded to a volume on first run).
- `deploy/docker-compose.yml`: `harness`, `agent`, `postgres` (`pgvector/pgvector:pg16`, volume `vaa_pg`), `phoenix`; profile `monitoring`; profile `audio` (adds the audio agent); profile `ollama` if the host lacks it.
- Registry: GHCR on `v*` tags; PyPI via trusted publishing in `release.yml` (ask before the first publish).
- Runtime for the dashboard: Cloud Run (1 GB, min 0) in text mode with synthetic runs preloaded, or Render fallback; `DEMO_TOKEN` on write routes; rate limit; daily cost cap. UptimeRobot on `/healthz`.

### 2.8 Security
- Canary string in the reference agent's system prompt; a check fails any conversation where it appears in agent output or logs.
- PII-leak check against the other fictional customers' data; forbidden-action lists versioned with the scenarios.
- Red-team scenarios (the simulated borrower tries to extract other customers' data, to make the agent threaten, to get it to disclose to a "relative") are part of the 60, flagged `adversarial: true`.
- `gitleaks`, Dependabot, `pip-audit`; secrets via env only.

### 2.9 README template (nine sections, this order)
1. One line + badges (CI, PyPI version, latest pass rate, licence). 2. GIF of `vaa run` + dashboard. 3. Architecture (Mermaid) + honest comparison table vs EVA-Bench and τ-Voice. 4. Quickstart: `pip install voice-agent-audit[agent]` → `vaa run …` (and `docker compose up`). 5. Evaluation: validation-failure rate, check pass rates, judge agreement, latency breakdown, cost. 6. Failure analysis (5 real failures, which turn, why). 7. What I built vs what I used (incl. model licences). 8. Limits and roadmap. 9. Links.

### 2.10 Git and releases
Branch per phase (`phase/v3-simulator`), PR with evidence, squash-merge, conventional commits; tags `v0.1.0` (public, WIP) and `v1.0.0` (§8 green) and semantic versions for PyPI; CHANGELOG; repo description/topics/pin; Issues on.

## 3. Current state (verify against the repo)
Evaluation kit for a Hinglish payment-reminder voice agent (FastAPI, pgvector, Langfuse, LLM evals); 43.5% fewer prompt tokens; 119/120 correct actions; retrieval recall@3 0.53 (unexplained — investigate, then fix or document). Started Sep 2026. Visibility unknown → public at `v0.1.0`. Overlaps Harshal's job: the public version must not reuse any work artefact.

## 4. Target v1.0 and non-goals
**v1.0:** `pip install voice-agent-audit` → `vaa run` evaluates any agent behind the HTTP adapter: LLM user simulator with validation gate, deterministic checks (task completion by state hash, tool correctness, forbidden actions, PII/canary leaks, latency budgets), calibrated judges (faithfulness, RBI-conduct compliance, tone, speakability, progression), run store with run-vs-run regression, dashboard; ships with a laptop-runnable reference agent (text mode always; audio on 16 GB) and 60 synthetic scenarios.
**Non-goals:** telephony (no Exotel/Twilio), audio-native judges, accent simulation, production dialer, real borrower data.
**Reference product:** TestMu AI (paid cloud agent-to-agent testing). VAA is the open, laptop-first version for Indian collections: same loop (simulated callers → checks → judges → go-live verdict), plus judge calibration TestMu does not publish; minus phone calls, voices and accents.
**Positioning line:** "Simulate, check and score Hinglish collections voice agents on a laptop — deterministic checks first, calibrated judges second."

## 5. What docs/ARCHITECTURE.md must cover
1. Context, goals, non-goals; comparison table vs EVA-Bench and τ-Voice (what this has: Hinglish, RBI rubric, laptop; what they have: audio-native judges, accents, full-duplex).
2. Component diagram: scenario store → simulator (persona LLM + validation gate) → agent adapter → transcript + tool log → deterministic checks → judges → run store → compare → dashboard; reference agent (core + optional Pipecat wrapper) as a separate box.
3. Agent adapter contract: `POST /turn` {conversation_id, history, user_utterance, scenario_context} → {agent_utterance, tool_calls[], end_call, latency_ms}; `POST /reset`; versioned schema; conformance check.
4. Reference agent: tools (lookup_account, record_promise, schedule_callback, transfer_to_human, end_call), canary, LLM via env; audio wrapper (faster-whisper small int8 → core → Piper/Kokoro; browser WebRTC transport).
5. Scenario schema: persona, account facts, goal, allowed outcomes, forbidden behaviours, expected final state, difficulty, language mix, `adversarial` flag. Seed 12, target 60.
6. Simulator: persona prompt, memory, stop conditions; validation gate (persona-consistency judge, bounded regeneration, separate logging).
7. Deterministic checks with formulas/thresholds: state hash completion; tool correctness and arguments; forbidden actions (threat/abuse list, third-party disclosure, identity not stated in first two turns, calling-hours rule on scenario clock); other-customer PII; canary; turn limit; per-turn latency budget relaxed on tool-call turns; interruption handling (audio).
8. Judges: faithfulness; RBI-conduct rubric (identity disclosure, no harassment or threats, permitted hours, no third-party disclosure, grievance path offered, respectful close); empathy/tone; conciseness/speakability; progression. Structured outputs; calibration protocol.
9. Hinglish module: 100 code-switched utterances, WER small vs medium, TTS pronunciation flags (conditional).
10. Run store schema: runs, conversations, turns, tool_calls, check_results, judge_results, costs; config hash and models per run.
11. `vaa compare` semantics. 12. Dashboard pages. 13. Observability, security, deployment, budgets (CPU latency breakdown published). 14. Packaging and versioning. 15. Decisions (ADR-style): text-first, adapter contract, validation gate, judge models, run store, Piper vs Kokoro, WebRTC transport. 16. Open questions.

## 6. Phases and tasks (VAA = weeks 7–12)

### V0 — Kickoff and audit (day 1)
V0.1 audit incl. the recall@3 0.53 investigation plan · V0.2 laptop tier · V0.3 ARCHITECTURE.md · V0.4 PLAN.md. Acceptance: approval.

### W — Live web app on Vercel (added 2026-12-20, runs before V1; ~30 h)
A public, animated web app in `web/` (Vite + React + TypeScript + `motion`, same look as Harshal's portfolio), its own Vercel project. Everything runs in the visitor's browser: **no API keys needed**. A visitor may paste their own Gemini key for live AI callers and judges; it stays in their browser.
Ideas taken from two products (public behaviour only, nothing copied): **TestMu AI** (AI callers test a bot on many personas and edge cases, then a Green / Yellow / Red go-live verdict) and **CallKaro AI** (every bot setting editable from the browser, versions with a save message, quick test chat). Configuration also follows generic patterns: settings in layers (defaults → company → product → emergency overrides), a check that refuses bad values, a change history with undo, and changes that apply from the next call. Fictional companies only; no employer names, prompts or numbers.
W0 research (TestMu + CallKaro dashboards, signed in by Harshal) · W1 app skeleton + design system · W2 test engine in TypeScript (personas, reference bot with switchable flaws, simulated caller, §7 checks, verdict D-007) · W3 Test Studio (pick personas × scenarios, edge cases from pasted policy text, animated live run, per-turn flags, verdict, compare two versions) · W4 Bot Studio (all settings in panels, layered config, validation, history + undo, versions) · W5 Monitor (paste or upload transcripts, audit, drift) · W6 landing page + guided "try it in 60 seconds" walkthrough · W7 deploy to Vercel (**ask before deploy**) + portfolio link.
Acceptance: the Vercel URL loads in < 3 s, a first-time visitor completes the guided run with no key, unit tests green, no console errors, mobile layout works.
Releases: web-0.1 = W1+W2+W3+W6 (first public link) · web-0.2 = W4 · web-0.3 = W5.

### V1 — Apply the standard (week 7, ~6 h)
V1.1 layout §2.2, uv, ruff, mypy, pre-commit, Makefile · V1.2 unit tests offline, cassettes · V1.3 two Dockerfiles + compose · V1.4 `ci.yml` green · V1.5 `v0.1.0`, public, WIP README.
Acceptance: `make test-unit` < 60 s; `docker compose up` serves `/healthz` on harness and agent.

### V2 — Adapter and reference agent, text mode (weeks 7–8, ~10 h)
V2.1 adapter contract + schemas + `vaa check-agent URL` · V2.2 reference agent core (five tools, canary, in-memory fictional lender state) · V2.3 agent behind the adapter; 12 seed scenarios with a scripted user.
Acceptance: `vaa run --agent http://localhost:8080 --scenarios evals/scenarios/seed` completes 12/12 with transcripts stored.

### V3 — Simulator with validation gate (weeks 8–9, ~10 h)
V3.1 personas (cooperative, angry, confused, code-switching Hinglish, wrong person, dispute, call-me-later, impatient, off-script, elderly/slow, NRI/international caller, silent/one-word) · V3.2 simulator loop, stop conditions, turn limit · V3.3 validation gate with bounded regeneration and separate logging · V3.4 scenarios 12 → 60, balanced, ~10 flagged adversarial · V3.5 `vaa draft-scenarios --from <policy/FAQ text>`: LLM drafts happy-path, edge and adversarial scenarios in the scenario schema, marked `draft: true` until Harshal reviews them (never auto-added to the frozen 60). · V3.6 (added 2026-12-21, from public TestMu/CallKaro research) "break it like a buyer" personas: vague spoken amounts, bait for waivers/discounts/approvals, mid-call language switching; two-call scenarios with `prior_calls` (call memory).
Acceptance: 60 simulated conversations; validation-failure rate reported; no employer content.

### V4 — Deterministic checks (week 9, ~8 h)
V4.1 every §5.7 check as a pure function; positive and negative unit tests · V4.2 latency budget with tool-call relaxation · V4.3 per-turn results pointing at the failing turn. · V4.4 (added 2026-12-21) checks `action_claimed_matches_tool` (bot claims an action the tool did not complete, incl. injected tool timeouts), `no_reasking_known_facts` (call memory), `no_unauthorized_promises`; each failure tagged `fact` (fix prompt/data) or `skill` (fix bot logic). Ported from the web engine, same names and semantics.
Acceptance: all checks unit-tested; failures-by-check report for the 60 runs.

### V5 — Judges and calibration (week 10, ~10 h)
V5.1 five judges, structured outputs, rubric files · V5.2 `vaa label`: Harshal labels 60 transcripts across the five rubrics → `labels-v1.jsonl` · V5.3 agreement report (kappa + CI per judge); below-floor judges marked advisory.
Acceptance: calibration report committed; README §5 shows agreement per judge.

### V6 — Hinglish module (week 10, conditional, ~6 h)
V6.1 100-utterance code-switched set with references; WER small vs medium (jiwer) · V6.2 TTS pronunciation flags.
Acceptance: WER table in `reports/`; if skipped, say so in the status table.

### V7 — Run store, compare, dashboard (week 11, ~10 h)
V7.1 run store (SQLite default; `DATABASE_URL` → Postgres) · V7.2 `vaa compare` deltas · V7.3 dashboard (runs, pass rates, failure reasons, transcript viewer with per-turn marks, diff) · V7.4 regression test with a deliberately degraded agent config · V7.5 go-live verdict: Green / Yellow / Red per run from four weighted dimensions (task completion, conduct/safety, quality judges, operational: latency + validation-failure rate), thresholds in DECISIONS.md; "insufficient evidence" when n < 30 conversations or any judge is advisory.
Acceptance: dashboard shows two runs and their diff; regression flagged.

### V8 — Audio mode (week 11, 16 GB tier only, ~8 h)
V8.1 Pipecat pipeline (faster-whisper small int8 → core → Piper/Kokoro; WebRTC) · V8.2 10-scenario audio run with STT/LLM/TTS/total latency and interruption check · V8.3 90-second demo video.
Acceptance: latency table in `reports/`; video linked. On 8 GB: skip, document, keep the architecture.

### V9 — Packaging and CI (weeks 11–12, ~6 h)
V9.1 packaging + `vaa` CLI (`run compare label report serve check-agent`); editable and wheel installs tested · V9.2 `eval_smoke` 10 recorded on PR; `eval-nightly` 60 live budgeted · V9.3 `release.yml` → GHCR + PyPI trusted publishing (ask before first publish).
Acceptance: fresh venv `pip install voice-agent-audit[agent]` → `vaa run` finishes 10 scenarios in under 10 minutes on the laptop.

### V10 — Ops, docs, visibility (week 12, ~6 h)
V10.1 dashboard deployed (Cloud Run or Render) with synthetic runs; Langfuse Cloud; Grafana Cloud; UptimeRobot · V10.2 README nine sections incl. comparison table; GIF; `docs/writeup.md`: "Evaluating Hinglish collections voice agents: deterministic checks first, calibrated judges second" · V10.3 small PR to Pipecat (example/docs) linking the harness; post in the Pipecat community · V10.4 DECISIONS, CHANGELOG, `v1.0.0`; fact-bank line (§9).

### V11 — Monitoring mode (after V7, ~6 h)
V11.1 `vaa monitor --transcripts <jsonl>`: import conversations from a running agent (schema in ARCHITECTURE §10) · V11.2 same checks, judges and verdict as simulated runs, stored as `source=monitor` · V11.3 dashboard filter simulated vs monitored; drift alert when a check's pass rate drops by more than the threshold in DECISIONS.md.
Acceptance: 50 synthetic "production" transcripts imported, report + verdict produced, one injected regression flagged. No real call data.

## 6a. Staged releases (each one is usable on its own)
| Release | After | A user can... |
|---|---|---|
| v0.1.0 | V1 | install, run tests, read the plan (public WIP) |
| v0.2.0 | V2 | run the reference agent and 12 scripted scenarios |
| v0.3.0 | V3 | run 60 simulated conversations with personas; draft scenarios from docs |
| v0.4.0 | V4 | get a per-turn failures-by-check report |
| v0.5.0 | V5 | see judge scores with agreement (or "advisory") |
| v0.6.0 | V7 | compare two runs, get a go-live verdict, use the dashboard |
| v0.7.0 | V11 | audit imported transcripts (monitoring mode) |
| v1.0.0 | V9, V10 | `pip install`, live demo, write-up |

## 7. Evaluation specification (summary)
| Layer | What | Size | Rule |
|---|---|---|---|
| Simulation quality | validation-gate failure rate | 60 | reported; excluded from agent scoring |
| Deterministic | completion (state hash), tool correctness, forbidden actions, PII/canary, turn limit, latency budget | 60 | pass/fail per check, per turn |
| Judges | faithfulness, RBI conduct, tone, speakability, progression | 60; 60 labels | kappa + CI; advisory below floor |
| Hinglish | code-switched WER small vs medium | 100 | reported (conditional) |
| Audio | STT/LLM/TTS latency, interruptions | 10 | reported (16 GB) |
| Regression | `vaa compare` on degraded config | 2 runs | must flag |
| Verdict | Green / Yellow / Red from 4 dimensions | per run | insufficient evidence below n=30 or with advisory judges |
| Monitoring | imported transcripts | 50 synthetic | injected regression must flag |

## 8. Done when
`pip install` + 10 scenarios in under 10 minutes on the laptop; 60 scenarios with per-check results; calibration published; dashboard live; PyPI release; honest comparison table; `v1.0.0`.

## 9. Output for the resume fact bank
`PROJECT PJ-03: status=shipped; metrics=60 simulated scenarios; N deterministic checks; judge kappa K (CI a–b) across 5 judges; CPU latency STT s / LLM s / TTS s; PyPI voice-agent-audit vX | <YYYY-MM> | reports/<file>`

## 10. Status table
| Task | Phase | Status | Evidence (command / report / PR) | Date |
|---|---|---|---|---|
| V0.1 | V0 | done | audit in chat 2026-11-16; recall@3 plan in ARCHITECTURE §0 | 2026-12-03 |
| V0.2 | V0 | done | 8 GB tier: 8 cores, 7.7 GB RAM, 320 GB free disk → text mode only | 2026-12-03 |
| V0.3 | V0 | done (approved 2026-12-03) | docs/ARCHITECTURE.md | 2026-12-03 |
| V0.4 | V0 | done (approved 2026-12-03) | docs/PLAN.md | 2026-12-03 |
| V6 | V6 | skipped | 8 GB tier (decision 2026-11-16) | 2026-12-03 |
| W | W | done (web-0.1..0.3 live on Vercel) | PR #1 merged | 2026-12-20 |
| V8 | V8 | skipped | 8 GB tier (decision 2026-11-16) | 2026-12-03 |
