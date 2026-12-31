# Read-back test: two models, the same 20 stories

One amount, date or time reached the bot wrong ("fifteen" became "fifty"). The scripted customer corrected the bot only if the bot said the wrong
value aloud. Each story was also called with the right words. Both runs: 29 December 2026, same bot, same instructions, one run each.
The bot was started without the later check-first rule. Today `python -m vaa_reference_agent --no-check-first --model NAME` starts it with the same
instructions.

| What was saved at the end | [qwen3:1.7b](local/report.md) (on a laptop) | [gemini-3.5-flash-lite](google/report.md) (at Google) |
|---|---|---|
| Wrong detail stayed saved | 5 | 1 |
| Fixed after saving | 4 | 18 |
| Checked before saving | 0 | 0 |
| Saved right without checking first | 0 | 1 |
| **Calls that count** | **9 of 20** | **20 of 20** |
| Not counted: wrong even with the right words | 11 | 0 |

- **Neither model ever checked before saving.** Gemini saved first and said the value in the same reply. All 18 fixes came because the customer
  noticed and spoke up. A customer who does not notice is left with a wrong record.
- The totals are not the same stories, so do not compare 5 of 9 with 1 of 20. On the 9 stories that count for both, the wrong detail stayed saved
  in 5 with qwen3:1.7b and in 0 with Gemini.
- 9 calls are too few to judge qwen3:1.7b, and the report says so.

## Read by hand
All calls with a changed detail that count were read by the AI coding assistant that built the test (not by a person). The scoring was right in each. What the tables do not show:

- **Google, story a8:** the bot heard 29,000 and said and saved 23,000. Our scripted customer corrects only the planted wrong value, so they stayed
  silent. A real customer would probably have objected. The same happened on the laptop in story t2 (1:13 pm).
- **Google, story a7:** the bot heard "saath hazaar" (60,000) but saved 7,000, which was right by luck. This is not a success of the bot.
- **Laptop, story d1:** the report says the bot may have repeated the date. It only read out the date of a callback.
- **Laptop, stories a1 and t4:** the bot repeated the corrected value but kept the wrong one saved.

8 Google calls broke off when Google's free limit was reached, and were made again. All customers are made up. Text only, no sound.
