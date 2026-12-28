# Voice Agent Audit v1 — Plan

Draft for approval (V0.4), 2026-12-03. Tier: 8 GB (text mode). Audio tasks (V6, V8) are **skipped** (D-001); they would
be conditional on the 16 GB tier. Every task runs through the PM / Builder / Tester loop (CLAUDE.md). Harshal runs all git
commands; after each task I post the acceptance result and the git commands. Branch per phase: `phase/vN-<name>`.

## Budget for live runs (written before any run, per ROADMAP §2.1)
A 60-conversation live run: agent and simulator are local (0 paid calls). Judges: 5 per conversation = 300 Gemini calls;
validation-gate judge stays local. Expected ≤ 300 paid calls; caps `RUN_BUDGET_MAX_CALLS=350`, `RUN_BUDGET_MAX_USD=1.00`.
Target INR 0 on the free tier; if the free quota runs out the run aborts with a partial report.

## Tasks
| ID | Task | Files touched | Acceptance command → expected | h | Depends | Risks |
|---|---|---|---|---|---|---|
| **V1** | **Apply the standard** → release v0.1.0 | | | | | |
| V1.1 | Layout §2.2 (`src/vaa`, `src/vaa_legacy`), uv, ruff, mypy, pre-commit, Makefile | src/**, pyproject.toml, Makefile, .pre-commit-config.yaml, uv.lock | `make lint typecheck` → 0 errors | 2.5 | V0 approval | Large move breaks imports; mitigated by keeping legacy tests green |
| V1.2 | Unit tests offline, markers `unit` / `eval_smoke` / `eval_full`, vcrpy cassettes, slow fuzz test marked | tests/unit/**, tests/cassettes/ | `make test-unit` → green in < 60 s | 1.5 | V1.1 | Low RAM: current full suite hangs in one process |
| V1.3 | `deploy/Dockerfile` (harness) + `deploy/Dockerfile.agent` + compose (harness, agent, postgres, phoenix) | deploy/** | `docker compose -f deploy/docker-compose.yml up -d` then `curl :8000/healthz` and `:8080/healthz` → 200 | 1.5 | V1.1, V2.2 stub | Disk; image size < 600 MB |
| V1.4 | `ci.yml` (lint, typecheck, unit) green | .github/workflows/ci.yml | Actions run on the PR → green | 0.5 | V1.2 | - |
| V1.5 | `v0.1.0` tag, public WIP README, DATA_CARD.md, SECURITY.md, .env.example | README.md, docs/DATA_CARD.md, SECURITY.md, CHANGELOG.md | `git tag` shows v0.1.0 (Harshal) | 0.5 | V1.4 | - |
| **V2** | **Adapter + reference agent** → v0.2.0 | | | | | |
| V2.1 | Adapter schemas + `vaa check-agent URL` | src/vaa/adapter/** | `vaa check-agent http://localhost:8080` → all conformance checks pass | 2.5 | V1 | - |
| V2.2 | Reference agent core: 5 tools, canary, in-memory fictional state, `/turn` `/reset` `/healthz` | src/vaa_reference_agent/** | `pytest -m unit tests/unit/test_reference_agent*.py` → green | 3.5 | V2.1 | qwen3:4b tool-calling reliability |
| V2.3 | 12 seed scenarios + scripted user + transcripts stored | evals/scenarios/seed/*.yaml, src/vaa/scenarios/** | `vaa run --agent http://localhost:8080 --scenarios evals/scenarios/seed` → 12/12 completed, transcripts in run store | 4 | V2.2, V7.1 minimal | Run store needed early: ship a minimal SQLite store here |
| **V3** | **Simulator** → v0.3.0 | | | | | |
| V3.1 | 12 personas (incl. impatient, off-script, elderly, NRI, silent) | evals/personas/** | `pytest tests/unit/test_personas.py` → 12 valid persona files | 1.5 | V2 | - |
| V3.2 | Simulator loop, stop conditions, turn limit | src/vaa/simulator/** | `pytest -m unit tests/unit/test_simulator*.py` → green (cassettes) | 3 | V3.1 | Small model drifts off persona |
| V3.3 | Validation gate, bounded regeneration, separate logging | src/vaa/simulator/gate.py | unit tests with injected bad turns → regenerated / `simulator_failed` as specified | 2.5 | V3.2 | Gate too strict → high failure rate |
| V3.4 | Scenarios 12 → 60, balanced, ~10 adversarial | evals/scenarios/full/** | `vaa scenarios validate evals/scenarios/full` → 60 valid, ≥ 10 adversarial, balance table printed | 3 | V3.3 | Employer content: none allowed; data card review |
| V3.5 | `vaa draft-scenarios --from <text>` → drafts marked `draft: true` | src/vaa/scenarios/draft.py | on `evals/configs/sample_policy.md` → ≥ 10 valid draft scenarios, none added to the frozen 60 | 4 | V3.4 | LLM drafts need human review |
| **V4** | **Deterministic checks** → v0.4.0 | | | | | |
| V4.1 | All §7 checks as pure functions, positive + negative tests | src/vaa/checks/** | `pytest -m unit tests/unit/test_checks*.py` → every check has ≥ 1 pass and ≥ 1 fail test | 5 | V2 | - |
| V4.2 | Latency budget with tool-call relaxation | src/vaa/checks/latency.py | unit tests at 3.9 / 4.1 / 7.9 / 8.1 s | 1 | V4.1 | CPU latency noisy |
| V4.3 | Per-turn results + failures-by-check report for 60 runs | src/vaa/report/** | `vaa report <run>` → `reports/<date>-<run>.md` with a failures-by-check table | 2 | V4.1, V3.4 | - |
| **V5** | **Judges + calibration** → v0.5.0 | | | | | |
| V5.1 | 5 judges, rubric files, structured output | src/vaa/judges/**, evals/judges/*.md | cassette tests: each judge returns valid schema on 3 recorded transcripts | 4 | V4 | Gemini quota |
| V5.2 | `vaa label` for 60 transcripts × 5 rubrics (**Harshal labels**). Changed by D-025: 60 blind chats (`scripts/make_label_chats.py`) × 2 questions; page and import are the next slice | src/vaa/judges/label.py | `evals/judges/labels-v1.jsonl` has 60 rows (Harshal's work, ~3-4 h of labelling) | 2 + Harshal | V5.1 | Labelling time |
| V5.3 | Agreement report, kappa + CI, advisory marking | src/vaa/judges/calibration.py | `vaa calibrate` → `reports/calibration-v1.md` with 5 rows | 2 | V5.2 | Low kappa → judges advisory (allowed) |
| **V6** | Hinglish module | - | **skipped (8 GB tier)** | 0 | - | - |
| **V7** | **Run store, compare, dashboard, verdict** → v0.6.0 | | | | | |
| V7.1 | Run store (SQLite; Postgres via DATABASE_URL) | src/vaa/store/** | unit tests on both (Postgres test skipped without DATABASE_URL) | 2.5 | V2.3 minimal | Migrations |
| V7.2 | `vaa compare A B` | src/vaa/compare/** | on two stored runs → `reports/compare-*.md`, exit 1 on regression | 2 | V7.1 | - |
| V7.3 | Dashboard (runs, pass rates, failures, transcript viewer, diff) | src/vaa/dashboard/** | `vaa serve` → pages return 200; transcript shows per-turn marks | 3.5 | V7.2 | - |
| V7.4 | Regression test with degraded agent config | tests/eval/test_regression.py | degraded run vs baseline → regression flagged | 1 | V7.2 | - |
| V7.5 | Go-live verdict (D-007) | src/vaa/report/verdict.py | unit tests for Green / Yellow / Red / insufficient evidence | 2 | V7.1, V5.3 | Thresholds may need tuning |
| **V8** | Audio mode | - | **skipped (8 GB tier)** | 0 | - | - |
| **V11** | **Monitoring mode** → v0.7.0 | | | | | |
| V11.1 | `vaa monitor --transcripts <jsonl>` import | src/vaa/monitor/** | 50 synthetic transcripts imported, `source=monitor` | 2 | V7.1 | Input format variety |
| V11.2 | Checks, judges, verdict on imported runs | src/vaa/monitor/** | `reports/` monitor report + verdict | 2 | V11.1, V7.5 | - |
| V11.3 | Dashboard filter + drift alert | src/vaa/dashboard/** | injected regression in batch 2 → drift alert shown | 2 | V11.2 | - |
| **V9** | **Packaging + CI** | | | | | |
| V9.1 | typer CLI (`run compare label report serve check-agent monitor draft-scenarios`), wheel + editable installs | src/vaa/cli.py, pyproject.toml | fresh venv: `pip install dist/*.whl[agent]` → `vaa run` 10 scenarios < 10 min | 2 | V7 | - |
| V9.2 | `eval_smoke` (10 recorded) on PR; `eval-nightly` 60 live budgeted | .github/workflows/** | PR run green with cassettes | 2 | V9.1 | Secrets in CI |
| V9.3 | `release.yml` → GHCR + PyPI trusted publishing (**ask before first publish**) | .github/workflows/release.yml | dry run on TestPyPI | 2 | V9.2 | Irreversible publish |
| **V10** | **Ops, docs, visibility** → v1.0.0 | | | | | |
| V10.1 | Dashboard deployed with synthetic runs; Langfuse; Grafana; UptimeRobot | deploy/** | public URL `/healthz` 200 | 3 | V9 | Cost cap |
| V10.2 | README 9 sections, GIF, docs/writeup.md | README.md, docs/** | every README number links to a `reports/` file | 2.5 | V10.1 | - |
| V10.3 | Pipecat example PR + community post (**ask before posting**) | external | PR link | 1 | V10.2 | Public action |
| V10.4 | DECISIONS, CHANGELOG, v1.0.0, fact-bank line | docs/**, CHANGELOG.md | tag v1.0.0 (Harshal) | 0.5 | all | - |

Total ≈ 88 h of build work plus Harshal's labelling and reviews.

## Order
V1 → V2 (with a minimal run store) → V3 → V4 → V5 → V7 → V11 → V9 → V10. A release is tagged at the end of each phase (ROADMAP §6a).
