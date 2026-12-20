# CallKaro AI: how it makes a voice bot configurable and testable

Seen in Harshal's own account on 2026-12-20 (read only: nothing was run, saved or called), plus his notes from 17 Dec.
Only product behaviour is recorded here; no account ids, prompts or call data.

## The bot editor (one screen, three columns)
| Column | What is there |
|---|---|
| Left | Prompt in six boxes: Role, Goal, Instructions, Call Flow, Guardrails, Rebuttals; `{{variable}}` placeholders; "Edit with AI" |
| Middle | About 20 settings panels, each a collapsed row with an info icon: phone numbers, model, voice, transcriber, fillers, call start and end, prompt snippets, agent configuration (silence, interruptions, language switching), call memory, call settings, functions (tools), knowledge bases, after-call report fields, webhook, language switch, call transfer, WhatsApp, call variables, pronunciations |
| Right | Test Audio, Test Chat, Variables |
Top bar: version picker (language + version), New Version, Update (save with a commit name and message), Test Call.

## QA Suites (testing)
- **Test cases**: id, name, type (hand-written, AI-generated, from CLI), numbered success criteria in plain sentences, AI or human tester, priority P0-P3, "pillar" (Technical, Call Flow, Business, Humanization), which suites contain it.
- Each case runs several times ("epochs"); a grader scores it; a threshold decides pass.
- **Certification gate per version and language**: overall weighted accuracy ≥ 95%, zero P0 failures, every tested pillar ≥ 90%, P1 pass rate ≥ 95%. Failing → version "Blocked".
- **Staleness**: a version with commits after its last QA run is "Out of date", with a "Re-run" call to action and "Worse −20" style deltas versus the last run.
- Overview cards: languages certified, suites to re-run, human tests to do, failing test cases ("See fix first").
- Views: Overview, Test cases, Test suites, Runs, Compare (any two versions or commits), Pillars, Issues, History.
- Live traffic: route order Rules → Traffic split (A/B) → Published version fallback, per language.

## Audit strategy (monitoring live calls)
- A plain-text guide telling the audit model what to focus on ("Generate with AI" helper).
- Filters choosing which calls get audited: version, call type, hang-up reason, duration, drop-off reason, conversion, yes/no after-call fields.
- Sampling: percentage of eligible calls per hour and a maximum per hour; optional re-transcription for transcript-quality checks.

## KPI Manager (root-cause analysis)
- An "RCA" agent with its own prompt: which calls to look at, compare failed vs successful calls, find the step where things break.
- Tabs: RCA Prompt, Data Sources, KPI Metrics, Report; switches for Auto RCA and Auto Report.

## What Voice Agent Audit takes from this (ideas, rebuilt from scratch)
1. Bot Studio in three columns: prompt boxes · settings panels · test chat.
2. Versions saved with a message; compare any two.
3. Test cases with numbered success criteria, priority, pillar and epochs.
4. A certification gate next to the go-live verdict: "Blocked" vs "Certified", and "Out of date" when settings changed after the last run.
5. Monitor: audit guide text, filters and a sample rate.
6. "Why did it fail?" panel: compares failing and passing conversations and names the turn/stage, persona and check that fail most (rule-based, no key needed).
