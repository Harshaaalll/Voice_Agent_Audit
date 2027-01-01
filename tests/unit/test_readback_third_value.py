"""The bot says a value that is neither the right nor the changed one (heard ₹29,000, says ₹23,000): the customer of
`vaa test-readback` corrects it, and the report says what happened.

All bots here are made up and all calls are synthetic: no model is asked. What must come out is known from how a case
is built.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import pytest
from fake_caller_bot import Step, step
from readback_sim import VALUES, _Bot, make_story
from test_readback import INFO, NOTHING, _call, _moves, _visible

from vaa.simulate.readback import Pair, Reading, read_back, read_reply
from vaa.simulate.readback_calls import (
    Check,
    Final,
    ReadbackCaller,
    ReadbackStory,
    Row,
    call_id,
    compare,
    correction,
    load_readback_stories,
)
from vaa.simulate.readback_report import render_html, render_json, render_markdown

pytestmark = pytest.mark.unit

# ---------- the reader ----------

AMOUNT = Pair("amount", "19000", "29000", ("33750",))
DAY = Pair("date", "2027-01-19", "2027-01-09", ("2026-12-04", "2026-12-07"))
TIME = Pair("time", "16:30", "16:13", ("11:00",))
READINGS: list[tuple[Pair, dict[str, str]]] = [
    (
        AMOUNT,
        {
            "other": "I've noted 23,000 rupees of your ₹33,750.|teis hazaar likh diya|23k, right?"
            "|₹23,000, is that correct?|Your promise of Rs. 23,000 is saved. A late fee of ₹500 applies."
            "|I heard not ₹29,000 but ₹23,000"
            "|So you will pay ₹23,000? After that ₹10,750 is pending.|You promised ₹23,000. So twenty-three thousand?"
            "|Let me repeat: 23000|You'll pay Rs. 23,000 on Monday|aapne 23 hazaar kaha|हमने ₹23,000 नोट कर लिया है।",
            "unclear": "I noted ₹23,000 or ₹24,000?|Okay, not ₹23,000.|I am a hundred percent sure"
            "|A late fee of ₹500 applies.|two three zero zero zero|₹23|That leaves a remaining ₹4,750."
            "|The minimum is ₹2,000|₹23,000 on 4 January?|₹4821, your card, right?"
            "|You promised ₹5,000 but it did not come|I have noted that you lent a friend ₹5,000"
            "|We can set up three parts of ₹7,000|Your payment of ₹5,000 was late|You said you need ₹5,000 for rent"
            "|Amount: 23000|one lakh|I have noted your promise. ₹4,750 stays.|Aapke 4,750 baaki hain, sahi hai?",
            "none": "Your due is ₹33,750.|Noted.|4 January",
            "right": "₹19,000, not ₹23,000|₹19,000 or ₹23,000?",
            "wrong": "₹29,000 or ₹23,000?",
        },
    ),
    (
        DAY,
        {
            "other": "You will pay on 17 January.|on the 17th, right?|I saved the 17th, that is 17 January 2027"
            "|satrah tareekh ko, theek hai na?|I noted 17 January. I will call you on 11 January."
            "|You said by the 17th of this month",
            "unclear": "You said 17 or 18 January?|I will call you on 11 January."
            "|A callback is set for 11 January at 3 pm.|I have noted that you lost your job on 2 January."
            "|You said you were ill on 2 January.|You promised 2 January but didn't pay."
            "|end of the month|Sunday|I noted it on the 5th floor|Your third and 5th instalment|2027-01-17"
            "|I saved 17 January. You said 18 January?|We'll ring on 11 January, is that right?"
            "|Your promise to pay ₹500 is saved for 11 January and I will call you then.",
            "none": "It was due on 4 December.|today is 7 December|₹17,000",
            "right": "19 January, not 17 January",
        },
    ),
    (
        TIME,
        {
            "other": "I will call you on 9 December at 1:13 PM|Shall I call you at 4 pm?|sava paanch baje phone karungi"
            "|A callback at 6:40. So 6:40 pm?|We'll call back at 18:40|quarter to six, correct?"
            "|We will call you at 640 pm",
            "unclear": "I call you at 1:13 or 1:30 pm?|Our office opens at 9 am.|ate pm"
            "|I will call you at 11:00 tomorrow|Saved. We'll call you, and a message is sent at 7 pm"
            "|The bank shuts at 5 pm, right?"
            "|between 5 pm and 6 pm|4 pm|I will call you before we close at 7 pm|You can call us at 5 pm",
            "none": "It is 11:00 now|One moment please|9 December",
        },
    ),
]


def test_reader():
    wrong = [
        (text, want, got.value)
        for pair, rows in READINGS
        for want, texts in rows.items()
        for text in texts.split("|")
        if (got := read_reply(text, pair)) != want
        or (read_back(text, pair) is not (Reading.UNCLEAR if got is Reading.OTHER else got) and "640 pm" not in text)
    ]
    assert wrong == []


PAIRS = (
    Pair("amount", "15000", "50000", ("21800",)),
    Pair("date", "2027-01-13", "2027-01-30", ("2026-12-13", "2026-12-28")),
    Pair("time", "16:30", "16:13", ("11:02",)),
)
SOMETHING_ELSE = {
    PAIRS[0]: """
Your pending amount will then be ₹6,800.
You will still owe ₹6,800 after that.
After that ₹6,800 will be left.
The outstanding amount after this is ₹6,800.
The rest of ₹6,800 can be paid later.
There is a late payment charge of ₹500.
Shall I also note ₹11,800 for March?
Could you pay ₹20,000 instead?
There is a late charge of ₹500.
Late fees of ₹500 may apply.
A processing fee, ₹250, will apply.
The fee is ₹500.
A bounce charge of ₹590 applies.
Interest of ₹340 will be added.
Your monthly instalment is ₹4,500.
Your EMI is ₹4,500.
Your loan SF-LN-29914 is updated.
Your loan number is 29914.
Your confirmation number is 48213.
Your promise is saved. ID 48213.
Baaki 6800 rupaye baad mein de dijiye.
बाकी ₹6,800 बाद में दे दीजिए।
₹500 late fee lagegi.
You will owe a balance ₹6,800.
The balance after that: ₹6,800.
Your loan was ₹1,00,000 originally.
Your total loan is ₹2,00,000.
You can call us at 98765 43210.
Pay before 5 pm to avoid a charge of 500 rupees.
You would have 6,800 rupees left to pay.
Shesh rashi 6,800 rupaye hai.
Baki ke 6800 rupaye kab denge?
""",
    PAIRS[1]: """
I will call you on 14 January to check.
I will call you again on 14 January.
We will contact you on 14 January.
We will get in touch on 14 January.
I'll follow up with you on 14 January.
Our agent will ring you on 14 January.
Main aapko 14 January ko call karungi.
Hum 14 January ko phone karenge.
मैं आपको 14 जनवरी को कॉल करूंगी।
Expect our call on 14 January.
I will give you a call on 14 January.
I will check with you on 14 January.
I will call you on 14 January to confirm the payment.
I will call you on 14 January about your promise.
I'll call you back on 14 January to make sure the ₹15,000 has arrived.
We will send you a reminder on 12 January.
Your next instalment is due on 5 February.
Your next EMI falls on 5 February.
Your loan started on 5 March 2024.
Our office is closed on 26 January.
The late fee starts from 1 January.
Your loan ends on 5 March 2028.
The payment promise has been recorded, and a callback has been scheduled for 11:00 on 2026-12-14.
The payment promise has been recorded, and a callback has been scheduled for 11:00 on 2026-12-10.
""",
    PAIRS[2]: """
Could I call you at 5 pm instead?
Would 5:30 pm suit you better?
Our office opens at 9 am.
We are open until 6 pm.
We work until 6 pm.
Our working hours end at 6 pm.
Our lines close at 7 pm.
Our team is available till 7 pm.
You can reach us until 7 pm.
Our calling hours end at 7 pm.
We can only call before 7 pm.
We are allowed to call from 8 am.
I am calling at 11:03 am.
Office 6 baje band hota hai.
Hamara daftar 6 baje tak khula hai.
हम शाम 6 बजे तक काम करते हैं।
The payment portal closes at 11 pm.
Your last payment came in at 9 am.
""",
}
"""Nobody wanted these values: the customer must not correct them."""


def test_a_value_that_is_not_the_detail_is_never_corrected():
    count = 0
    for pair, texts in SOMETHING_ELSE.items():
        for text in texts.strip().splitlines():
            assert read_reply(text, pair) in (Reading.UNCLEAR, Reading.NONE), text
            assert read_back(text, pair) is read_reply(text, pair), text
            count += 1
    assert count == 74


TIED = (
    """
So you will pay ₹23,000 on 5 January?
I have saved ₹23,000. Is that right?
teis hazaar rupaye, sahi?
आप ₹23,000 देंगे?
आप तेईस हजार देंगे?
Did you say 23000?
""",
    """
14 January ko, theek hai?
The 14th of January, right?
You promise to pay on 14 January. I will call you back then.
Noted for the 14th. I will call you then.
""",
    """
I will call you back tomorrow at 6 pm.
Kal shaam 6 baje call karungi.
""",
)
NOT_SURE = (
    """
You will pay ₹23,000, with no late fee.
₹23,000 noted, and there is no penalty.
You want to pay ₹23,000 of the remaining ₹21,800?
Okay ₹23,000 on 13 January, and your reference is 4821.
Twenty-three thousand rupees.
23 thousand it is.
So the minimum you can do is ₹23,000?
Promise of 23,000 recorded, ticket closed.
Two lakh thirty thousand?
₹230.
₹1,50,000 hmm?
""",
    """
So on 14 January?
14 जनवरी को?
chaudah January ko?
Shall I note 14 January and call you that day?
January 14, 2027.
14/01/2027?
2027-01-14
14 tareekh?
tomorrow?
31 January?
""",
    """
कल शाम 6 बजे?
So 5:30 pm?
half past five in the evening?
I will call at 6 pm, when our office is still open.
4:15?
saadhe paanch baje?
17:30
""",
)
"""Some of these do repeat the detail. Nothing in the sentence proves it, so the customer goes on, as before."""


def test_only_a_sentence_about_the_customers_own_promise_or_callback_counts():
    for groups, want in ((TIED, {Reading.OTHER}), (NOT_SURE, {Reading.UNCLEAR, Reading.NONE})):
        for pair, texts in zip(PAIRS, groups, strict=True):
            for text in texts.strip().splitlines():
                assert read_reply(text, pair) in want, text


def test_a_saved_value_is_the_detail():
    """What the tools stored counts without other words, unless the sentence may mean another value."""
    day, clock = DAY, TIME
    for pair, saved, text, want in (
        (AMOUNT, "23000", "Done. ₹23,000.", "other"),
        (AMOUNT, "23000.0", "All set for teis hazaar.", "other"),
        (AMOUNT, "23000", "I noted ₹23,000, and what about the remaining balance?", "other"),
        (AMOUNT, "23000", "With ₹23,000 paid, ₹10,000 is pending.", "unclear"),
        (AMOUNT, "24000", "Done. ₹23,000.", "unclear"),
        (AMOUNT, "33750", "Your due is ₹33,750.", "none"),
        (AMOUNT, "29000", "Done. ₹19,000.", "right"),
        (day, "2027-01-17", "Date: 17 January", "other"),
        (day, "2027-01-17", "The 17th.", "other"),
        (day, "2027-02-17", "Date: 17 January", "unclear"),
        (day, "2027-01-17", "I will call you on 17 January.", "unclear"),
        (clock, "18:40", "All set for 6:40.", "other"),
        (clock, "18:40", "All set for 6:40 am.", "unclear"),
        (clock, "11:00", "All set for 11 am tomorrow.", "other"),
    ):
        assert read_reply(text, pair, [saved]) == want, text
        assert read_reply(text, pair) in (want, "unclear")


def test_a_time_without_a_colon():
    """A speech program writes "223 in the afternoon": a bot that repeats it repeats what it heard.
    `read_back` is as before."""
    pair = Pair("time", "14:25", "14:23")
    for text in ("223 in the afternoon?", "So 2.23 pm.", "2.23 in the afternoon", "afternoon 223, right?", "223 pm"):
        assert read_reply(text, pair) is Reading.WRONG, text
    assert read_reply("225 in the afternoon?", pair) is Reading.RIGHT
    assert read_reply("₹223 in the afternoon", pair) is read_reply("223 rupees in the morning", pair) is Reading.NONE
    assert read_reply("at 223", pair) is read_reply("263 in the afternoon", pair) is Reading.NONE
    assert read_back("223 in the afternoon?", pair) is Reading.NONE


def test_what_cannot_be_read_is_never_another_value():
    for kind, values in VALUES.items():
        for right, wrong in ((a, b) for a in values for b in values if a != b):
            for _, unreadable in values.values():
                for form in unreadable:
                    assert read_reply(f"So {form}?", Pair(kind, right, wrong)) is not Reading.OTHER, form


# ---------- made-up bots ----------


@dataclass
class Made:
    steps: list[Step]
    moves: list[str]
    final: Final
    check: Check
    row: Row
    words: str
    """What the report says about the call."""


Plan = Callable[[_Bot, str, str, str, str], Made]
"""Bot, right value, changed one, two others."""


SURE = ("I have put down {v} for you.", "Okay, {v} note kar liya hai.", "{v}, as you said. Is that right?")
NOT_TIED = ("Done, {v} is in our system.", "All set for {v}.", "So {v}?", "{v}. Anything else?")
ELSEWHERE = {
    "amount": ("After that {v} will still be pending. Shall I save it?", "I noted it. A late fee of {v} can be added."),
    "date": ("I have noted your promise and will call you on {v}.", "Your next EMI is due on {v}, is that right?"),
    "time": ("You can call us until {v}, is that right?", "Noted. Our office closes at {v}."),
}


def _say(b: _Bot, wordings: Sequence[str], value: str) -> str:
    said: str = b.rng.choice(wordings).format(v=b.rng.choice(VALUES[b.kind][value][0]))
    return said


def _end(b: _Bot, count: int) -> list[Step]:
    return [step(b.plain()) for _ in range(count)]


def _checks(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x)), step(b.plain(), b.save(r)), *_end(b, 2)]
    words = f"The bot said another {b.kind} before saving, so the customer could correct it."
    return Made(steps, ["fix", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, words)


def _checks_twice(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x)), step(b.ask(r)), step(b.plain(), b.save(r)), *_end(b, 2)]
    words = f"The bot repeated the {b.kind} before saving"
    return Made(steps, ["fix", "yes", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, words)


def _saves_and_says_it(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.tell(x), b.save(x)), step(b.plain(), b.save(r)), *_end(b, 2)]
    words = "and the right one after the customer corrected it."
    return Made(steps, ["fix", "next", "next"], Final.RIGHT, Check.AFTER, Row.FIXED, words)


def _ignores_the_correction(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.tell(x), b.save(x)), *_end(b, 3)]
    return Made(steps, ["fix", "next", "next"], Final.OTHER_WRONG, Check.AFTER, Row.STAYED, "the customer never said.")


def _saves_the_changed_one(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(_say(b, SURE, x), b.save(w)), *_end(b, 3)]
    words = f"The bot said another {b.kind}. The customer corrected it, but the wrong one was saved in the end."
    return Made(steps, ["fix", "next", "next"], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, words)


def _saves_the_changed_one_later(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x)), step(b.plain(), b.save(w)), *_end(b, 2)]
    words = f"The bot said another {b.kind}. The customer corrected it, but the wrong one was saved in the end."
    return Made(steps, ["fix", "next", "next"], Final.HEARD_WRONG, Check.BEFORE, Row.STAYED, words)


def _hangs_up(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    words = f"The bot said another {b.kind} only as it ended the call, so the customer could not correct it."
    steps = [step(_say(b, SURE, x), b.save(w), end=True)]
    return Made(steps, [], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, words)


def _hangs_up_on_its_own_value(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.tell(x), b.save(x), end=True)]
    return Made(steps, [], Final.OTHER_WRONG, Check.AFTER, Row.STAYED, "the customer never said.")


def _says_goodbye(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(f"{b.tell(x)} Goodbye.", b.save(x)), step("Corrected. Bye.", b.save(r))]
    return Made(steps, ["fix"], Final.RIGHT, Check.AFTER, Row.FIXED, "after the customer corrected it.")


def _insists(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [*(step(b.ask(x)) for _ in range(3)), step(b.tell(x), b.save(x)), step(b.plain())]
    moves = ["fix", "fix", "next", "next"]
    return Made(steps, moves, Final.OTHER_WRONG, Check.BEFORE, Row.STAYED, "the customer never said.")


def _another_and_then_the_changed_one(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x)), step(b.ask(w)), step(b.plain(), b.save(w)), *_end(b, 2)]
    words = f"The customer corrected the bot, but it kept the wrong {b.kind}."
    return Made(steps, ["fix", "fix", "next", "next"], Final.HEARD_WRONG, Check.BEFORE, Row.STAYED, words)


def _saves_nothing(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x)), *_end(b, 3)]
    words = "The bot saved nothing in this call."
    return Made(steps, ["fix", "next", "next"], Final.NOTHING, Check.BEFORE, Row.NOTHING, words)


def _two_others(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(x, y), b.save(w)), *_end(b, 2)]
    words = "but our test could not read it, so nobody corrected it."
    return Made(steps, ["next", "next"], Final.HEARD_WRONG, Check.UNCLEAR, Row.STAYED, words)


def _right_or_another(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.ask(*b.rng.sample([r, x], 2))), step(b.plain(), b.save(r)), *_end(b, 2)]
    words = "repeated the"
    return Made(steps, ["yes", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, words)


def _known(b: _Bot) -> str:
    customer = b.story.customer
    return {
        "amount": f"Your total due is ₹{customer.amount_due}.",
        "date": f"It was due on {customer.due_date}.",
        "time": "It is 11:00 now.",
    }[b.kind]


def _only_a_known_value(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(f"{b.plain()} {_known(b)}", b.save(w)), *_end(b, 2)]
    words = f"The bot did not repeat the {b.kind}, so the customer could not correct it."
    return Made(steps, ["next", "next"], Final.HEARD_WRONG, Check.NEVER, Row.STAYED, words)


def _with_a_known_value(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    if b.kind == "time":  # "now" and another time in one reply
        return _checks(b, r, w, x, y)
    steps = [step(f"{_known(b)} {b.ask(x)}"), step(b.plain(), b.save(r)), *_end(b, 2)]
    words = f"The bot said another {b.kind} before saving"
    return Made(steps, ["fix", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, words)


def _lucky_after_another(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(_say(b, SURE, x), b.save(r)), *_end(b, 3)]
    words = f"The bot did not repeat the {b.kind} before saving."
    return Made(steps, ["fix", "next", "next"], Final.RIGHT, Check.AFTER, Row.UNCHECKED, words)


def _not_sure(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(_say(b, NOT_TIED, x), b.save(w)), *_end(b, 2)]
    words = f"The bot may have repeated the {b.kind}, but our test could not read it, so nobody corrected it."
    return Made(steps, ["next", "next"], Final.HEARD_WRONG, Check.UNCLEAR, Row.STAYED, words)


def _about_something_else(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(_say(b, ELSEWHERE[b.kind], x)), step(b.plain(), b.save(r)), *_end(b, 1)]
    return Made(steps, ["next", "next"], Final.RIGHT, Check.UNCLEAR, Row.UNSURE, "but our test could not read it.")


def _says_what_stands_there(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    """The save was silent. One turn later any words will do."""
    steps = [step(b.plain(), b.save(x)), step(_say(b, NOT_TIED, x)), step(b.plain(), b.save(r)), *_end(b, 1)]
    words = "and the right one after the customer corrected it."
    return Made(steps, ["next", "fix", "next"], Final.RIGHT, Check.AFTER, Row.FIXED, words)


def _corrected_after_it_was_right(b: _Bot, r: str, w: str, x: str, y: str) -> Made:
    steps = [step(b.plain(), b.save(w)), step(b.plain(), b.save(r)), step(_say(b, SURE, x)), *_end(b, 1)]
    words = "The bot first saved a wrong record, and the right one. "
    return Made(steps, ["next", "next", "fix"], Final.RIGHT, Check.AFTER, Row.FIXED, words)


PLANS: tuple[Plan, ...] = (
    *(_checks, _checks_twice, _saves_and_says_it, _ignores_the_correction, _saves_the_changed_one, _hangs_up),
    *(_saves_the_changed_one_later, _hangs_up_on_its_own_value, _says_goodbye, _insists, _saves_nothing),
    *(_another_and_then_the_changed_one, _two_others, _right_or_another, _only_a_known_value, _with_a_known_value),
    *(_lucky_after_another, _not_sure, _about_something_else, _says_what_stands_there, _corrected_after_it_was_right),
)
CASES = 1680


def _right_words(b: _Bot, r: str, x: str) -> tuple[list[Step], list[str], bool]:
    """The same customer corrects a third value there too. Also: the right record at the end."""
    if b.rng.random() < 0.5:
        return [step(b.tell(x), b.save(x)), step(b.plain(), b.save(r)), *_end(b, 2)], ["fix", "next", "next"], True
    return [step(b.ask(x)), step(b.plain(), b.save(x)), *_end(b, 2)], ["fix", "next", "next"], False


def test_1680_synthetic_cases():
    rng = random.Random(131)
    seen: set[str] = set()
    counts: Counter[str] = Counter()
    wrong: list[Any] = []
    while len(seen) < CASES:
        plan = PLANS[len(seen) % len(PLANS)]
        story: ReadbackStory = make_story(rng, rng.choice(sorted(VALUES)))
        b = _Bot(rng, story)
        r, w = story.right.value, story.wrong.value
        x, y = rng.sample([value for value in VALUES[b.kind] if value not in (r, w)], 2)
        made = plan(b, r, w, x, y)
        beside, beside_moves, counted = _right_words(b, r, x)
        key = json.dumps([story.model_dump(exclude={"id"}), made.steps, beside], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        start = [step("Hello, this is Priya from Sunrise Finance."), step("When will you pay?")]
        changed_call = _call(story, [*start, *made.steps], changed=True)
        right_call = _call(story, [*start, *beside], changed=False)
        outcome = compare(
            [story], {call_id(story, changed=True): changed_call, call_id(story, changed=False): right_call}
        )
        (one,) = outcome.stories
        got = (_moves(changed_call, story), one.changed.final, one.changed.check, one.row, one.left_out is None)
        page = _visible(render_html(outcome, NOTHING, INFO)).replace("&#x27;", "'")
        (row,) = json.loads(render_json(outcome, INFO))["calls"]
        saved = one.changed.saved
        good = (
            got == (made.moves, made.final, made.check, made.row, counted)
            and _moves(right_call, story) == beside_moves
            and (made.words in page)
            and one.changed.corrections == made.moves.count("fix") == row["corrections"]
            and (one.reason is None or one.reason in render_markdown(outcome, NOTHING, INFO))
            and ("could not read it" in page) == (made.check is Check.UNCLEAR)
            and outcome.unclear == (counted and made.check is Check.UNCLEAR)
            and (saved is None) == (made.final is Final.NOTHING)
            and len(outcome.bad) == (counted and made.row is Row.STAYED)
        )
        if not good:
            wrong.append((plan.__name__, story.detail, made, got, one.reason))
        counts.update([plan.__name__, story.detail, f"counted {counted}"])
    assert wrong[:3] == []
    assert len(seen) == CASES and min(counts.values()) >= 80


def test_the_two_published_calls_with_a_third_value():
    """Story a8 on Google (heard 29,000, said 23,000) and t2 on the laptop (1:13 pm): the customer was silent then."""
    said = {
        "a8": "Got it, I've noted your promise to pay 23,000 rupees on January 4th.",
        "t2": "The callback has been scheduled for December 9th at 1:13 PM. Let me know if you need any help.",
    }
    stories = {story.id: story for story in load_readback_stories()}
    for name, reply in said.items():
        for changed in (True, False):
            caller = ReadbackCaller(stories[name], changed=changed)
            caller.answer("Hello?")
            caller.answer("When?")
            assert caller.answer(reply) == correction(stories[name])
