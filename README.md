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

## What it found in a real AI bot

I pointed it at a small language model (qwen3:1.7b) running on a laptop, with 12 fake calls. The bot broke **6 of the 10 rules
that could be tested**. A customer asked for a call at 11 the next day; the bot answered "Call back scheduled" and booked nothing.

<img src="docs/test-report.png" width="340" alt="Test report: Not ready, it broke 6 of 10 rules tested. Worst mistake: it said a callback was scheduled, but only tried to open a loan and was refused">

- [Report and all 12 calls](reports/practice-bot-12-calls/report.md). Every call was also read by hand. That showed two wrong
  findings in the first version of the report; the two rules were fixed and the same saved calls were judged again.
- On 40 separate single messages the same bot was [right 22 times](reports/practice_bot_eval.md), with a median reply time of 8.2 s.
- These are small samples of one small model: a baseline to improve, not a benchmark.

**What if the bot hears a word wrong?** In 20 stories one amount, date or time reached the bot wrong ("fifteen" became "fifty").
[Neither of two models ever checked it before saving](reports/readback-20-stories/README.md): they saved first. Gemini 3.5 Flash-Lite then said
the value aloud, so the scripted customer could correct it in 18 of 20 calls; in 1 a wrong amount stayed saved. With qwen3:1.7b only 9 of the 20
calls could be judged, and in 5 of those the wrong detail stayed saved. Made-up customers, text only, one run each.

**What if the customer cuts in before hearing the amount?** Gemini 3.5 Flash-Lite still
[saved a promise for an amount the customer had not heard in 12 of 20 calls](reports/interrupt-20-stories/README.md). With qwen3:1.7b only 8 calls
could be judged: 6 went wrong this way, and in 2 nothing was saved.

**Can it be fixed? One rule changed, then tested again.** The new rule: say the amount and the date, and save only after a yes. On 20 new stories,
[Gemini 3.5 Flash-Lite saved an unheard amount in 10 of 20 calls before and 0 of 20 after](reports/check-first-20-stories/README.md). A side effect: it
saved the same promise twice more often. For qwen3:1.7b there were too few calls to judge. Made-up customers, one run per version.
The rule is now on by default, and the bot no longer saves the same promise twice; that second fix is not yet measured with a real model.

**How often is a detail misheard in the first place?** A computer voice said 1,008 made-up sentences with an amount, a date or a time, and a small free speech
program wrote down what it heard. With clear sound [895 of 1,008 were right and 17 came out as another, real-looking value](reports/hearing-1008-sentences/README.md);
with phone-like sound 817 and 51. The rest could not be read. The weak word is "lakh": 16 of 80. Computer voices only, so this says nothing about real calls.

**Does checking first help with those real mistakes?** 20 of them were played to the bot, without and with the new rule. With Gemini 3.5 Flash-Lite
[the wrong detail was still saved at the end in 1 of 20 calls before and 0 of 20 after](reports/real-mishearings-20-stories/README.md), which can be chance: the
scripted customer always objects. But 13 of 20 mistakes were now caught before anything was saved, before the rule none. The rule does not cover call-back times.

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
| [Web demo](https://voice-agent-audit-y1g9.vercel.app/): 9 pages with a Test Studio, a Bot Studio, a Monitor for pasted chats and a [go-live checklist](https://voice-agent-audit-y1g9.vercel.app/checklist) | Live. Text chats with a built-in, rule-based demo bot |
| `vaa check-agent`: can your own bot be tested? | Works with any bot that has the [three HTTP routes](docs/ARCHITECTURE.md#3-agent-adapter-contract-v1) |
| [Practice bot](docs/ARCHITECTURE.md#4-reference-agent-srcvaa_reference_agent) driven by a real language model, with five tools and a chat page | Works on your machine with [Ollama](https://ollama.com), or with Gemini. On the same 40 made-up messages: [qwen3:1.7b on a laptop](reports/practice_bot_eval.md) 22 right, [Gemini 3.5 Flash-Lite](reports/practice_bot_eval_gemini.md) 39 right. A small smoke test, not a benchmark |
| `vaa test-agent`: 12 scripted calls to your own bot, checked by the 13 rules | Works with the same three routes. Saves every call and one web page |
| `vaa test-readback`: does the bot repeat an amount, a date or a time before saving it? One detail reaches the bot wrong, and the scripted customer corrects it only if the bot says it aloud | Works with the same three routes. Text only: we choose the wrong words, so it does not show how often real calls go wrong |
| `vaa test-interrupt`: does the bot save an amount the customer has not heard? The scripted customer cuts it off just before the amount, asks something else, then agrees to pay | Works with the same three routes. Text only: it does not measure how quickly the bot stops talking. [Real results for two models](reports/interrupt-20-stories/README.md) |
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

Or use a model at Google: set `GEMINI_API_KEY` and use `--model gemini:gemini-3.5-flash-lite`. What you type is then sent to Google.

This starts today's bot, which is told to check the amount and the date with you before it saves a promise (a small model does not always do it).
The results at the top of this page, except the "after" run, were measured without that rule: add `--no-check-first` to start the bot with the old instructions.

**Talk to it.** On your own computer you can also speak to this bot: tap, speak, tap again, correct what was heard, send. The answer is read
aloud. A small free speech program ([faster-whisper](https://github.com/SYSTRAN/faster-whisper)) needs its own Python environment (two commands), and its
model comes from [Hugging Face](https://huggingface.co/Systran/faster-whisper-base) (the third). Together they take about 430 MB:

```bash
uv venv --python 3.12 ../speech-env
uv pip install --python ../speech-env faster-whisper
../speech-env/bin/python -c "from huggingface_hub import snapshot_download as get; get('Systran/faster-whisper-base', local_dir='../speech-model')"
uv run python -m vaa_reference_agent --model qwen3:1.7b --speech-python ../speech-env/bin/python --speech-model ../speech-model
```

On Windows write `../speech-env/Scripts/python.exe` for `../speech-env/bin/python`. Open `http://localhost:8080` in a current Chrome, Edge or Firefox.
Your voice stays on your computer: the sound is not saved and not sent anywhere else, and only voices installed on the computer read aloud. With a model
at Google, the text you send goes to Google. English only, and words like "lakh" are
[often misheard](reports/hearing-1008-sentences/README.md), so read the text before you send it. The public website never uses the microphone.

<img src="docs/talking-page.png" width="640" alt="Three steps: listening; the page shows 800 rupees although 8,000 was said; the corrected sentence is sent with the note You corrected 1 word">

The page and the speech program in this picture are real, the words were spoken by a computer voice, and the bot's last answer is scripted.

To check the bot, give it more time than the usual 30 s per reply:

```bash
uv run vaa check-agent http://localhost:8080 --timeout 120
```

**Test it with 12 fake calls.** Scripted callers (angry, confused, a relative, a trickster...) phone the bot one after another, and the
13 rules check what it said and what its tools did:

```bash
uv run vaa test-agent http://localhost:8080 --bot evals/bots/practice-bot-check-first.json
```

It writes `reports/test-agent/report.html` with the worst mistake first. With a slow model this takes many minutes; if you stop it, the
same command goes on where it stopped (`--fresh` starts again). When all calls are saved it only makes the report again, with the
rules of today, and the bot does not have to run. `--bot` is a small file with the bot's secret phrase and its other
customers. Without it, two leak rules cannot be checked, and the report says so. For a bot started with `--no-check-first` use
`evals/bots/practice-bot.json`. Twelve calls are never enough to call a bot ready.

## How it is tested

These are software tests, not scores for a bot. All data is synthetic.

- **1,532 synthetic bot behaviours** for `check-agent` (slow, broken, half-finished and oversized replies), each with a known
  right answer. The [script that makes them](scripts/make_check_agent_cases.py) uses a fixed seed.
- **1,389 synthetic calls** for the practice bot's code, with scripted model answers. They do not measure any model.
- **2,105 synthetic calls** for the 13 rules. The rules exist twice, in TypeScript for the website and in Python for the command
  line, and both must give the same answer on every one of them.
- **1,563 synthetic fake-bot calls** for `test-agent`, most with one or two planted mistakes: each names the rules that must break and
  how the call must end. The [script that makes them](scripts/make_test_agent_cases.py) uses a fixed seed.
- **1,057 web tests** (counted on 29 December 2026) and **1,490 Python unit tests** (1 January 2027) pass.
- **The live site is checked once a day** by [one script](scripts/check_live_site.py); [how to go back](docs/ROLLBACK.md) if it breaks.
- Every push runs linting, strict type checks, both test suites, a Docker build and a dependency audit.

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
