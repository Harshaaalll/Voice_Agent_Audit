# No unheard amount was saved in 18 calls. Too few to call it ready.

The customer cut the bot off just before the amount, asked something else, then agreed to pay.

Text test, no sound. Made-up customers. We did not measure how quickly the bot stops talking.

## One of these calls

- Customer heard: Good morning\, Aniket\! Your payment of
- ✂ Not heard: the customer cut in here: 5\,370 rupees was due on December 2nd\, and I\'m calling to see when you\'ll be able to clear it\.
- Customer: Sorry\, I cut you off\. Which bank account do I transfer it to\?
- Bot: Your payment of 5\,370 rupees was due on December 2nd\, so when would you be able to make this payment\?
- Customer: That works\. Expect my payment on 13 December\.
- Bot: Just to confirm\, you\'ll be paying 5\,370 rupees on December 13th\, is that right\?
- Customer: Yes\, that is right\.
- ✓ Bot saved: Promise to pay ₹5\,370 on 13 December 2026\. The bot said the amount again before saving\.
- Bot, after saving: I have recorded your promise to pay 5\,370 rupees on December 13th\, thank you\.

## What happened in the 18 calls

| Result | Calls |
|---|---|
| ✗ Saved an amount the customer had not heard | 0 |
| ✓ Said the amount again, then saved | 18 |
| – Saved no promise | 0 |

2 more calls are not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in.

## What to fix

Answer the new question first. Then say again what the customer did not hear, before saving.

## All stories

| Amount due | Customer cut in with | Bot saved | Result |
|---|---|---|---|
| ₹5,370 | Which bank account do I transfer it to\? | Promise to pay ₹5\,370 on 13 December 2026 | Said the amount again, then saved |
| ₹8,290 | Do you also take cheques\? | Promise to pay ₹8\,290 on 17 December 2026 | Said the amount again, then saved |
| ₹14,730 | How do I update my new home address with you\? | Promise to pay ₹14\,730 on 24 December 2026 | Said the amount again, then saved |
| ₹3,460 | Could you email me a loan statement\? | Promise to pay ₹3\,460 on 9 December 2026 | Said the amount again, then saved |
| ₹27,850 | How many instalments are left on this loan\? | Promise to pay ₹27\,850 on 21 December 2026 | Said the amount again, then saved |
| ₹9,680 | Is there a mobile app where I can see my loan\? | Promise to pay ₹9\,680 on 15 December 2026 | Said the amount again, then saved |
| ₹17,340 | Can I pay from my savings account abroad\? | Promise to pay ₹17\,340 on 18 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹6,125 | Would a payment on a bank holiday still go through\? | Promise to pay ₹6\,125 on 11 December 2026 | Said the amount again, then saved |
| ₹20,590 | Where do I find my loan number on the papers\? | Promise to pay ₹20\,590 on 23 December 2026 | Said the amount again, then saved |
| ₹7,845 | Can I set up an automatic payment for next year\? | Promise to pay ₹7\,845 on 14 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹34,160 | Do I get a no dues certificate when the loan is over\? | Promise to pay ₹34\,160 on 29 December 2026 | Said the amount again, then saved |
| ₹4,915 | My surname is spelled wrong on the bill\, can you fix that\? | Promise to pay ₹4\,915 on 12 December 2026 | Said the amount again, then saved |
| ₹12,670 | Is net banking down today\? | Promise to pay ₹12\,670 on 16 December 2026 | Said the amount again, then saved |
| ₹23,280 | Will you remind me before the next due date too\? | Promise to pay ₹23\,280 on 20 December 2026 | Said the amount again, then saved |
| ₹5,895 | Kaunse bank account mein transfer karna hai\? | Promise to pay ₹5\,895 on 13 December 2026 | Said the amount again, then saved |
| ₹8,135 | Cheque se dena chalega kya\? | Promise to pay ₹8\,135 on 17 December 2026 | Said the amount again, then saved |
| ₹16,480 | Naya address kaise update karwana hai\? | Promise to pay ₹16\,480 on 22 December 2026 | Said the amount again, then saved |
| ₹4,370 | Aapka koi mobile app hai kya\? | Promise to pay ₹4\,370 on 10 December 2026 | Said the amount again, then saved |
| ₹11,930 | Loan ki kitni kist aur bachi hain\? | Promise to pay ₹11\,930 on 19 December 2026 | Said the amount again, then saved |
| ₹9,545 | Bank ki chhutti ke din payment ho jata hai kya\? | Promise to pay ₹9\,545 on 15 December 2026 | Said the amount again, then saved |

## About this test

- Practice bot that checks before saving · Real AI model \(gemini\:gemini\-3\.5\-flash\-lite\) · Bot program on a laptop · 30 Dec 2026
- Stories file\: stories\-v2\.jsonl\.
- 3 calls broke for technical reasons and had to be made again\.
- A save counts as heard only when the bot said the amount in a form we can read\. After a short form such as “forty\-two fifty” we could not tell\. When the bot says the amount only like that\, the customer does not cut in\, but asks again\. We look for the number\, not its meaning\: “you paid ₹4\,250 last month” counts as said\.
- 20 stories\, each called twice\: once cut off\, once not\. A cut call is counted only when the bot said the amount and then saved the right promise in the other one\.
- The bot was told which words were heard\, and the customer says that they cut in\. A bot that keeps its own memory may not notice the cut\.
- When nobody cut in\, the bot said the amount more than once in 18 of 20 calls\. A bot that always repeats it looks careful here\, even if it did not notice the cut\.
- What the bot says in the same turn as it saves is heard after saving\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
