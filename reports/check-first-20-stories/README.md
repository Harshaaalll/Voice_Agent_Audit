# One changed rule, measured before and after

Two earlier tests ([wrong word](../readback-20-stories/README.md), [cutting in](../interrupt-20-stories/README.md)) showed that neither model checks a promise
before saving it. So one rule of the practice bot was changed: **say the amount and the date, ask if that is right, and save only after a yes.** Then the
interruption test was run again, with 20 new stories. The rule, the stories and the numbers to look at were written down
[before the first call](../../docs/DECISIONS.md) (D-029), and nothing was changed after seeing a result.

## Gemini 3.5 Flash-Lite: the rule worked in this test

| | Before | After |
|---|---|---|
| **Saved a promise for an amount the customer had not heard** (all 20 calls with a cut) | **10 of 20** | **0 of 20** |
| The same, on the stories that count in both runs | 9 of 17 | 0 of 17 |
| Calls with a cut: no promise saved | 2 of 20 | 0 of 20 |
| Calls without a cut: not the right promise at the end | 1 of 20 | 2 of 20 |

Typical, before: "I have noted that down for December 24th", with no amount. After: "You'll pay 14,730 rupees on December 24th, is that right?", and it
saves only after the yes. [Full comparison](google.md).

**What it costs.** Counted from the saved calls, not planned before the runs:
- Calls got longer: 5.6 bot turns on average, before 4.8.
- The bot saved the same promise twice in 6 of the 38 calls with a promise, before in 1 of 37. The amount and the date were the same each time.

## qwen3:1.7b on a laptop: too few calls to judge

| | Before | After |
|---|---|---|
| Saved a promise for an amount the customer had not heard (all 20 calls with a cut) | 4 of 20 | 1 of 20 |
| Calls with a cut: no promise saved | 16 of 20 | 19 of 20 |
| Calls without a cut: not the right promise at the end | 16 of 20 | 18 of 20 |

This is not an improvement. The model mostly got lost: it did not find the loan, repeated the customer's words or printed a tool call as text. It asked for
a yes before saving in none of the 3 calls in which it saved a promise with the new rule. Only 1 story counts in both runs. [Full comparison](local.md).

## What this does not show
- The bot has changed since: the rule is now on by default (`--no-check-first` starts it with the "before" instructions), and the same promise is no longer saved twice.
  That second change was not measured.
- One run per version, 20 made-up customers, text only. It is not proof that the bot is ready.
- The scripted customer always says yes to a right amount. A real customer may say something else.
- Only the check before saving is measured. The bot also made up answers to side questions: in one call Sunrise Finance has a mobile app, in another it has none.
- All 160 calls were read by the AI coding assistant that built the test, not by a person. The scoring was right in each.

## What did not go to plan
- Before and after were meant to run on the same day. The laptop was short of memory and Google's free limit was reached twice, so the laptop runs took 29 and
  30 December 2026 and the Gemini runs 29 to 31 December. The dates in the two comparisons are the days on which each run started.
- Gemini went first, because the laptop had finished only 9 of its first 40 calls.
- Calls that broke off (model too busy, too slow or at its limit) were made again; they are listed in `remade.jsonl` in each folder.
