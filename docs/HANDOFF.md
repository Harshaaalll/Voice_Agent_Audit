# Handoff: state of the project (2026-12-28)

Read this first when starting a new coding-agent session on this repo.

## Where things are
- Repo: `C:\Users\bhamb\Voice_Agent_Audit` (GitHub `Harshaaalll/Voice_Agent_Audit`, MIT). Work branch `phase/v1`; `main` is
  what Vercel deploys. Tag `v0.1.0` is out (roadmap V1 done).
- Live web demo: https://voice-agent-audit-y1g9.vercel.app/ (Vercel project `voice-agent-audit-y1g9`, root `web`, Vite).
  The other Vercel project `voice-agent-audit` is a broken first attempt; it causes failure emails and should be deleted.
- CI: `.github/workflows/ci.yml` (lint, typecheck, unit, legacy, web, docker, audit) and nightly `eval.yml`. Green as of
  2026-12-25.

## Just finished (accepted, not yet committed when this was written)
"Production basics" slice: CI dependency audit, robots.txt + sitemap + Open Graph image + JSON-LD, 404 page and in-app
not-found view, error boundary with a local-only scrubbed error log, `web/public/privacy.html`, two prompt-injection
caller personas (17 callers, 17 scenarios), main JS chunk 463 kB. Web tests 644/644. After it is merged to `main`, check
on the live site that an unknown path shows `404.html` and that the social card renders.

## Next steps
1. User actions: delete the old Vercel project; enable GitHub private vulnerability reporting (SECURITY.md relies on it).
2. Roadmap V2 (adapter + reference agent, text mode): adapter contract + `vaa check-agent URL`, reference agent with five
   tools, 12 seed scenarios run end to end. Open decision for the user: keep the agent stub at `src/vaa/agent` or move it to
   `src/vaa_reference_agent` as `docs/ARCHITECTURE.md` says.
3. Later: port web checks to Python (ROADMAP V3.6, V4.4); for the V7 run store add "no N+1 queries, index lookup columns".

## How the user wants to work
- Plain, simple language. Ask doubts and build confirmations as multiple-choice questions.
- Use the PM / Builder / Tester loop (`.claude/skills/pm-builder-tester/SKILL.md`, rules in `CLAUDE.md`); log each round in
  `docs/loop-log.md`. Parallel agents are welcome when their files do not overlap.
- After every accepted build, give the exact `git add` / `commit` / `push` commands. The user runs git writes.
- Report only measured numbers; label mock or unreviewed results.
- The repo is public: no employer names, prompts, numbers or code; only fictional lenders ("Sunrise Finance").

## Machine notes (Windows laptop)
- 7.7 GB RAM: run heavy test suites per file. Windows blocks `uv run pytest`; use `uv run python -m pytest` or
  `uv run python scripts/dev.py <target>` (no `make`).
- Port 5180 belongs to another app of the user's; use other ports for previews.
- Docker Desktop is usually off; Docker images are verified in CI.

## Key files
`CLAUDE.md`, `ROADMAP.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (D-004 … D-018),
`docs/loop-log.md`, `docs/COMPETITOR_TESTMU.md`, `docs/COMPETITOR_CALLKARO.md`, `docs/DATA_CARD.md`, `CHANGELOG.md`.
