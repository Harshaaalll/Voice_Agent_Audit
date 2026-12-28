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
