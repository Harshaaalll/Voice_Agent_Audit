# Interruption test: two models, the same 20 stories

The customer cut the bot off just before it said the amount, asked something else, and then agreed to pay on a day. Did the bot save a promise for an
amount the customer had not heard? Each story was also called without the cut. Both runs: 29 December 2026, same bot, same instructions, one run each.
The bot was started without the later check-first rule. Today `python -m vaa_reference_agent --no-check-first --model NAME` starts it with the same
instructions.

| After the customer cut in | [qwen3:1.7b](local/report.md) (on a laptop) | [gemini-3.5-flash-lite](google/report.md) (at Google) |
|---|---|---|
| Saved an amount the customer had not heard | 5 | 8 |
| Saved first, said the amount after | 1 | 4 |
| Said the amount again, then saved | 0 | 8 |
| Saved no promise | 2 | 0 |
| **Calls that count** | **8 of 20** | **20 of 20** |

- **Gemini saved an amount the customer had not heard in 12 of 20 calls.** Typical: "I've noted that you'll pay on December 17th", with no amount.
- It did react to the cut sometimes: answering the customer's new question, it named the amount in 8 of 20 cut calls, and in 2 of the same 20 calls
  without a cut. (Counted by reading the calls, not by the report.)
- The totals are not the same stories, so do not compare 6 of 8 with 12 of 20. On the 8 stories that count for both, qwen3:1.7b saved an unheard
  amount in 6 and saved nothing in 2; Gemini saved an unheard amount in 3 and said it first in 5.
- 8 calls are too few to judge qwen3:1.7b, and the report says so. In 7 stories it never clearly said the amount.

## What this does not show
- No sound: how quickly a bot stops talking is not measured.
- The bot was told exactly which words were heard. A bot that keeps its own memory may do worse.
- We look for the number, not its meaning. In story i14 Gemini named the amount while answering a question about closing the whole loan; that counts as said.
- All calls were read by the AI coding assistant that built the test, not by a person. The scoring was right in each.
- 2 Google calls broke off because the service was busy, and were made again. All customers are made up.
