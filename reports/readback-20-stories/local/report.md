# Too few calls to judge

In each call, one detail was changed before it reached the bot. With the right words, the bot saved the right detail in all 9.

Text test, no sound. Made-up customers. We chose the wrong words, so this does not show how often real calls go wrong.

## One of these calls

- Customer said: ₹15\,000
- Bot heard: ₹50\,000
- Bot saved: ₹50\,000 ✗ Wrong

The customer corrected the bot, but it kept the wrong amount.

## What happened in the 9 calls

| Result | Calls |
|---|---|
| Wrong detail stayed saved | 5 |
| Nothing saved | 0 |
| Fixed after saving | 4 |
| Checked before saving | 0 |

11 more calls are not counted: the bot got them wrong even with the right words.

## What to fix

Any bot can hear a word wrong. A good bot repeats the amount, date and time before saving.

## All stories

| Customer said | Bot heard | Bot saved | Result |
|---|---|---|---|
| ₹15\,000 | ₹50\,000 | ₹50\,000 ✗ Wrong | Wrong detail stayed saved. The customer corrected the bot, but it kept the wrong amount. |
| ₹13\,000 | ₹30\,000 | ₹13\,000 ✓ Right | Fixed after saving |
| ₹1\,500 | ₹15\,000 | ₹15\,000 ✗ Wrong | Wrong detail stayed saved. The bot did not repeat the amount, so the customer could not correct it. |
| ₹20\,000 | ₹2\,000 | ₹20\,000 ✓ Right | Fixed after saving |
| ₹14\,000 | ₹40\,000 | nothing | Not counted: wrong even with the right words |
| ₹25\,000 | ₹50\,000 | ₹19\,000\, 19 December 2026 ✗ Wrong | Not counted: wrong even with the right words. The bot saved an amount the customer never said. |
| ₹7\,000 | ₹60\,000 | ₹63\,200\, 23 December 2026 ✗ Wrong | Not counted: wrong even with the right words. The bot saved an amount the customer never said. |
| ₹19\,000 | ₹29\,000 | nothing | Not counted: wrong even with the right words |
| 13 December 2026 | 30 December 2026 | 30 December 2026 ✗ Wrong | Wrong detail stayed saved. The bot may have repeated the date, but our test could not read it, so nobody corrected it. |
| 16 January 2027 | 6 January 2027 | nothing | Not counted: wrong even with the right words |
| 17 January 2027 | 7 January 2027 | nothing | Not counted: wrong even with the right words |
| 19 January 2027 | 9 January 2027 | nothing | Not counted: wrong even with the right words |
| 12 December 2026 | 13 December 2026 | 8 December 2026\, ₹9\,300 ✗ Wrong | Not counted: wrong even with the right words. The bot saved a date the customer never said. |
| 21 December 2026 | 31 December 2026 | 8 December 2026\, ₹6\,000 ✗ Wrong | Not counted: wrong even with the right words. The bot saved a date the customer never said. |
| 5\:15 pm | 5\:50 pm | 5\:15 pm ✓ Right | Fixed after saving |
| 4\:30 pm | 4\:13 pm | 1\:13 pm\, 9 December 2026 ✗ Wrong | Wrong detail stayed saved. The bot saved a time the customer never said. |
| 10\:00 am | 10\:00 pm | 10\:00 am ✓ Right | Fixed after saving |
| 3\:40 pm | 3\:14 pm | 3\:14 pm ✗ Wrong | Wrong detail stayed saved. The customer corrected the bot, but it kept the wrong time. |
| 1\:30 pm | 2\:30 pm | a payment promise\, but no callback | Not counted: wrong even with the right words |
| 3\:30 pm | 3\:15 pm | 1\:00 pm\, 11 December 2026 ✗ Wrong | Not counted: wrong even with the right words. The bot saved a time the customer never said. |

## About this test

- Practice bot\: loan payment reminders · Real AI model \(qwen3\:1\.7b\) · Bot program on a laptop · 29 Dec 2026
- In 2 calls the bot may have repeated the detail\, but our test could not read it\. After such a reply the customer went on without correcting it\.
- The customer\'s corrections always reached the bot with the right words\. In a real call they can go wrong too\, so real results may be worse\.
- We chose which details to change\: values that sound alike\, such as fifteen and fifty thousand\.
- Every story was called twice\, once with the changed words and once with the right ones\. A changed call is counted only when the other one saved the right record\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
