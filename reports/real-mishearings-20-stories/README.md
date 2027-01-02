# Real mishearings played to the bot, before and after the check-first rule

A small speech program [really made these 20 mistakes](../hearing-1008-sentences/README.md): "fifteen thousand" became "$10,000", "twenty to eight" became "228".
Both versions of the practice bot got the same 20 stories: **before**, without the rule "say the amount and the date, ask if that is right, and save a promise
only after a yes", and **after**, with it. Stories and numbers were fixed [before the first call](../../docs/DECISIONS.md) (D-031).

## Gemini 3.5 Flash-Lite: almost the same at the end, caught earlier on the way

| The 20 calls with a misheard detail | Before | After |
|---|---|---|
| **Wrong detail still saved at the end** (the main number) | **1 of 20** | **0 of 20** |
| Nothing saved | 0 of 20 | 0 of 20 |
| Saved wrong first, then corrected | 19 of 20 | 7 of 20 |
| Checked with the customer before saving | 0 of 20 | 13 of 20 |

In the 20 calls with the right words, both versions ended with the right record every time.

**The main number did not show a gain:** 1 against 0 can be chance. Both versions nearly always say the value aloud, and the scripted customer always objects to
a wrong one. Real people do not. What changed is when the mistake was caught. Before, a wrong value was in the records for a while in all 20 calls. A customer who hangs up
too early, or does not listen, leaves it there.

**The rule does not cover call-back times.** It is about promises to pay, and it worked there in 13 of 14 calls. In the 14th, "seventy hundred" was heard as 700
and saved without asking. In all 6 stories with a call-back time the bot saved first and never asked, before and after. [Full comparison](google.md).

The five amounts like "eighty hundred", which hardly anybody says, on their own: before 5 of 5 saved wrong first; after 4 of 5 checked before saving.

**Also seen in the calls** (counted afterwards, not planned):
- Calls got longer: 7.0 bot turns on average, before 6.3.
- The same call-back was saved again in 12 of 12 calls with one, before in 11 of 12. Only promises are protected against that.
- Before, the bot saved a promise that nobody had made in 3 calls ("I have recorded your promise to pay 42,900 rupees tomorrow"). After, in none.

## qwen3:1.7b on a laptop
Not run yet: the laptop was short of memory. It follows here, whatever it shows.

## What this does not show
- One run per version, 20 made-up customers, text only. The mishearings are real, but a computer voice spoke the sentences. It is not proof that the bot is ready.
- The 20 stories were picked from the mistakes, so they say nothing about how often a mistake happens.
- All 80 calls were read by the AI coding assistant that built the test, not by a person. The scoring was right in each.
- "After" ran on 1 and 2 January 2027, because Google's free limit was reached. Calls that broke off were made again; they are listed in `remade.jsonl`.
