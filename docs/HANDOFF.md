# Handoff: state of the project (2026-12-28)

Read this first when starting a new coding-agent session on this repo.

## Where things are
- Repo: `C:\Users\bhamb\Voice_Agent_Audit` (GitHub `Harshaaalll/Voice_Agent_Audit`, MIT). Work branch `phase/v1`; `main` is
  what Vercel deploys. Tag `v0.1.0` is out (roadmap V1 done).
- Live web demo: https://voice-agent-audit-y1g9.vercel.app/ (Vercel project `voice-agent-audit-y1g9`, root `web`, Vite).
  The other Vercel project `voice-agent-audit` is a broken first attempt; it causes failure emails and should be deleted.
- CI: `.github/workflows/ci.yml` (lint, typecheck, unit, legacy, web, docker, audit) and nightly `eval.yml`. Green as of
  2026-12-28.

## Just finished
- Reference agent in its own package `src/vaa_reference_agent` (D-019). Still a rule-based stub.
- `vaa check-agent URL` (D-020): connection check with a 1,532-case synthetic dataset.
- Live site split into 8 real pages, checked on the live address (all 8 return 200, unknown paths 404).
- Short README with a recorded demo; older details moved to `docs/LEGACY.md`.

## Next steps
1. V2.2: reference agent driven by a real language model, with five tools. Debate and a sample screen first. Ask before any
   run of 1,000+ real-model calls.
2. V2.3: 12 seed scenarios end to end, then simulator and checks in Python with results saved in `reports/`.
3. A phone page where the user labels about 60 chats, then judge vs human agreement. Agents never fill in labels.
4. A results page on the live site that uses only numbers from `reports/`.
5. User action: delete the old Vercel project `voice-agent-audit` (not the `-y1g9` one).

## How the user wants to work
- Plain, simple language. Ask doubts and build confirmations as multiple-choice questions.
- Use the PM / Builder / Tester loop (`.claude/skills/pm-builder-tester/SKILL.md`, rules in `CLAUDE.md`); log each round in
  `docs/loop-log.md`. Parallel agents are welcome when their files do not overlap.
- The main session commits, pushes and updates `main` when local checks and CI are green. Short commit messages, no
  co-author lines.
- Test each feature on 1,000+ distinct synthetic cases. Show a screen for every iteration. Keep replies short.
- Report only measured numbers; label mock or unreviewed results.
- The repo is public: no employer names, prompts, numbers or code; only fictional lenders ("Sunrise Finance").

## Machine notes (Windows laptop)
- 7.7 GB RAM: run heavy test suites per file. Windows blocks `uv run pytest`; use `uv run python -m pytest` or
  `uv run python scripts/dev.py <target>` (no `make`).
- Port 5180 belongs to another app of the user's; use other ports for previews.
- Docker Desktop is usually off; Docker images are verified in CI.

## Key files
`CLAUDE.md`, `ROADMAP.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (D-004 … D-020),
`docs/loop-log.md`, `docs/COMPETITOR_TESTMU.md`, `docs/COMPETITOR_CALLKARO.md`, `docs/DATA_CARD.md`, `CHANGELOG.md`.
