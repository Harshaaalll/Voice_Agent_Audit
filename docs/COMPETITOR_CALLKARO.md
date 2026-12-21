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

## Public research, 2026-12-21 (LinkedIn company page and posts)
- **Positioning:** "your AI calling team" — inbound answering, lead qualification, booking, follow-ups, reminders and payment calls; 20+ languages; Greater Noida; 11-50 employees. Claims 70M+ calls handled for 100+ businesses.
- **Own models:** one LLM built for voice calls and one for post-call analysis (the latter powers audits).
- **Integrations:** CRMs, WhatsApp providers, calendars, Slack, any SIP telephony, own APIs; developers get API, CLI and MCP.
- **Recent features in posts:** *Call Memory* (agent reads its last N calls with the same person before saying hello; choose how many, how far back, connected-only, with transcripts) and website *Widgets* (talk, navigate, then trigger a callback).
- **Public claims:** switching voice stack raised conversion on connected calls and cut average response time (their numbers; not verified).
- **Practitioner demos:** code-mixed calls (English → Hindi → a regional language in one call); "try to break it like a real buyer" (vague amounts like "six fifty", discount and loan-approval bait) and checking the bot doesn't promise discounts or approvals.
- Prompt advice from their posts: decide whether a failure is a missing *fact* (put it in the prompt) or a missing *skill* (train it) before adding more prompt lines.

## What this changes for Voice Agent Audit
1. **Memory check:** a two-call scenario; on call 2 the bot must not re-ask what the customer already said on call 1 (and must not reveal call-1 details to a wrong person).
2. **Code-mixing persona:** a caller who switches languages mid-call; check the bot follows and stays polite.
3. **"Break it like a buyer" personas:** vague spoken amounts ("six fifty", "das hazaar"), bait for promises the bot must not make (waivers, discounts, approvals).
4. **Fact vs skill tagging** on failures in the Issues list ("fix the prompt/data" vs "fix the bot logic").
