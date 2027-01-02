# Handoff: state of the project (2026-12-31)

Read this first when starting a new coding-agent session on this repo.

## Where things are
- Repo: `C:\Users\bhamb\Voice_Agent_Audit` (GitHub `Harshaaalll/Voice_Agent_Audit`, MIT). Work branch `phase/v1`; `main` is
  what Vercel deploys. Tag `v0.1.0` is out (roadmap V1 done).
- Live web demo: https://voice-agent-audit-y1g9.vercel.app/ (Vercel project `voice-agent-audit-y1g9`, root `web`, Vite).
  The other Vercel project `voice-agent-audit` is a broken first attempt; it causes failure emails and should be deleted.
- CI: `.github/workflows/ci.yml` (lint, typecheck, unit, legacy, web, docker, audit) and nightly `eval.yml`. Green as of
  2026-12-28.

## Just finished
- Practice bot in its own package `src/vaa_reference_agent` (D-019, D-021): rule-based stub by default, a local model with
  five tools and a chat page with `--model`.
- `vaa check-agent URL` (D-020): connection check with a 1,532-case synthetic dataset.
- Live site split into real pages (9 since W9), first checked on the live address with 8 (all 8 return 200, unknown paths 404).
- Short README with a recorded demo; older details moved to `docs/LEGACY.md`.

## Next steps
1. V2.2 is done: practice bot on qwen3:1.7b, baseline 22 of 40 right. To improve it, write a separate set of practice
   messages; do not tune on the 40 in `scripts/run_practice_bot_eval.py`.
2. V4.1 and V2.3 are done: 13 rules in Python (equal to the web rules) and `vaa test-agent` with a real report in
   `reports/practice-bot-12-calls/`. V2.2b is done: Gemini as a
   second model, 39 of 40 right on the same messages. That approved run is used up; ask before any other Gemini run.
3. V5a is built: 60 real bot chats (30 per model, blind) in `evals/judges/chats-v1.jsonl` and the hidden page `/label`. Now the user labels
   them on a phone and sends the file; the main session runs `scripts/import_labels.py FILE`. Then the AI judge (D-025: not one of the
   two bot models) and the agreement numbers. Agents never fill in labels and never tell the user which bot made a chat. The key
   (`evals/judges/key-v1.json`) is not in git; a copy is in the backup folder next to the main checkout.
   While the user is labelling: never change the storage key, the chats or the site's address.
   Next builds, chosen by the user on 2026-12-29, one at a time, design first: read-back test (done, both real runs in
   `reports/readback-20-stories/`; the approved Gemini run is used up); p95 reply time and "stop asking a failing Gemini" (done); interruption test
   (D-028: done, both real runs in `reports/interrupt-20-stories/`; the approved Gemini run is used up); go-live
   checklist page (W9, `/checklist`: done). Before/after test of the check-first rule (D-029): done, both models in
   `reports/check-first-20-stories/`; the approved Gemini run is used up. Since 2026-12-31 the rule is on by default (`--no-check-first` for the old
   bot) and the bot does not save the same promise twice; the second is not measured with a real model. Voice (D-030):
   the 1,008 sentences were heard on 2026-12-31, results in `reports/hearing-1008-sentences/`. 20 of the real mistakes are picked (`evals/readback/stories-v2.jsonl`).
   The user approved one Gemini run of 80 calls for them: done (2027-01-02), results in `reports/real-mishearings-20-stories/`, run used up; the laptop model is open (needs about 1.5 GB free memory)
   (`vaa test-readback --stories evals/readback/stories-v2.jsonl`; `scripts/compare_readback.py` puts two runs side by side). The talking page
   (laptop only, `--speech-python` and `--speech-model`) is built; not tried yet with a real person's voice or together with a real model, and a short video is open. In the read-back test the customer now also corrects a third value, when it is surely the detail.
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
- 7.7 GB RAM, no usable GPU: one model call at a time, agents and suites one after another, unload the model after runs. Run heavy test suites per file. Windows blocks `uv run pytest`; use `uv run python -m pytest` or
  `uv run python scripts/dev.py <target>` (no `make`).
- Port 5180 belongs to another app of the user's; use other ports for previews.
- Docker Desktop is usually off; Docker images are verified in CI.

## Key files
`CLAUDE.md`, `ROADMAP.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (D-004 … D-020),
`docs/loop-log.md`, `docs/COMPETITOR_TESTMU.md`, `docs/COMPETITOR_CALLKARO.md`, `docs/DATA_CARD.md`, `CHANGELOG.md`.
