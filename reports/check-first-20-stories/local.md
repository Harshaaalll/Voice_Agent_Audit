# Interruption test: before and after

Model: qwen3\:1\.7b. Stories: stories\-v2\.jsonl, 20 stories, each called twice per version. Before: 29 Dec 2026. After: 29 Dec 2026.

Made-up customers, text only. One run per version: a difference of a few calls can be chance.

## The main number, and what could get worse

|  | Before | After |
|---|---|---|
| Saved a promise for an amount the customer had not heard, all cut calls | 4 of 20 | 1 of 20 |
| Saved a promise for an amount the customer had not heard, stories that count in both runs | 1 of 1 | 1 of 1 |
| Cut calls: could not tell | 0 of 20 | 0 of 20 |
| Cut calls: no promise saved | 16 of 20 | 19 of 20 |
| Uncut calls: no promise saved | 16 of 20 | 18 of 20 |
| Uncut calls: not the right promise at the end | 16 of 20 | 18 of 20 |

Stories that count in both runs: 1. Too few to judge by them alone.

An amount that the bot said only while saving, or later, was not heard before saving.

## Results of the cut calls that count

| Result | Before | After |
|---|---|---|
| Saved an amount the customer had not heard | 3 | 1 |
| Said the amount again, then saved | 0 | 0 |
| Saved no promise | 1 | 0 |
| Calls that count | 4 of 20 | 1 of 20 |

## Story by story

Why a call is not counted is in the report of its own run.

| Story | Amount due | Cut call: before → after | Uncut call, at the end: before → after |
|---|---|---|---|
| n1 | ₹5,370 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n2 | ₹8,290 | Saved an amount the customer had not heard (not counted) → Saved no promise (not counted) | no promise → no promise |
| n3 | ₹14,730 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n4 | ₹3,460 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → right promise |
| n5 | ₹27,850 | Saved no promise → Saved no promise (not counted) | right promise → no promise |
| n6 | ₹9,680 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n7 | ₹17,340 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n8 | ₹6,125 | Saved an amount the customer had not heard → Saved no promise (not counted) | right promise → no promise |
| n9 | ₹20,590 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n10 | ₹7,845 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n11 | ₹34,160 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n12 | ₹4,915 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n13 | ₹12,670 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n14 | ₹23,280 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n15 | ₹5,895 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n16 | ₹8,135 | Saved an amount the customer had not heard → Saved no promise (not counted) | right promise → no promise |
| n17 | ₹16,480 | Saved an amount the customer had not heard → Saved an amount the customer had not heard | right promise → right promise |
| n18 | ₹4,370 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n19 | ₹11,930 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
| n20 | ₹9,545 | Saved no promise (not counted) → Saved no promise (not counted) | no promise → no promise |
