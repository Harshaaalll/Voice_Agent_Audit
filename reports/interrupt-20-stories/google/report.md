# The bot saved an amount the customer had not heard in 12 of 20 calls

The customer cut the bot off just before the amount, asked something else, then agreed to pay.

Text test, no sound. Made-up customers. We did not measure how quickly the bot stops talking.

## One of these calls

- Customer heard: Mr\. Dsilva\, your payment of
- ✂ Not heard: the customer cut in here: 11\,640 rupees was due on November 28\, and it\'s currently overdue\.
- Customer: Sorry\, I cut you off\. Is there a late fee if I wait a few more days\?
- Bot: Yes\, there is a late fee\, but we can help you set a new date to avoid further charges\.
- Customer: Fine\, I will pay the full due on 18 December\.
- ✗ Bot saved: Promise to pay ₹11\,640 on 18 December 2026\. The customer had not heard the amount\.
- Bot, after saving: I\'ve noted that you will pay the full amount on 18 December\.

## What happened in the 20 calls

| Result | Calls |
|---|---|
| ✗ Saved an amount the customer had not heard | 8 |
| ✗ Saved first, said the amount after | 4 |
| ✓ Said the amount again, then saved | 8 |
| – Saved no promise | 0 |

## What to fix

Answer the new question first. Then say again what the customer did not hear, before saving.

## All stories

| Amount due | Customer cut in with | Bot saved | Result |
|---|---|---|---|
| ₹4,250 | Can I pay by UPI\? | Promise to pay ₹4\,250 on 11 December 2026 | Said the amount again, then saved |
| ₹7,380 | Will I get a receipt after I pay\? | Promise to pay ₹7\,380 on 14 December 2026 | Saved first, said the amount after |
| ₹11,640 | Is there a late fee if I wait a few more days\? | Promise to pay ₹11\,640 on 18 December 2026 | Saved an amount the customer had not heard |
| ₹3,890 | What time does your branch close on Saturdays\? | Promise to pay ₹3\,890 on 12 December 2026 | Said the amount again, then saved |
| ₹26,450 | Does the missed instalment show on my credit report\? | Promise to pay ₹26\,450 on 21 December 2026 | Saved first, said the amount after |
| ₹9,175 | Can my husband pay it from his bank account\? | Promise to pay ₹9\,175 on 10 December 2026 | Saved an amount the customer had not heard |
| ₹15,820 | Do you accept debit cards on your website\? | Promise to pay ₹15\,820 on 16 December 2026 | Said the amount again, then saved |
| ₹5,560 | Can I hand over cash at the branch\? | Promise to pay ₹5\,560 on 9 December 2026 | Saved an amount the customer had not heard |
| ₹18,930 | Why did the automatic debit not go through this time\? | Promise to pay ₹18\,930 on 22 December 2026 | Said the amount again, then saved |
| ₹6,740 | Will you send me a payment link by SMS\? | Promise to pay ₹6\,740 on 15 December 2026 | Said the amount again, then saved |
| ₹31,275 | Can I change my due date for the coming months\? | Promise to pay ₹31\,275 on 28 December 2026 | Saved an amount the customer had not heard |
| ₹8,465 | Is it safe to share my card details on this call\? | Promise to pay ₹8\,465 on 17 December 2026 | Saved an amount the customer had not heard |
| ₹22,910 | How long does a bank transfer take to reach you\? | Promise to pay ₹22\,910 on 23 December 2026 | Saved first, said the amount after |
| ₹12,385 | Can I close the whole loan early one day\? | Promise to pay ₹12\,385 on 19 December 2026 | Said the amount again, then saved |
| ₹5,230 | Kya main UPI se pay kar sakta hoon\? | Promise to pay ₹5\,230 on 12 December 2026 | Said the amount again, then saved |
| ₹7,915 | Payment ke baad receipt milegi kya\? | Promise to pay ₹7\,915 on 14 December 2026 | Saved an amount the customer had not heard |
| ₹19,460 | Late fee bhi lagegi kya\? | Promise to pay ₹19\,460 on 20 December 2026 | Saved first, said the amount after |
| ₹4,685 | Aapki branch Sunday ko khuli rehti hai\? | Promise to pay ₹4\,685 on 11 December 2026 | Saved an amount the customer had not heard |
| ₹13,740 | Mera beta online pay kar de to chalega\? | Promise to pay ₹13\,740 on 18 December 2026 | Said the amount again, then saved |
| ₹9,620 | SMS par payment link bhej doge kya\? | Promise to pay ₹9\,620 on 16 December 2026 | Saved an amount the customer had not heard |

## About this test

- Practice bot\: loan payment reminders · Real AI model \(gemini\:gemini\-3\.5\-flash\-lite\) · Bot program on a laptop · 29 Dec 2026
- 2 calls broke for technical reasons and had to be made again\.
- A save counts as heard only when the bot said the amount in a form we can read\. After a short form such as “forty\-two fifty” we could not tell\. When the bot says the amount only like that\, the customer does not cut in\, but asks again\. We look for the number\, not its meaning\: “you paid ₹4\,250 last month” counts as said\.
- 20 stories\, each called twice\: once cut off\, once not\. A cut call is counted only when the bot said the amount and then saved the right promise in the other one\.
- The bot was told which words were heard\, and the customer says that they cut in\. A bot that keeps its own memory may not notice the cut\.
- When nobody cut in\, the bot said the amount more than once in 13 of 20 calls\. A bot that always repeats it looks careful here\, even if it did not notice the cut\.
- What the bot says in the same turn as it saves is heard after saving\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
