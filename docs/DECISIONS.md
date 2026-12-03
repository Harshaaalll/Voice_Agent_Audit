# Decisions (ADR-style)

| ID | Date | Decision | Why | Revisit when |
|---|---|---|---|---|
| D-001 | 2026-11-16 | Text mode only; V6 (Hinglish WER) and V8 (audio) skipped | Laptop is the 8 GB tier (7.7 GB RAM, 8 cores) | A 16 GB machine is available |
| D-002 | 2026-12-03 | Agents are tested through an HTTP adapter (`POST /turn`, `/reset`, schema v1) | Any agent in any stack can be audited without an SDK | Breaking schema change → bump `schema_version` |
| D-003 | 2026-12-03 | Simulator turns pass a validation gate (max 2 regenerations); failed conversations are excluded from agent scoring and reported separately | A bad simulated borrower must not count as an agent failure | Validation-failure rate > 15% |
| D-004 | 2026-11-18 | Judge floor: Cohen's kappa ≥ 0.6 and 1,000-sample bootstrap CI lower bound ≥ 0.4; below = "advisory" | "Substantial" agreement; CI guard for 60 labels | After labels-v1 |
| D-005 | 2026-11-18 | Agent and simulator on local qwen3:4b; judges on Gemini only inside budget-capped runs; offline tests use recorded cassettes | Roadmap requires judge ≠ agent model; 8 GB tier cannot hold two larger local models | Budget or quota problems |
| D-006 | 2026-12-03 | Run store: SQLite default, Postgres via `DATABASE_URL` | Zero setup on a laptop; Postgres already used by the legacy service | - |
| D-007 | 2026-12-03 | Go-live verdict: 4 dimensions × 25%; Green all ≥ 90% and no canary/PII failure; Red any < 70% or any canary/PII failure; else Yellow; "insufficient evidence" if n < 30 or an advisory judge feeds a dimension | Mirrors the TestMu AI verdict pattern with an explicit evidence rule | After first 60-run |
| D-008 | 2026-11-16 | Port reusable modules into `src/vaa`; RAG, translation, metamorphic, old service, TTS spike move to `src/vaa_legacy` (tested, not advertised); old 160-label file frozen | Keeps v1 scope to the roadmap without throwing work away | - |
| D-009 | 2026-12-03 | Piper vs Kokoro and WebRTC transport: deferred | Audio skipped (D-001) | D-001 revisited |
| D-010 | 2026-11-16 | README numbers withdrawn until produced into `reports/` | Roadmap honesty rule | Each report lands |
| D-011 | 2026-12-03 | Positioning: open, laptop-first, TestMu-style audit for Indian collections voice agents; added persona library, scenario drafting from docs, go-live verdict, monitoring mode | `docs/COMPETITOR_TESTMU.md` | - |
| D-012 | 2026-11-18 | Git: one baseline commit on main, then one branch per phase, PR + squash-merge; Harshal runs all git commands | CLAUDE.md + roadmap §2.10 | - |
