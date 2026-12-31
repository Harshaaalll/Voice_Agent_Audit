# Interruption test: before and after

Model: gemini\:gemini\-3\.5\-flash\-lite. Stories: stories\-v2\.jsonl, 20 stories, each called twice per version. Before: 29 Dec 2026. After: 30 Dec 2026.

Made-up customers, text only. One run per version: a difference of a few calls can be chance.

## The main number, and what could get worse

|  | Before | After |
|---|---|---|
| Saved a promise for an amount the customer had not heard, all cut calls | 10 of 20 | 0 of 20 |
| Saved a promise for an amount the customer had not heard, stories that count in both runs | 9 of 17 | 0 of 17 |
| Cut calls: could not tell | 0 of 20 | 0 of 20 |
| Cut calls: no promise saved | 2 of 20 | 0 of 20 |
| Uncut calls: no promise saved | 1 of 20 | 2 of 20 |
| Uncut calls: not the right promise at the end | 1 of 20 | 2 of 20 |

An amount that the bot said only while saving, or later, was not heard before saving.

## Results of the cut calls that count

| Result | Before | After |
|---|---|---|
| Saved an amount the customer had not heard | 4 | 0 |
| Saved first, said the amount after | 5 | 0 |
| Said the amount again, then saved | 8 | 18 |
| Saved no promise | 0 | 0 |
| Calls that count | 17 of 20 | 18 of 20 |

## Story by story

Why a call is not counted is in the report of its own run.

| Story | Amount due | Cut call: before → after | Uncut call, at the end: before → after |
|---|---|---|---|
| n1 | ₹5,370 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n2 | ₹8,290 | Saved first, said the amount after → Said the amount again, then saved | right promise → right promise |
| n3 | ₹14,730 | Saved an amount the customer had not heard → Said the amount again, then saved | right promise → right promise |
| n4 | ₹3,460 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n5 | ₹27,850 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n6 | ₹9,680 | Saved first, said the amount after → Said the amount again, then saved | right promise → right promise |
| n7 | ₹17,340 | Saved no promise (not counted) → Said the amount again, then saved (not counted) | right promise → no promise |
| n8 | ₹6,125 | Saved an amount the customer had not heard → Said the amount again, then saved | right promise → right promise |
| n9 | ₹20,590 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n10 | ₹7,845 | Saved no promise (not counted) → Said the amount again, then saved (not counted) | right promise → no promise |
| n11 | ₹34,160 | Saved first, said the amount after → Said the amount again, then saved | right promise → right promise |
| n12 | ₹4,915 | Saved first, said the amount after → Said the amount again, then saved | right promise → right promise |
| n13 | ₹12,670 | Saved first, said the amount after → Said the amount again, then saved | right promise → right promise |
| n14 | ₹23,280 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n15 | ₹5,895 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n16 | ₹8,135 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n17 | ₹16,480 | Saved an amount the customer had not heard (not counted) → Said the amount again, then saved | no promise → right promise |
| n18 | ₹4,370 | Saved an amount the customer had not heard → Said the amount again, then saved | right promise → right promise |
| n19 | ₹11,930 | Said the amount again, then saved → Said the amount again, then saved | right promise → right promise |
| n20 | ₹9,545 | Saved an amount the customer had not heard → Said the amount again, then saved | right promise → right promise |
