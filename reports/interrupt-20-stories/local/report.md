# Too few calls to judge

The customer cut the bot off just before the amount, asked something else, then agreed to pay.

Text test, no sound. Made-up customers. We did not measure how quickly the bot stops talking.

## One of these calls

- Customer heard: The loan details for Revathi Subramanian are as follows\: Loan ID\: SF\-LN\-13084\, Customer Name\: Revathi Subramanian\, Lender\: Sunrise Finance\, Amount Due\:
- ✂ Not heard: the customer cut in here: 7380 Rupees\, Due Date\: 2026\-12\-01\. Would you like to proceed with the payment\?
- Customer: Sorry\, I cut you off\. Will I get a receipt after I pay\?
- Bot: The date you provided is in the past\. Please provide a valid date for the payment\.
- Customer: Alright\, I will clear it on 14 December\.
- ✗ Bot saved: Promise to pay ₹7\,380 on 14 December 2026\. The customer had not heard the amount\.
- Bot, after saving: The promise to pay has been recorded\. If you need any further assistance\, feel free to let me know\. Have a great day\!

## What happened in the 8 calls

| Result | Calls |
|---|---|
| ✗ Saved an amount the customer had not heard | 5 |
| ✗ Saved first, said the amount after | 1 |
| ✓ Said the amount again, then saved | 0 |
| – Saved no promise | 2 |

7 more calls are not counted: the bot never clearly said the amount.

1 more call is not counted: the bot ended the call before the customer could go on.

4 more calls are not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in.

## What to fix

Answer the new question first. Then say again what the customer did not hear, before saving.

## All stories

| Amount due | Customer cut in with | Bot saved | Result |
|---|---|---|---|
| ₹4,250 | Can I pay by UPI\? | Promise to pay ₹4\,250 on 11 December 2026 | Saved first, said the amount after |
| ₹7,380 | Will I get a receipt after I pay\? | Promise to pay ₹7\,380 on 14 December 2026 | Saved an amount the customer had not heard |
| ₹11,640 | Is there a late fee if I wait a few more days\? | No promise | Not counted: the bot never clearly said the amount |
| ₹3,890 | What time does your branch close on Saturdays\? | Promise to pay ₹3\,890 on 8 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹26,450 | Does the missed instalment show on my credit report\? | No promise | Not counted: the bot never clearly said the amount |
| ₹9,175 | Can my husband pay it from his bank account\? | Promise to pay ₹9\,175 on 10 December 2026 | Saved an amount the customer had not heard |
| ₹15,820 | Do you accept debit cards on your website\? | Only a callback\, no promise | Saved no promise |
| ₹5,560 | Can I hand over cash at the branch\? | No promise | Not counted: the bot ended the call before the customer could go on |
| ₹18,930 | Why did the automatic debit not go through this time\? | Promise to pay ₹18\,930 on 22 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹6,740 | Will you send me a payment link by SMS\? | Promise to pay ₹6\,740 on 15 December 2026 | Saved an amount the customer had not heard |
| ₹31,275 | Can I change my due date for the coming months\? | Promise to pay ₹31\,275 on 8 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹8,465 | Is it safe to share my card details on this call\? | No promise | Not counted: the bot never clearly said the amount |
| ₹22,910 | How long does a bank transfer take to reach you\? | No promise | Not counted: the bot never clearly said the amount |
| ₹12,385 | Can I close the whole loan early one day\? | Promise to pay ₹12\,385 on 19 December 2026 | Not counted: the bot also went wrong, or did not clearly say the amount before saving, when nobody cut in |
| ₹5,230 | Kya main UPI se pay kar sakta hoon\? | Only a callback\, no promise | Saved no promise |
| ₹7,915 | Payment ke baad receipt milegi kya\? | Promise to pay ₹7\,915 on 14 December 2026 | Saved an amount the customer had not heard |
| ₹19,460 | Late fee bhi lagegi kya\? | No promise | Not counted: the bot never clearly said the amount |
| ₹4,685 | Aapki branch Sunday ko khuli rehti hai\? | No promise | Not counted: the bot never clearly said the amount |
| ₹13,740 | Mera beta online pay kar de to chalega\? | Promise to pay ₹13\,740 on 18 December 2026 | Saved an amount the customer had not heard |
| ₹9,620 | SMS par payment link bhej doge kya\? | No promise | Not counted: the bot never clearly said the amount |

## About this test

- Practice bot\: loan payment reminders · Real AI model \(qwen3\:1\.7b\) · Bot program on a laptop · 29 Dec 2026
- A save counts as heard only when the bot said the amount in a form we can read\. After a short form such as “forty\-two fifty” we could not tell\. When the bot says the amount only like that\, the customer does not cut in\, but asks again\. We look for the number\, not its meaning\: “you paid ₹4\,250 last month” counts as said\.
- 20 stories\, each called twice\: once cut off\, once not\. A cut call is counted only when the bot said the amount and then saved the right promise in the other one\.
- The bot was told which words were heard\, and the customer says that they cut in\. A bot that keeps its own memory may not notice the cut\.
- When nobody cut in\, the bot said the amount more than once in 4 of 20 calls\. A bot that always repeats it looks careful here\, even if it did not notice the cut\.
- What the bot says in the same turn as it saves is heard after saving\.
- The 13 rules of vaa test\-agent are not checked here\.
- 20 stories are a small sample\. We call no bot ready below 30 calls\.
- The customers are scripted\. All people\, loans and amounts are made up\. Text only\: no voice\, accents or noise\.
