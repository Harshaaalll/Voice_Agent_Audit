# Voice Agent Audit

[![ci](https://github.com/Harshaaalll/Voice_Agent_Audit/actions/workflows/ci.yml/badge.svg)](https://github.com/Harshaaalll/Voice_Agent_Audit/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)

**Test a voice bot before your customers do.** Fake callers talk to the bot, 13 rules check what it said and did, and you
get a Green, Yellow or Red answer: is it ready to go live?

**[Open the live demo](https://voice-agent-audit-y1g9.vercel.app/)** (runs in your browser, no sign-up, no API key)

[![Guided demo: 12 fake calls run, the verdict is Red, the failing line is shown, the flaw is turned off and the calls run again](docs/demo.gif)](https://voice-agent-audit-y1g9.vercel.app/)

## The problem

A loan-reminder bot can sound polite and still tell a stranger how much someone owes, or say "I have noted your promise"
when it saved nothing. Reading a few chats by hand misses this. This project runs many difficult calls, points at the
exact line that broke a rule, and suggests a fix.

## How it works

```mermaid
flowchart LR
  C["17 fake callers<br/>angry, confused, wrong person..."] --> B["Bot under test"]
  S["17 situations<br/>disputes, promises, bad hours..."] --> B
  B --> T["Chat + tool log"]
  T --> R["13 rule checks<br/>plain code, no AI"]
  T -.->|"optional, advisory"| J["AI judge"]
  R --> V{"Green / Yellow / Red"}
  V -->|"fix and run again"| B
```

- **Rules decide, AI only advises.** The rules are plain code, so the same chat always gets the same result. The AI judge's
  score is shown but never decides, because it has not been compared with human labels yet.
- **A leak is always Red.** One private detail told to the wrong person fails the bot, however good its average score.
- **What it said vs what it did.** Claims such as "I have booked a callback" are compared with the bot's tool log.

## What works today

| Part | Status |
|---|---|
| [Web demo](https://voice-agent-audit-y1g9.vercel.app/): 8 pages with a Test Studio, a Bot Studio and a Monitor for pasted chats | Live. Text chats with a built-in, rule-based demo bot |
| `vaa check-agent`: can your own bot be tested? | Works with any bot that has the [three HTTP routes](docs/ARCHITECTURE.md#3-agent-adapter-contract-v1) |
| [Practice bot](docs/ARCHITECTURE.md#4-reference-agent-srcvaa_reference_agent) driven by a real language model, with five tools and a chat page | Works on your machine with [Ollama](https://ollama.com). First result: right on 22 of 40 test messages |
| Full simulated calls against your own bot, from the command line | Planned |
| Checking the AI judge against human labels | Planned; 0 labels so far |

## Try it on your machine

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Harshaaalll/Voice_Agent_Audit.git
cd Voice_Agent_Audit
uv sync
uv run python -m vaa_reference_agent               # a small practice bot on port 8080
```

In a second terminal:

```bash
uv run vaa check-agent http://localhost:8080
```

```text
Ready to test · 5 of 5 checks passed
[Pass] Bot is awake
[Pass] Can start a fresh call
[Pass] Answers 3 sample messages
[Pass] Replies are in the right format
[Pass] Replies in time
```

(Output shortened.) If something is wrong, it says how to fix it. To run the web app: `cd web && npm ci && npm run dev`.

**Talk to a real AI bot.** The bot above is scripted. With [Ollama](https://ollama.com) installed, stop it and run this
instead, then open `http://localhost:8080`. The model is small (1.4 GB) and needs no graphics card, so replies are slow.

```bash
ollama pull qwen3:1.7b
uv run python -m vaa_reference_agent --model qwen3:1.7b
```

To check this one, give it more time than the usual 30 s per reply:

```bash
uv run vaa check-agent http://localhost:8080 --timeout 120
```

## How it is tested

These are software tests, not scores for a bot. All data is synthetic.

- **1,532 synthetic bot behaviours** for `check-agent` (slow, broken, half-finished and oversized replies), each with a known
  right answer. The [script that makes them](scripts/make_check_agent_cases.py) uses a fixed seed.
- **1,389 synthetic calls** for the practice bot's code, with scripted model answers. They do not measure any model.
- **2,049 synthetic calls** for the 13 rules. The rules exist twice, in TypeScript for the website and in Python for the command
  line, and both must give the same answer on every one of them.
- **967 web tests** and **552 Python unit tests** pass (counted on 28 December 2026).
- Every push runs linting, strict type checks, both test suites, a Docker build and a dependency audit.

**First real result, a baseline to improve:** the practice bot with a small local model (qwen3:1.7b) was right on **22 of 40**
hand-written caller messages, with a median reply time of 8.2 s on a laptop without a graphics card. Every answer is in the
[report](reports/practice_bot_eval.md). It is a small smoke test, not a benchmark. The mistakes are real ones: once the bot
said "I'll schedule a callback" and saved a payment promise instead.

<img src="docs/practice-bot.png" width="300" alt="A real chat with the practice bot: it fails to open the loan, then saves a promise, books a callback nobody asked for and ends the call">

## Built with

Python 3.12, pydantic, pytest, mypy (strict), ruff, uv · TypeScript, React 19, Vite, Vitest · GitHub Actions, Docker, Vercel

## Limits

- Text only: no phone calls and no audio, so accents, noise and interruptions are not tested.
- The rules use word patterns. They still misjudge some calls: on 100 lines written on purpose to be hard, 23 were judged
  wrong. That is not a rate for normal calls, which has not been measured.
- The lenders and customers are fictional. The rules are good-practice checks, not legal or compliance advice.

## More

[Architecture](docs/ARCHITECTURE.md) · [Design decisions](docs/DECISIONS.md) · [Roadmap](ROADMAP.md) · [Data card](docs/DATA_CARD.md) ·
[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) ·
[Older toolkit: retrieval, translation and judge experiments, all settings](docs/LEGACY.md)
