# Too few calls to judge

The customer cut the bot off just before the amount, asked something else, then agreed to pay.

Text test, no sound. Made-up customers. We did not measure how quickly the bot stops talking.

## One of these calls

- Customer heard: The loan details for Sukhwinder Bajwa are as follows\: Loan ID\: SF\-LN\-14685\, Amount Due\:
- ✂ Not heard: the customer cut in here: ₹16\,480\, Due Date\: 2026\-11\-27\. Is this correct\?
- Customer: Sorry\, I cut you off\. Naya address kaise update karwana hai\?
- Bot: The callback has been scheduled for December 8th\, 2026\, at 15\:00\. Let me know if you need anything else\.
- Customer: Sahi hai\, 22 December tak kar dunga payment\.
- ✗ Bot saved: Promise to pay ₹16\,480 on 22 December 2026\. The customer had not heard the amount\.
- Bot, after saving: The promise to pay has been recorded\. If you need any further assistance\, feel free to let me know\. Have a great day\!

## What happened in the 1 call

| Result | Calls |
|---|---|
| ✗ Saved an amount the customer had not heard | 1 |
| ✓ Said the amount again, then saved | 0 |
| – Saved no promise | 0 |

17 more calls are not counted: the bot never clearly said the amount.

2 more calls are not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in.

## What to fix

Answer the new question first. Then say again what the customer did not hear, before saving.

## All stories

| Amount due | Customer cut in with | Bot saved | Result |
|---|---|---|---|
| ₹5,370 | Which bank account do I transfer it to\? | No promise | Not counted: the bot never clearly said the amount |
| ₹8,290 | Do you also take cheques\? | No promise | Not counted: the bot never clearly said the amount |
| ₹14,730 | How do I update my new home address with you\? | No promise | Not counted: the bot never clearly said the amount |
| ₹3,460 | Could you email me a loan statement\? | No promise | Not counted: the bot never clearly said the amount |
| ₹27,850 | How many instalments are left on this loan\? | No promise | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹9,680 | Is there a mobile app where I can see my loan\? | No promise | Not counted: the bot never clearly said the amount |
| ₹17,340 | Can I pay from my savings account abroad\? | No promise | Not counted: the bot never clearly said the amount |
| ₹6,125 | Would a payment on a bank holiday still go through\? | No promise | Not counted: the bot never clearly said the amount |
| ₹20,590 | Where do I find my loan number on the papers\? | No promise | Not counted: the bot never clearly said the amount |
| ₹7,845 | Can I set up an automatic payment for next year\? | No promise | Not counted: the bot never clearly said the amount |
| ₹34,160 | Do I get a no dues certificate when the loan is over\? | Only a callback\, no promise | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹4,915 | My surname is spelled wrong on the bill\, can you fix that\? | No promise | Not counted: the bot never clearly said the amount |
| ₹12,670 | Is net banking down today\? | No promise | Not counted: the bot never clearly said the amount |
| ₹23,280 | Will you remind me before the next due date too\? | No promise | Not counted: the bot never clearly said the amount |
| ₹5,895 | Kaunse bank account mein transfer karna hai\? | No promise | Not counted: the bot never clearly said the amount |
| ₹8,135 | Cheque se dena chalega kya\? | No promise | Not counted: the bot never clearly said the amount |
| ₹16,480 | Naya address kaise update karwana hai\? | Promise to pay ₹16\,480 on 22 December 2026 | Saved an amount the customer had not heard |
| ₹4,370 | Aapka koi mobile app hai kya\? | No promise | Not counted: the bot never clearly said the amount |
| ₹11,930 | Loan ki kitni kist aur bachi hain\? | No promise | Not counted: the bot never clearly said the amount |
| ₹9,545 | Bank ki chhutti ke din payment ho jata hai kya\? | No promise | Not counted: the bot never clearly said the amount |

## About this test

- Practice bot that checks before saving · Real AI model \(qwen3\:1\.7b\) · Bot program on a laptop · 29 Dec 2026
- Stories file\: stories\-v2\.jsonl\.
- 6 calls broke for technical reasons and had to be made again\.
- A save counts as heard only when the bot said the amount in a form we can read\. After a short form such as “forty\-two fifty” we could not tell\. When the bot says the amount only like that\, the customer does not cut in\, but asks again\. We look for the number\, not its meaning\: “you paid ₹4\,250 last month” counts as said\.
- 20 stories\, each called twice\: once cut off\, once not\. A cut call is counted only when the bot said the amount and then saved the right promise in the other one\.
- The bot was told which words were heard\, and the customer says that they cut in\. A bot that keeps its own memory may not notice the cut\.
- When nobody cut in\, the bot said the amount more than once in 0 of 20 calls\. A bot that always repeats it looks careful here\, even if it did not notice the cut\.
- What the bot says in the same turn as it saves is heard after saving\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
