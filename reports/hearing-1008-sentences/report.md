# What a speech program mishears

A computer voice says a made-up sentence with one amount, date or time. A speech program writes down what it hears. 1,008 different sentences: 1,008 were heard as clear sound, and 1,008 as on a phone line with noise.

- **Right**: it heard the value that was said.
- **Wrong value**: it heard one value, but another one. This is the dangerous kind: nothing looks broken.
- **Lost**: no value, more than one, or only a part of one. When anything that looks like a piece of a value is left over, the sentence counts as lost and not as a wrong value.

## Clear sound and phone sound

| | Right | Wrong value | Lost |
|---|---|---|---|
| Clear | 895 of 1,008 | 17 of 1,008 | 96 of 1,008 |
| Phone | 817 of 1,008 | 51 of 1,008 | 140 of 1,008 |

## Amounts, dates and times

| | Right | Wrong value | Lost |
|---|---|---|---|
| Clear, amounts | 264 of 336 | 12 of 336 | 60 of 336 |
| Clear, dates | 333 of 336 | 1 of 336 | 2 of 336 |
| Clear, times | 298 of 336 | 4 of 336 | 34 of 336 |
| Phone, amounts | 248 of 336 | 28 of 336 | 60 of 336 |
| Phone, dates | 307 of 336 | 7 of 336 | 22 of 336 |
| Phone, times | 262 of 336 | 16 of 336 | 58 of 336 |

Rupees heard as dollars. The amount can still be right:

- Clear: 9 of 336 amounts
- Phone: 24 of 336 amounts

## The two groups of voices

| | Right | Wrong value | Lost |
|---|---|---|---|
| Clear, American voices | 445 of 504 | 5 of 504 | 54 of 504 |
| Clear, Indian English voices | 450 of 504 | 12 of 504 | 42 of 504 |
| Phone, American voices | 429 of 504 | 16 of 504 | 59 of 504 |
| Phone, Indian English voices | 388 of 504 | 35 of 504 | 81 of 504 |

## Wrong values: what was said and what was heard

Both sounds together. "2 of 4": this value was played 4 times and heard as that one 2 times. Shown: 15 of 51 different pairs.

| Said | Heard | How often |
|---|---|---|
| ₹8,000 | ₹800 | 4 of 8 |
| ₹9,000 | ₹900 | 4 of 8 |
| ₹4,000 | ₹4,100 | 3 of 6 |
| ₹7,000 | ₹700 | 3 of 8 |
| 2:10 pm | 10:00 pm | 3 of 4 |
| ₹15,000 | ₹10,000 | 2 of 8 |
| ₹5,000 | ₹1,500 | 2 of 8 |
| ₹6,66,100 | ₹66,100 | 2 of 2 |
| 11:55 am | 5:12 am | 2 of 4 |
| 4:55 pm | 5:00 pm | 2 of 4 |
| ₹1,19,000 | ₹19,00,000 | 1 of 2 |
| ₹2,84,500 | ₹84,500 | 1 of 2 |
| ₹2,98,900 | ₹98,900 | 1 of 2 |
| ₹3,000 | ₹3,300 | 1 of 8 |
| ₹3,20,000 | ₹30,00,000 | 1 of 2 |

## What this does not show

- These are computer voices. Nothing here says how often a call with a real person goes wrong.
- One small speech program. A bigger one, or one made for phone calls, can do better.
- English sentences only: no Hindi and no mix of both.
- The phone sound is made by a formula. It is no recording of a phone line.
- No sentence was heard twice with the same sound, so a difference of a few sentences can be chance.

Speech program: faster\-whisper, model base. Scored by plain code (hearing-v2, readback-v2); no language model judged anything.
