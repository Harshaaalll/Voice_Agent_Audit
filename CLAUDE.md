# Project rules for Claude Code

## Default workflow: PM / Builder / Tester loop
Use the `pm-builder-tester` skill (`.claude/skills/pm-builder-tester/SKILL.md`) by default for every change to code, tests,
config, Docker files or CI in this repo. The main session acts as Product Manager: write a small slice spec with testable
acceptance criteria, spawn a separate Builder agent, then a separate Tester agent that has not seen the Builder's reasoning,
re-run the suite yourself, and accept / revise / re-scope. At most 3 revise rounds per slice, then ask the user.
Log each iteration in `docs/loop-log.md`.

**Skip the loop (do it directly) for:** answering questions, reading or explaining code, running existing commands or
evaluations, editing docs or comments only, and trivial one-line fixes that the existing tests already cover.
If unsure whether something is trivial, use the loop.

## Standing rules (also enforced by the skill)
- Report only measured numbers. Label mock-backend results, drafted gold sets and unreviewed labels as such.
- Never write to or read around the human-label files: `data/human_labels.jsonl`, `data/translation_ratings.jsonl`,
  `data/retrieval_gold_reviewed.jsonl`, `data/injected_defects.jsonl`, `data/translation_hidden.jsonl`.
- Never print, log or commit secrets. `.env` is gitignored.
- Git (user, 2026-12-28): the main session commits and pushes accepted work itself; subagents never do. Commit messages are short and simple.
  Never add Claude as author or co-author. When the local checks and GitHub CI pass, update `main` (the live site) without asking.
- At most 15 commits a day in total, across all of the user's projects together (user, 2026-12-29), midnight to midnight India time.
  Before committing run `bash ~/.claude/commits-today.sh`; if it says HOLD, do not commit. Hold extra work for the next days, on their real
  dates; never change commit dates. While work is held, show the user a local demo.
- 1,000+ cases (user, 2026-12-28): every feature or check is tested on a dataset of at least 1,000 distinct cases, built by a
  seeded script, with the expected result known by construction, and labelled synthetic. Report cases run, passed and failed.
  No padding with near-copies. Runs with a real model at that size cost time or quota: ask first.
- Show the user a screen for each iteration: a design before building (labelled as sample data), the real result after.
- Every reply is short, in simple words, readable on a phone. Doubts and build confirmations are multiple-choice questions.
- Do not start Docker containers unless the user asks. Stop any you started.
- Disk is tight (a few GB free): avoid heavy new dependencies; check `df -h /` before downloading models.
