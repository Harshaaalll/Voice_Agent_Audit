# TestMu AI (formerly LambdaTest): what it does and how Voice Agent Audit is framed against it

Sources: TestMu AI public pages only, read 2026-12-03 (no account access yet). Everything below is the vendor's own
description; none of it has been independently verified.

## What TestMu AI's agent testing does (as described publicly)
| Area | TestMu AI claim | Source |
|---|---|---|
| Approach | "Agent-to-agent testing": an AI evaluator plays the user and talks to your agent over chat, voice (REST, WebSocket, WebRTC) or a real phone number | [agent-to-agent testing](https://www.testmuai.com/agent-to-agent-testing/), [voice agent docs](https://www.testmuai.com/support/docs/voice-agent/) |
| Scenarios | Generated from your own product documents: happy paths, edge cases, adversarial inputs | [voice AI testing](https://www.testmuai.com/voice-ai-testing/) |
| Personas | Library incl. impatient user, confused customer, off-script user, international caller; 200+ voice profiles, 50+ accents, 15 background-noise environments | [agent testing](https://www.testmuai.com/agent-testing/) |
| Quality metrics | 9 metrics scored 0-100% (e.g. hallucination, bias, completeness, context awareness, task completion) | [voice agent docs](https://www.testmuai.com/support/docs/voice-agent/) |
| Call metrics | 30+ phone metrics (first-call resolution, intent recognition, CSAT, containment, voice quality, speech-to-text accuracy), each with a confidence level | [agent testing](https://www.testmuai.com/agent-testing/) |
| Verdict | Every run ends Green / Yellow / Red, rolled up from four dimensions at 25% each (functional completeness, quality standards, risk profile, operational readiness); thin samples are not reported as solid verdicts | [voicebot testing](https://www.testmuai.com/voicebot-testing/), [voice AI testing](https://www.testmuai.com/voice-ai-testing/) |
| CI | `testmu-a2a-cli` and HyperExecute to run evals in pipelines; regression testing guide | [regression guide](https://www.testmuai.com/blog/ai-voice-agent-regression-testing/) |
| Integrations | Pages for LiveKit, Vonage, Cresta, Observe.AI, Deepgram, Retell, Ultimate AI | [LiveKit](https://www.testmuai.com/livekit-testing/) |
| Company | LambdaTest renamed to TestMu AI on 12 Jan 2026; paid cloud platform | [voiceaispace listing](https://www.voiceaispace.com/tool/testmu-ai) |

Not found publicly: how the judges are calibrated, judge-vs-human agreement, or Indian-language / Hinglish coverage.

## Framing (decided 2026-12-03)
**Voice Agent Audit = an open, laptop-first, TestMu-style audit for Indian collections voice agents.**

| | TestMu AI | Voice Agent Audit |
|---|---|---|
| Cost / where it runs | Paid cloud | Free, local (Ollama), Gemini only in budget-capped runs |
| Domain | Any agent | Indian collections: Hinglish, RBI fair-practice conduct |
| Judges | 9 metrics, calibration not published | 5 judges, each with kappa + CI against human labels; below the floor = "advisory" |
| Simulated user | Persona library + voices | Persona library (12) + validation gate that discards off-persona simulator turns |
| Scenarios | Generated from your docs | Generated from your docs (drafts, human-reviewed) + 60 frozen synthetic scenarios |
| Verdict | Green / Yellow / Red | Green / Yellow / Red with a thin-sample rule, computed from committed reports |
| Monitoring | Yes (production calls) | Monitoring mode: same checks and judges over imported transcripts |
| Phone calls, accents, audio quality | Yes | **No** (non-goals; 8 GB laptop is text mode only) |

## Added to ROADMAP.md because of this
V3.1 bigger persona library, V3.5 scenario drafting from docs, V7.5 go-live verdict, V11 monitoring mode.

## Seen in the product (Harshal's free trial, 2026-12-20; nothing generated or run)
- Trial: 7 days, 10,000 credits. Home page lists Agent Testing (chat, voice, video), Agent Assurance (checks every tool call and the data it changed), KaneAI, Test Manager.
- New agent wizard: name → type (Chat, Voice, Video; Phone Caller, IVR, WhatsApp need access) → mode **Pre-production testing** (upload requirements → generate scenarios → simulate) or **Post-production analysis** (upload production transcripts → grounded evaluation).
- Voice agents connect through an "endpoint profile" or WebRTC; no phone number needed.
- Agent sections: Suites · Scenarios (Generate / Import) · Prompt (agent-under-evaluation prompt + files: PDF, Word, Excel, TXT, MD, audio, images) · Test Profile (key-value test data) · Endpoint Profiles (multi-step API login/session/chat flows with variable extraction) · Insights · Go-Live.
- Agent profiles drawer: Personas, Voices, Background Noises (14 built in).
- Go-Live Assessment: calls, passed, needs improvement, failed, pass rate, average score, average duration; tabs Overview, Issues & Action items, AI insights, Coverage & Risk; with no runs it shows **"Insufficient Data · Confidence: NONE"**.

## Taken into Voice Agent Audit
Pre-production vs post-production modes (Test Studio vs Monitor) · scenarios generated from pasted docs · test data profiles (our scenario account facts) · confidence label on the verdict · Issues & action items list · coverage view (which personas × scenarios were tested).

## Public research, 2026-12-21 (LinkedIn company page and posts, testmuai.com/agent-testing)
- **Positioning:** "full-stack agentic AI quality engineering platform"; formerly LambdaTest, renamed at the start of 2026. Claims 18K+ enterprises. Listed as a Leader in a 2026 analyst quadrant for agentic QA platforms.
- **Agent Testing facts (product page, Dec 2026):** chat, WhatsApp, voice, phone, video and image agents; 9 metrics per chat/voice run, 40+ per phone call; 200+ voices, 50+ accents, 15 noise presets; hallucination check against your knowledge base; load tests with concurrent callers; Green/Yellow/Red verdict per suite with failing turns linked; no SDK, ~30 min setup; 7-day trial with 10,000 credits.
- **Integrations:** imports a Vapi assistant's prompt and tools, places real phone and WebRTC calls, validates tool calls (right tool, did it fail, did the arguments match the test data), measures time to connect and time to first word.
- **New models:** a TTS model that plays simulated callers, and a separate pass/fail model that grades a recorded voice call from the audio alone (timing and sound, not content).
- **Framing they use:** WHO is the agent / MAY (what it may touch) / DID (what it did in production) / WILL (what it will do in realistic and adversarial scenarios before release). "Don't let the vendor that runs the agent be the only one grading it."
- **Their 2026 survey (as quoted in a public post):** 15% of teams use evals as a CI release gate, 28% test against users who try to break the agent, 27% rerun tests after a model or prompt change.
- **Point made in public posts:** "sounded right" and "did the job" are separate results; e.g. a bot says "booked" while the booking API timed out.

## What this changes for Voice Agent Audit
1. **Action-happened check:** compare what the bot *claims* (payment noted, callback booked) with what the tool calls actually returned, including tool failures. Collections version: bot says "I've recorded your promise" when `record_promise` errored.
2. **Tool-failure injection:** a bot flaw / scenario where a tool times out, to test that the bot doesn't mislead the caller.
3. **Rerun-on-change gate:** already have "Out of date" in the web gate; add the same to the Python CI path (V1.4 / V7.5).
4. **Independent grading:** README framing — VAA is the independent grader, laptop-first and open source; same WILL/DID split as Test Studio vs Monitor.
