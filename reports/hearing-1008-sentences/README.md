# How often does a speech program mishear an amount, a date or a time?

A phone bot can only be as right as what it hears. A computer voice said 1,008 made-up sentences, each with one amount, date or time. A small free speech
program (faster-whisper, model `base`) wrote down what it heard, once with clear sound and once with sound like a noisy phone line. 31 December 2026.

| | Right | Wrong value | Lost |
|---|---|---|---|
| Clear sound | 895 of 1,008 | 17 of 1,008 | 96 of 1,008 |
| Phone-like sound | 817 of 1,008 | 51 of 1,008 | 140 of 1,008 |

**Wrong value** is the dangerous kind: "fifteen thousand" was written down as "$10,000", and nothing looks broken. **Lost** means that no whole value could be
read. All tables: [report.md](report.md). Every sentence and what was heard: [scored.jsonl](scored.jsonl).

## Where it goes wrong
| | Clear: right | Phone: right | Phone: wrong value |
|---|---|---|---|
| Amounts without lakh ("seven thousand two hundred") | 242 of 242 | 233 of 242 | 8 of 242 |
| Amounts with lakh ("one lakh twenty thousand") | 16 of 80 | 13 of 80 | 8 of 80 |
| Amounts like "eighty hundred" | 6 of 14 | 2 of 14 | 12 of 14 |
| Dates | 333 of 336 | 307 of 336 | 7 of 336 |
| Times like "four fifteen", "half past nine" | 256 of 264 | 222 of 264 | 8 of 264 |
| Times like "ten to six", "ten past six" | 42 of 72 | 40 of 72 | 8 of 72 |

- **Lakh is the weak word.** It became "lock", "last" or "love". With clear sound the American voices got 0 of 40 through, the Indian English voices 16 of 40.
- **"To" is heard as a dash or as "two".** "Twenty to nine" became "20-9".
- **"Eighty hundred" became 800.** Hardly anybody says that. We had put these 14 sentences in as sound-alikes of "eighteen hundred". They make 20 of the 40 wrong
  amounts, so do not read the wrong amounts without this line.

## Checked by reading
The rules for right, wrong and lost were written down before the run. One was made stricter while it was going on, before any result was looked at: a value
that was only half read is lost, not wrong. All 304 wrong and lost results and 60 results counted as right were read by the AI coding
assistant that built the test (not by a person). 3 of the 68 wrong values should have been counted as lost: "5-5 in the afternoon" (twice) and "10 past few".
The rules were not changed after seeing results, so the tables still count them as wrong. The 60 right ones were right.
Two of these three, those with the phone-like sound (h0549 and h0968), are left out of the 20 stories made for the bot; the third is h0968 with clear sound, where the
same was heard, and clear sound is not used for the stories.

## What this does not show
- Computer voices, not people. **Nothing here says how often a real call goes wrong.**
- One small speech program. A bigger one, or one made for phone calls, can do better. It was told that the language is English.
- The phone sound is made by a formula, and the sentences are English only.
- The two groups said different sentences with the same mix of wordings, so small differences between them can be chance.
- 61 of the 504 Indian English sentences needed more than one try, because the voice service closed the connection. Only complete sentences were used.
