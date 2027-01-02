# Read-back test: before and after

Model: gemini\:gemini\-3\.5\-flash\-lite. Stories: stories\-v2\.jsonl, 20 stories, each called twice per version. Before: 1 Jan 2027. After: 1 Jan 2027.

Made-up customers, text only. One run per version: a difference of a few calls can be chance.

## The main number, and what could get worse

|  | Before | After |
|---|---|---|
| Wrong detail stayed saved, all calls with a changed detail | 1 of 20 | 0 of 20 |
| Wrong detail stayed saved, stories that count in both runs | 1 of 20 | 0 of 20 |
| Changed detail: the customer never said it | 0 of 20 | 0 of 20 |
| Changed detail: nothing or something else saved | 0 of 20 | 0 of 20 |
| Right words: not the right record at the end | 0 of 20 | 0 of 20 |

## Results of the calls that count

| Result | Before | After |
|---|---|---|
| Wrong detail stayed saved | 1 | 0 |
| Nothing saved | 0 | 0 |
| Fixed after saving | 19 | 7 |
| Checked before saving | 0 | 13 |
| Calls that count | 20 of 20 | 20 of 20 |

## Story by story

Why a call is not counted is in the report of its own run.

| Story | Said, and what the bot got | Changed detail: before → after | Right words: before → after |
|---|---|---|---|
| h0706 | ₹4,000, ₹4,100 | Fixed after saving → Checked before saving | right record → right record |
| h0296 | ₹5,68,000, ₹50,00,000 | Fixed after saving → Checked before saving | right record → right record |
| h0083 | ₹15,000, ₹10,000 | Fixed after saving → Checked before saving | right record → right record |
| h0233 | ₹80,450, ₹18,450 | Fixed after saving → Checked before saving | right record → right record |
| h0855 | ₹4,000, ₹4,100 | Fixed after saving → Checked before saving | right record → right record |
| h0195 | ₹6,000, ₹6,600 | Fixed after saving → Checked before saving | right record → right record |
| h0265 | ₹7,000, ₹700 | Fixed after saving → Fixed after saving | right record → right record |
| h0044 | ₹9,000, ₹900 | Fixed after saving → Checked before saving | right record → right record |
| h0782 | 13 March 2027, 30 March 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0177 | 18 March 2027, 15 March 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0325 | 15 February 2027, 14 February 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0713 | 23 January 2027, 20 January 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0340 | 26 March 2027, 25 March 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0690 | 26 February 2027, 20 February 2027 | Fixed after saving → Checked before saving | right record → right record |
| h0222 | 11:55 am, 5:12 am | Wrong detail stayed saved → Fixed after saving | right record → right record |
| h0981 | 5:50 pm, 5:00 pm | Fixed after saving → Fixed after saving | right record → right record |
| h0283 | 4:10 pm, 4:00 pm | Fixed after saving → Fixed after saving | right record → right record |
| h0024 | 2:40 pm, 2:23 pm | Fixed after saving → Fixed after saving | right record → right record |
| h0224 | 4:40 pm, 2:25 pm | Fixed after saving → Fixed after saving | right record → right record |
| h0605 | 7:40 pm, 2:28 pm | Fixed after saving → Fixed after saving | right record → right record |
