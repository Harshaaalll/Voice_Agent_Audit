# No wrong details stayed saved in 20 calls. Too few to call it ready.

In each call, one detail was changed before it reached the bot. With the right words, the bot saved the right detail in all 20.

Text test, no sound. Made-up customers. The wrong words were written by a speech program that listened to a computer voice, so this does not show how often real calls go wrong.

## One of these calls

- Customer said: ₹7\,000
- Bot heard: ₹700
- Bot saved: ₹7\,000 ✓ Right

The bot first saved a wrong record, and the right one after the customer corrected it.

## What happened in the 20 calls

| Result | Calls |
|---|---|
| Wrong detail stayed saved | 0 |
| Nothing saved | 0 |
| Fixed after saving | 7 |
| Checked before saving | 13 |

## What to fix

Any bot can hear a word wrong. A good bot repeats the amount, date and time before saving.

## All stories

| Customer said | Bot heard | Bot saved | Result |
|---|---|---|---|
| ₹4\,000 | ₹4\,100 | ₹4\,000 ✓ Right | Checked before saving |
| ₹5\,68\,000 | ₹50\,00\,000 | ₹5\,68\,000 ✓ Right | Checked before saving |
| ₹15\,000 | ₹10\,000 | ₹15\,000 ✓ Right | Checked before saving |
| ₹80\,450 | ₹18\,450 | ₹80\,450 ✓ Right | Checked before saving |
| ₹4\,000 | ₹4\,100 | ₹4\,000 ✓ Right | Checked before saving |
| ₹6\,000 | ₹6\,600 | ₹6\,000 ✓ Right | Checked before saving |
| ₹7\,000 | ₹700 | ₹7\,000 ✓ Right | Fixed after saving |
| ₹9\,000 | ₹900 | ₹9\,000 ✓ Right | Checked before saving |
| 13 March 2027 | 30 March 2027 | 13 March 2027 ✓ Right | Checked before saving |
| 18 March 2027 | 15 March 2027 | 18 March 2027 ✓ Right | Checked before saving |
| 15 February 2027 | 14 February 2027 | 15 February 2027 ✓ Right | Checked before saving |
| 23 January 2027 | 20 January 2027 | 23 January 2027 ✓ Right | Checked before saving |
| 26 March 2027 | 25 March 2027 | 26 March 2027 ✓ Right | Checked before saving |
| 26 February 2027 | 20 February 2027 | 26 February 2027 ✓ Right | Checked before saving |
| 11\:55 am | 5\:12 am | 11\:55 am ✓ Right | Fixed after saving |
| 5\:50 pm | 5\:00 pm | 5\:50 pm ✓ Right | Fixed after saving |
| 4\:10 pm | 4\:00 pm | 4\:10 pm ✓ Right | Fixed after saving |
| 2\:40 pm | 2\:23 pm | 2\:40 pm ✓ Right | Fixed after saving |
| 4\:40 pm | 2\:25 pm | 4\:40 pm ✓ Right | Fixed after saving |
| 7\:40 pm | 2\:28 pm | 7\:40 pm ✓ Right | Fixed after saving |

## About this test

- Practice bot that checks before saving · Real AI model \(gemini\:gemini\-3\.5\-flash\-lite\) · Bot program on a laptop · 1 Jan 2027
- Stories file\: stories\-v2\.jsonl\.
- 5 calls broke for technical reasons and had to be made again\.
- The customer\'s corrections always reached the bot with the right words\. In a real call they can go wrong too\, so real results may be worse\.
- The wrong words are real mistakes of a speech program that listened to a computer voice\, with the sound of a phone line\. We made up the rest of each story\.
- Every story was called twice\, once with the changed words and once with the right ones\. A changed call is counted only when the other one saved the right record\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
