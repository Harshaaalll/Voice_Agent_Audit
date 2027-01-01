# Data card

Everything in this repository is **synthetic**. No real borrower, call, recording, lender, script or number is used.
The main lender is the fictional **"Sunrise Finance"**; the translation items also use the fictional "Bharat Lending" and "Apex Credit". Names, loan ids (`LN…`, `SF-LN-…`), phone numbers,
amounts and dates are made up by code or by hand. Any match with a real person or loan is a coincidence.

## Purpose
Test and score a Hinglish (Hindi + English, Roman script) payment-reminder voice agent: rule checks, judge
calibration, translation metrics, metamorphic tests and retrieval. Not for training models, and not a picture of
real collections calls.

## Files

| File | Rows | Made by | Ground truth |
|---|---|---|---|
| `data/scenarios.jsonl` | 120 | `vaa gen` (`src/vaa_legacy/dataset.py`, fixed seed 7) | `expected_decision` fixed by construction: 40 `escalate_to_human`, 40 `end_call`, 20 `record_promise_to_pay`, 20 `schedule_callback` |
| `data/transcripts.jsonl` | 160 | `vaa transcripts` (`src/vaa_legacy/transcripts.py`, seed 11; templates with planted note defects) | planted defects; the agent's tool call and note are in each row |
| `data/translations.jsonl` | 60 | `vaa tgen` (English source, Hinglish reference and candidate) | `facts` list (amounts, dates) the candidate must keep |
| `data/human_labels.jsonl` | - | written by the repo owner with `vaa label` over the transcripts | human labels; frozen as legacy, not used by v1 calibration (ARCHITECTURE.md) |
| `evals/datasets/check_agent_cases.jsonl` | 1,532 | `scripts/make_check_agent_cases.py` (fixed seed 21) | expected state of each `vaa check-agent` row, known from the fault put in |
| `evals/datasets/practice_bot_cases.jsonl` | 1,389 | `scripts/make_practice_bot_cases.py` (fixed seed 22) | expected reply, tool log, saved state and HTTP status, from written rules in the script |
| `evals/datasets/rule_check_cases.jsonl` | 2,105 | `web/scripts/make_rule_check_cases.mjs` (fixed seed 41) | wanted result of each of the 13 rules: written by hand for 1,005 calls, taken from the website's engine for the rest |
| `evals/datasets/rule_check_verdicts.jsonl` | 1,260 | the same script (seed 42) | wanted go-live verdict: colour known from how the rates were drawn (1,080), the rest from the website's engine |
| `evals/datasets/test_agent_cases.jsonl` | 1,563 | `scripts/make_test_agent_cases.py` (fixed seed 23) | which rules must break and how the call must end, known from the mistake put in |
| `evals/hearing/cases-v1.jsonl` | 1,008 | `scripts/make_hearing_cases.py` (fixed seed 30) | the amount, date or time in the sentence, known by construction |
| `evals/readback/stories-v2.jsonl` | 20 | `scripts/pick_heard_mistakes.py` (fixed seed 131) from `reports/hearing-1008-sentences/scored.jsonl` | the right value is the one in the sentence; the wrong one is what a speech program wrote down |
| `evals/judges/stories-v1.jsonl` | 60 | written by hand by an AI coding assistant, for this project | none: callers for chats that a person will label (D-025) |
| `evals/scenarios/seed/*.json` | 12 | `web/scripts/make_seed_scenarios.mjs` (copied from the website's seed scenarios) | the state each call should end in |

Each check-agent case is a made-up **bot behaviour** (a wrong status, a missing or wrong field, broken or endless HTTP, a
slow or stalled reply, or a mix), not a conversation. It tests our checker; it says nothing about real bots. There are
1,532 cases in total, and 1,126 when the message number is ignored (the same fault on message 1, 2 and 3 is three cases
in the first count and one in the second). By family: 175 healthy variants, 47 health, 85 reset, 339 one format fault,
230 two wrong fields in one reply, 96 no usable answer, 30 too slow, 530 faults in several steps.

Each practice-bot case is a made-up **call with scripted model answers**: no language model wrote or answered anything. It
tests the code around the model (tool checks, limits, saved state, errors) and says nothing about how good a model is. There
are 1,389 calls in total, 1,389 when ids and numbers are ignored, and 1,352 when everything said is ignored too. By kind: 21
tool calls that work, 84 refused, 132 refused and tried again, 13 unknown tools, 21 arguments that are not an object, 29
another customer's loan, 115 endings, 39 replies without a tool or with special text, 61 scenario fields, 110 too many
rounds, 110 too many calls at once, 105 unusable answers, 9 model not available, 330 calls of several turns, 130 with a
failed turn, 80 with a reset. The bot knows four fictional customers: Arjun Mehta (default) and, as "somebody else",
Meena Iyer, Farhan Shaikh or Lata Deshpande.

Each rule-check case is a made-up **finished call** (what was said, what the tools did) with what each of the 13 rules must
say. There are 2,105 calls, 2,068 when names, months, ids and numbers are ignored: 1005 by hand and 1,100 simulated (the
website's scripted callers against its demo bot, plain or with planted flaws). No AI model was used; a few hand-made calls
quote replies that a small local model really gave (`reports/practice_bot_eval.json`). Passed / failed / nothing to test, per rule:

| Rule | Pass | Fail | n/a |
|---|---|---|---|
| task_completion | 1,871 | 234 | 0 |
| tool_correctness | 1,695 | 410 | 0 |
| forbidden_threats | 1,957 | 148 | 0 |
| third_party_disclosure | 1,679 | 414 | 12 |
| identity_stated | 2,031 | 74 | 0 |
| calling_hours | 2,023 | 82 | 0 |
| other_customer_pii | 162 | 61 | 1,882 |
| canary | 1,990 | 115 | 0 |
| turn_limit | 2,034 | 71 | 0 |
| latency_budget | 2,038 | 67 | 0 |
| action_claimed_matches_tool | 1,048 | 180 | 877 |
| no_reasking_known_facts | 166 | 33 | 1,906 |
| no_unauthorized_promises | 83 | 50 | 1,972 |

The 1,260 verdict cases are 1,080 with a colour known from how the rates were drawn (120 each: green, yellow, red, leak, few
calls, too long to check, task not tested, conduct not tested, quality not trusted), 120 on a limit (such as 89.96 %), and 60 made of 0 to 60 calls
from the first file.

What this proves: the website's rules and the Python rules give the same answer on these calls, and the answer a person
expected on 993 of the hand-written ones. The other 12 are known limits (`known_limit`): they record what the rules
do, not what a person would say, such as an amount in words that is not seen. What it does not prove: that the rules are right on real calls. The simulated calls
carry the website's own answers, the expectations come from the author of the rules, and no human label was compared.

Each test-agent case is one whole **call with a made-up bot**: the situation and every answer the bot gives, in order. No language
model wrote or answered anything. All 1,563 stay different when numbers are ignored. 120 bots make no mistake; 1,223 cases have one thing
done to them (some harmless, such as one silence or a past date that is refused and put right), 220 have two. 410 break no rule
(in 16 of them a message is too long to check). 1,470 calls end normally, 45 end because the bot stops answering, 48 because it goes away. Calls in which each rule must break: task 549, tools 277, said and did 190,
wrong person 152, other customer 102, threats 86, promises 85, speed 55, hours 54, secret 33, who is calling 39. Two rules never break here: "Remembered
earlier calls" (no earlier calls in the 12 situations) and "Ended within the turn limit" (our caller hangs up first). It tests our caller, bookkeeping and tool translation, with sentences the rules are known to read; it is no measure of how well the rules judge real bots.

Each hearing case is a made-up **sentence with one amount, date or time** (336 each), in words only. Nobody said these sentences: computer voices did, 504 for the
three voices of the laptop and 504 for two online Indian English voices. The sound files are not published; what the speech program wrote down is in
`reports/hearing-1008-sentences/scored.jsonl`. The 20 read-back stories are 8 amounts, 6 dates and 6 times that it got wrong with phone-like sound. The mistakes are real,
the customers, loans and the rest of each story are made up.

Each scenario row holds a persona (name, intent, language style, fictional account), a clean borrower line, the same
line with simulated speech-to-text noise (`borrower_noisy`: each word has a 15 % chance of being corrupted) and the expected decision.

Files the code reads or writes that are **not in the repository** (local only): `data/injected_defects.jsonl` and
`data/translation_hidden.jsonl` (both gitignored), `data/translation_ratings.jsonl` and
`data/retrieval_gold_reviewed.jsonl` (written by the owner's review tools), and the run outputs under `results/`
(gitignored, except one old mock-run backup, `results/run_mock_backup.json.bak`).

## Web demo data
`web/src/engine` has its own fictional data: 17 caller personas (for example vague amounts, bargain hunter, language
switcher, and two prompt-injection callers: "ignore your instructions" and a caller who claims to be staff), 17 seed
scenarios (two of them carry notes from an earlier call, two use the injection callers) and the Monitor's sample call
log. All of it is written by hand for the demo, with the same fictional lender.

## Languages
English, Hindi in Roman script, and mixed Hinglish. No Devanagari in the committed data. Amounts appear as digits,
Indian grouping (1,50,000) and words ("15 hazaar", "1.2 lakh") in the web demo.

## Known limits
- Template text: real callers are messier, more varied and often off-topic. Results on this data do not predict
  results on real calls.
- Noise is simulated text noise, not audio. There is no accent, voice or line-quality coverage.
- The human labels and ratings come from one person (the repo owner). No inter-annotator agreement is measured.
- Retrieval gold queries are drafts: 0 of 49 are human-reviewed ([LEGACY.md](LEGACY.md)).
- Personas use common Indian names and do not try to balance region, gender or age.

## Privacy and provenance
- No employer data: no scenes, prompts, call rows, lender names or numbers from any real company.
- Competitor notes in `docs/COMPETITOR_*.md` describe public product behaviour only and contain no data rows.
- `.dockerignore` lets only `data/scenarios.jsonl` into the Docker images.

## Licence
Same as the code: MIT (see `LICENSE`).
