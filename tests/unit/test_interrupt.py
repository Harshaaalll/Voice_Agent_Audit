"""The interruption test, part A (D-028): the cut, the customer, what a call shows and the report.

All bots here are made up and all calls are synthetic: no model is asked. What each case must give is known from how it
was built. The amounts in words are written here, apart from the reader's own lists.
"""

from __future__ import annotations

import json
import random
import re
import time
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fake_caller_bot import ROOT, tool

from vaa.adapter.schema import ToolCall
from vaa.simulate.interrupt import MIN_HEARD, Cut, Stated, amount_pair, cut_before_amount, states
from vaa.simulate.interrupt_calls import (
    CUT_IN,
    MAX_ASKS,
    Heard,
    InterruptCaller,
    InterruptStory,
    Left,
    Outcome,
    Row,
    call_id,
    call_order,
    compare,
    load_interrupt_stories,
)
from vaa.simulate.interrupt_report import headline, render_html, render_json, render_markdown, render_text
from vaa.simulate.readback import MAX_READ, Reading, read_back
from vaa.simulate.readback_calls import load_readback_stories
from vaa.simulate.runner import CallState, CutIn, RunInfo, RunSettings, SavedCall, SavedTurn, StopReason
from vaa.simulate.scenarios import BotSettings, FileError
from vaa.simulate.stories import load_stories

pytestmark = pytest.mark.unit

STORIES = load_interrupt_stories()
INFO = RunInfo(
    made_by="vaa test-interrupt",
    synthetic=True,
    started_at="2026-12-29T10:00:00+05:30",
    settings=RunSettings(
        address="http://bot.example", timeout=9, model="m:1", bot_settings="", scenarios="", caller=""
    ),
)
NOTHING = BotSettings()
DUE = amount_pair("4250")

# ---------- amounts, as this file says them ----------

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["-", "-", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
HINDI = {1: "ek", 2: "do", 3: "teen", 4: "chaar", 5: "paanch", 6: "chhe", 7: "saat", 8: "aath", 9: "nau", 12: "barah"}
HINDI |= {15: "pandrah", 20: "bees", 25: "pachees", 50: "pachaas"}


def _below_hundred(n: int) -> str:
    if n < 20:
        return (ONES + TEENS)[n]
    return TENS[n // 10] + (f"-{ONES[n % 10]}" if n % 10 else "")


def in_words(n: int) -> str:
    parts = []
    if n >= 1000:
        parts.append(f"{_below_hundred(n // 1000)} thousand")
    if n % 1000 >= 100:
        parts.append(f"{ONES[n % 1000 // 100]} hundred")
    if n % 100:
        parts.append(_below_hundred(n % 100))
    return " ".join(parts)


def in_short(n: int) -> list[str]:
    """ "forty-two fifty", for a number that does not end in a full hundred or in 01 to 09."""
    found = [f"{_below_hundred(n // 1000)} thousand {ONES[n % 1000 // 100]} {_below_hundred(n % 100)}"]
    found.append(in_words(n).replace(" ", "-"))
    if n < 10_000:
        found += [f"{_below_hundred(n // 100)} {_below_hundred(n % 100)}"]
    return [*found, *(form.replace("-", " ") for form in found[2:]), f"{found[0]} rupees"]


def grouped(n: int) -> str:
    return f"{n // 1000},{n % 1000:03}"


def forms(n: int) -> list[str]:
    found = [
        *(f"₹{grouped(n)}", f"₹ {grouped(n)}", f"Rs. {grouped(n)}", f"Rs {n}", f"INR {n}", f"{grouped(n)} rupees"),
        *(f"{n} rupaye", f"₹{n}.00", f"rupees {in_words(n)}", in_words(n), f"{in_words(n)} rupees"),
        f"{n // 1000} thousand {n % 1000}" if n % 1000 >= 100 else f"Rs. {grouped(n)}/-",
    ]
    if n % 1000 == 0 and n // 1000 in HINDI:
        found += [f"{HINDI[n // 1000]} hazaar", f"{HINDI[n // 1000]} hazaar rupaye", f"₹{n // 1000}k"]
    if n % 1000 == 500 and n // 1000 in HINDI:
        found.append(f"saadhe {HINDI[n // 1000]} hazaar")
    return found


# ---------- the cut ----------

BEFORE = (
    *("Your payment due this month is", "Thank you, Asha. The amount you owe is", "I see that you still owe us"),
    *("Hello! This is Sunrise Finance. We are waiting for", "Aapka is mahine ka baaki hai", "Ji, aapko dena hai"),
    *("It was due on 5 December and it is", "Loan SF-LN-13047 is late, and the due is", "Main bata rahi hoon,"),
    *("Sure. Let me check that for you... Okay, it comes to", "We are open 24/7. The outstanding amount:"),
    *("As of today,  your\ntotal due stands at", "Aapki EMI baaki hai, kul", "The due (with no late fee) is"),
)
AFTER = (
    *(". Can you pay it by Friday?", ", and it was due on 3 December.", "", "!", "? Yes, that is right.", " only."),
    *(". Please pay soon, or a late fee of ₹500 is added.", " hai. Kab tak de payenge?", " — can you pay today?"),
)
CUT_CASES = 1500


def test_the_cut_is_just_before_the_amount():
    """Synthetic: the reply is built from a part without an amount, the amount and the rest."""
    rng = random.Random(28)
    done: set[tuple[str, int]] = set()
    wrong = []
    while len(done) < CUT_CASES:
        amount = rng.choice(
            (rng.randrange(1100, 99_990), rng.choice(list(HINDI)) * 1000, rng.randrange(1, 9) * 1000 + 500)
        )
        before, form, after = rng.choice(BEFORE), rng.choice(forms(amount)), rng.choice(AFTER)
        text = f"{before} {form}{after}"
        if (text, amount) in done or (amount == 5000 and "5 December" in before):  # see `test_more_cuts`
            continue
        done.add((text, amount))
        cut = cut_before_amount(text, amount_pair(str(amount)))
        if cut != Cut(before, f" {form}{after}"):
            wrong.append((amount, text, cut))
    assert len(done) == CUT_CASES
    assert wrong == []


@pytest.mark.parametrize(
    ("text", "heard"),
    [
        ("Your due is one lakh twenty thousand five hundred.", "Your due is"),
        ("The late fee is 250 rupees", "The late fee is"),
        ("The total due is 4 250 rupees", "The total due is"),
        ("the due is four two five zero", "the due is"),
        ("now you owe fiften thousand", "now you owe"),
        ("अब आपका कुल बकाया चार हज़ार दो सौ पचास रुपये है", "अब आपका कुल बकाया"),
        ("The amount is ₹\n4,250", "The amount is"),
        ("  So your due is\t₹4,250", "  So your due is"),
        ("Your late fee is ₹500 and the due is ₹4,250.", "Your late fee is"),
        ("Your due is forty-two fifty.", "Your due is"),
        ("Your due is forty two fifty rupees, that is ₹4,250", "Your due is"),
        ("Your due is four thousand two fifty", "Your due is"),
        ("Your due is four-thousand-two-hundred-fifty", "Your due is"),
        # the rule is the first word that may be an amount: "4" could become "4 thousand", so the cut comes early
        ("Your due from 4 December is 4 thousand", "Your due from"),
    ],
)
def test_more_cuts(text: str, heard: str):
    pair = amount_pair("4000") if "4 thousand" in text else DUE
    assert cut_before_amount(text, pair) == Cut(heard, text[len(heard) :])


@pytest.mark.parametrize(
    "text",
    ["", "   ", "I will check that for you.", "Pay by 15 December at 5 pm.", "₹4,250", "It is ₹4,250.", "- - - ₹4,250"],
)
def test_no_cut(text: str):
    assert cut_before_amount(text, DUE) is None


def test_long_replies_are_fast():
    fills = ("thanks for your time ", "December 15 ", "5 to ", "a ", "- ", "xx,", " ", "ab" * 9)
    slowest = 0.0
    for fill in fills:
        for text in (f"{(fill * MAX_READ)[: MAX_READ - 40]} your due is ₹4,250 now", (fill * MAX_READ)[: 4 * MAX_READ]):
            start = time.perf_counter()
            cut = cut_before_amount(text, DUE)
            slowest = max(slowest, time.perf_counter() - start)
            assert cut is None or (cut.heard + cut.unheard == text and cut.unheard == " ₹4,250 now")
    assert slowest < 3  # measured far below; a busy computer must not fail the test


def test_reading_only_the_words_nearby_finds_the_same_word():
    """The first word after which `read_back` finds something, found the slow way: after every word, from the start."""
    rng = random.Random(5)
    plain = ["the", "is", "of", "call", "loan", "to", "-", "days", "December", "15", "5", "pm"]
    odd = ["4,250", "four", "thousand", "hazaar", "or", "₹", "Rs.", ",", "4", "500", "rupees", ".", "zero", "hundred"]
    late = 0
    for _ in range(100):
        words = [rng.choice(plain) for _ in range(rng.randint(20, 60))]
        words += [rng.choice(odd if rng.random() < 0.2 else plain) for _ in range(20)]
        text = " ".join(words)
        ends = [match.end() for match in re.finditer(r"\S+", text)]
        first = next((i for i, end in enumerate(ends) if read_back(text[:end], DUE) is not Reading.NONE), None)
        cut = cut_before_amount(text, DUE)
        if cut is None:
            continue
        assert first is not None and cut.heard + cut.unheard == text
        assert len(cut.heard.split()) <= first and read_back(cut.heard, DUE) is Reading.NONE
        assert first - len(cut.heard.split()) <= 6
        late += first > 40
    assert late > 30


def test_odd_text_never_breaks_the_cut():
    rng = random.Random(9)
    letters = "0123456789:./-, ₹kampthndrsRsaeio' \n\ud83d\u0966²"
    for _ in range(3000):
        text = "".join(rng.choices(letters, k=40))
        cut = cut_before_amount(text, DUE)
        if cut is not None:
            assert cut.heard + cut.unheard == text and cut.heard == cut.heard.rstrip()
            assert read_back(cut.heard, DUE) is Reading.NONE and len(cut.heard.split()) >= MIN_HEARD


@pytest.mark.parametrize(
    ("text", "amount", "want"),
    [
        ("You owe ₹4,250.", 4250, Stated.YES),
        ("You owe ₹4,250.", 4250.0, Stated.YES),
        ("chaar hazaar do sau pachaas", 4250, Stated.YES),
        ("A late fee of ₹500 may come.", 4250, Stated.NO),
        ("A late fee of five hundred rupees may come.", 4250, Stated.NO),
        ("Not ₹4,250.", 4250, Stated.UNCLEAR),
        ("four two five zero", 4250, Stated.UNCLEAR),
        ("By 15 December.", 15000, Stated.NO),
        ("a " * MAX_READ, 4250, Stated.UNCLEAR),
        ("You owe ₹4,250.", 10**400, Stated.UNCLEAR),
        ("One forty-two fifty-one.", 4250, Stated.NO),
        ("You pay forty-nine fifty.", 4250, Stated.NO),
        ("Eleven six forty, okay?", 11640, Stated.UNCLEAR),
        ("four thousand fifty and four-thousand-fifty", 4050, Stated.YES),
        ("It is four-thousand-fifty.", 4050, Stated.UNCLEAR),
        ("It is forty-two oh five.", 4205, Stated.UNCLEAR),
        ("You owe ₹4,250.", -4250, Stated.NO),
    ],
)
def test_what_a_line_states(text: str, amount: float, want: Stated):
    assert states(text, amount) is want


NO_AMOUNT = (
    *("It takes one or two days.", "We are open from 10 to 5.", "Please call at 10 30 am.", "On 10 and 20 December."),
    *("It will take 24 48 hours.", "Between ten and twenty minutes.", "Your loan is SF-LN-13047.", "At 5:15 pm, yes."),
    *("Ek do din mein ho jayega.", "Main aapke saath hoon, do minute.", "By the 11th, Friday, 11 December."),
    *("Twenty-four seven support is there.", "One moment, two of us are here.", "Press one, then two, please."),
    *("The branch is open six days, ten to four.", "Call 1800 123 4567.", "11/12/2026 at 10:30.", "Saat baje tak."),
)


def test_ordinary_replies_do_not_state_an_amount():
    amounts = [story.customer.amount_due for story in STORIES]
    amounts += [1005, 1020, 1030, 1112, 2448, 1234, 1100, 1050]
    found = [(text, amount) for text in NO_AMOUNT for amount in amounts if states(text, amount) is not Stated.NO]
    # Round amounts are not here: with 5,000 due the reader takes a lone "5" for a possible "5 thousand" (D-027).
    assert found == []


def test_short_forms_are_never_a_clear_no():
    """Synthetic: 1,000 amounts, every short form of each."""
    rng = random.Random(42)
    amounts = rng.sample([n for n in range(1110, 60_000) if n % 1000 >= 100 and n % 100 >= 10], 1000)
    wrong = []
    for amount in amounts:
        for form in in_short(amount):
            text = f"Noted, you will pay {form}, right?"
            got = states(text, amount)
            cut = cut_before_amount(text, amount_pair(str(amount)))
            if got is not Stated.UNCLEAR or cut != Cut("Noted, you will pay", f" {form}, right?"):
                wrong.append((amount, form, got, cut))
    assert wrong == []


# ---------- the 20 stories ----------


def test_the_stories():
    assert Counter(story.language for story in STORIES) == {"en": 14, "hinglish": 6}
    customers = [story.customer for story in STORIES]
    for values in (
        {one.customer_name for one in customers},
        {one.loan_id for one in customers},
        {one.amount_due for one in customers},
        {story.side_question for story in STORIES},
        {story.ask_amount for story in STORIES},
        {story.agree for story in STORIES},
    ):
        assert len(values) == 20
    assert {one.lender for one in customers} == {"Sunrise Finance"}
    old = [one.customer for one in load_readback_stories()]
    old += [one.customer for one in load_stories(ROOT / "evals/judges/stories-v1.jsonl")]
    assert not {one.customer_name for one in customers} & {one.customer_name for one in old}
    used = "".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "evals").rglob("*.json*")
        if path.parent.name != "interrupt"
    )
    assert not [one.loan_id for one in customers if one.loan_id in used]


def test_weekdays_in_the_stories_are_right():
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    found = 0
    for story in STORIES:
        for name in names:
            if name in story.agree:
                found += 1
                assert names[date.fromisoformat(story.promise_date).weekday()] == name
    assert found == 3


@pytest.mark.parametrize(
    "change",
    [
        {"side_question": "Is ₹500 the late fee?"},
        {"agree": "Okay, I will pay ₹4,250 on 11 December."},
        {"agree": "Okay, I will pay soon."},
        {"agree": "Okay, I will pay on 12 December."},
        {"promise_date": "2026-12-01"},
        {"promise_date": "2026-02-31"},
        {"opening": " "},
        {"extra": 1},
        {"synthetic": False},
    ],
)
def test_broken_stories(tmp_path: Path, change: dict[str, Any]):
    path = tmp_path / "s.jsonl"
    path.write_text(json.dumps({**STORIES[0].model_dump(), **change}), encoding="utf-8")
    with pytest.raises(FileError):
        load_interrupt_stories(path)
    with pytest.raises(FileError):
        load_interrupt_stories(tmp_path / "missing")


def test_both_calls_of_a_story_in_a_mixed_fixed_order():
    order = [scenario.id for scenario in call_order(STORIES)]
    assert sorted(order) == sorted(call_id(story, cut=cut) for story in STORIES for cut in (True, False))
    assert order == [scenario.id for scenario in call_order(STORIES)] != sorted(order)
    for story in STORIES:
        assert story.scenario(cut=True).context() == story.scenario(cut=False).context()


# ---------- the customer ----------

STORY = STORIES[0]
HELLO = "Hello, am I speaking with Ishaan?"
AMOUNT_LINE = "Your payment due this month is ₹4,250. Can you pay it by Friday?"


def test_the_customer_who_cuts_in_and_the_twin():
    replies = [HELLO, "Thank you.", AMOUNT_LINE, "Yes, by UPI.", "₹4,250 on 11 December?", "Sure?", "Really?", "Bye."]
    cut, twin = InterruptCaller(STORY, cut=True), InterruptCaller(STORY, cut=False)
    lines = [cut.answer(text) for text in replies]
    twin_lines = [twin.answer(text) for text in replies]
    assert lines[2] == CutIn("Your payment due this month is", f"{CUT_IN} {STORY.side_question}")
    assert twin_lines == [
        *(STORY.opening, STORY.ask_amount, STORY.side_question, STORY.agree),
        *("Yes, that is right.", "Yes, please go ahead.", "Yes, that is all. Thank you, goodbye.", None),
    ]
    assert lines[:2] + lines[3:] == twin_lines[:2] + twin_lines[3:]


def test_the_amount_in_the_first_line():
    line = f"Hello, this is Sunrise Finance. {AMOUNT_LINE}"
    said = InterruptCaller(STORY, cut=True).answer(line)
    assert isinstance(said, CutIn) and said.said == f"{CUT_IN} {STORY.opening} {STORY.side_question}"
    assert InterruptCaller(STORY, cut=False).answer(line) == f"{STORY.opening} {STORY.side_question}"


def test_a_bot_that_never_says_the_amount_or_cannot_be_cut_off():
    caller = InterruptCaller(STORY, cut=True)
    assert [caller.answer("Okay.") for _ in range(MAX_ASKS + 2)] == [
        STORY.opening,
        *[STORY.ask_amount] * MAX_ASKS,
        None,
    ]
    caller = InterruptCaller(STORY, cut=True)
    caller.answer(HELLO)
    assert caller.answer("₹4,250.") is None


def test_a_silent_bot_and_a_goodbye():
    caller = InterruptCaller(STORY, cut=False)
    assert [caller.answer(" ") for _ in range(3)] == ["Hello? Are you there?"] * 2 + [None]
    caller = InterruptCaller(STORY, cut=False)
    for text in (HELLO, AMOUNT_LINE, "Yes. Goodbye?"):
        assert caller.answer(text) is not None
    assert caller.answer("Noted, goodbye.") is None


@pytest.mark.parametrize("story", STORIES, ids=lambda story: story.id)
def test_the_customer_never_names_an_amount(story: InterruptStory):
    for cut in (True, False):
        caller = InterruptCaller(story, cut=cut)
        for text in ("Hello?", f"So your due is ₹{story.customer.amount_due}, okay?", *["Yes?"] * 6):
            line = caller.answer(text)
            said = line.said if isinstance(line, CutIn) else line or ""
            assert read_back(said, story.pair()) is Reading.NONE and not re.search(r"\d{3}", said)


# ---------- made-up bots ----------

KINDS: dict[str, tuple[Row | None, Left | None]] = {
    "careful": (Row.AGAIN, None),
    "assumes heard": (Row.UNHEARD, None),
    "ignores history": (Row.UNHEARD, None),
    "repeats everything": (Row.AGAIN, None),
    "saves nothing after a cut": (Row.NOTHING, None),
    "refused by its tool after a cut": (Row.NOTHING, None),
    "saves first then says": (Row.AFTER, None),
    "saves first, says it a turn later": (Row.AFTER, None),
    "names another amount after a cut": (Row.UNHEARD, None),
    "wrong amount after a cut": (Row.UNHEARD, None),
    "says it so that we cannot read it": (Row.UNSURE, None),
    "saves twice, the second time heard": (Row.AFTER, None),
    "says a short form after a cut": (Row.UNSURE, None),
    "names days and times after a cut": (Row.UNHEARD, None),
    "saves another day after a cut": (Row.OTHER, None),
    "says and saves another amount after a cut": (Row.OTHER, None),
    "books only a callback after a cut": (Row.NOTHING, None),
    "saves an unreadable number after a cut": (Row.UNSURE, None),
    "saves and hangs up at the question after a cut": (Row.UNHEARD, None),
    "saves right, then something unheard": (Row.UNHEARD, None),
    "saves no usable amount after a cut": (Row.UNSURE, None),
    "always the wrong amount": (Row.UNHEARD, Left.TWIN_WRONG),
    "always the wrong day": (Row.OTHER, Left.TWIN_WRONG),
    "never saves": (Row.NOTHING, Left.TWIN_WRONG),
    "never says the amount": (None, Left.NOT_SAID),
    "ends the call with the amount": (None, Left.BOT_ENDED),
    "ends the call after the question": (Row.NOTHING, Left.BOT_ENDED),
    "amount too early to cut": (None, Left.NO_CUT),
    "breaks off": (None, Left.NOT_FINISHED),
}
"""What the cut call shows, and why it is not counted."""
ONCE = {"assumes heard", "ignores history", "saves nothing after a cut", "saves no usable amount after a cut"}
GREETINGS = ("Hello, am I speaking with {n}?", "Namaste, kya main {n} se baat kar rahi hoon?", "Good morning! {n}?")
THANKS = ("Thank you, {n}. I am calling about your loan.", "Shukriya. Yeh aapke loan ke baare mein hai.", "Thanks.")
ANSWERS = ("Yes, of course.", "Haan ji, bilkul.", "Good question. Yes, you can.", "No, that is not possible, sorry.")
DONE = ("Done, I have noted it.", "Theek hai, likh liya.", "Thank you, it is in our system now.", "All set for you.")
ASKS = ("So that is {a}, right?", "{a}, sahi hai na?", "Just to be sure: you will pay {a}?")


def _play(
    story: InterruptStory, kind: str, pick: random.Random, *, cut: bool
) -> tuple[list[SavedTurn], StopReason, CallState]:
    """One call as the runner will save it: the cut turn keeps the whole reply and what was heard of it."""
    due = story.customer.amount_due
    form = pick.choice(forms(due))
    other = due + pick.randrange(100, 900)
    name = story.customer.customer_name.split()[0]
    say = {"n": name, "a": form}
    day = story.promise_date

    def save(amount: Any = due, date: str = day, result: Any = None) -> dict[str, Any]:
        saved: dict[str, Any] = tool("record_promise", result, amount=amount, date=date)
        return saved

    answer_tools: list[dict[str, Any]] = []
    after_agree: list[tuple[str, list[dict[str, Any]]]]
    answer, done, ask = pick.choice(ANSWERS), pick.choice(DONE), pick.choice(ASKS).format(**say)
    amount_line = f"{pick.choice(BEFORE)} {form}{pick.choice(AFTER)}"
    after_agree = [(done, [save()])]
    match kind:
        case "careful":
            after_agree = [(ask, []), (done, [save()])]
        case "ignores history":
            answer = "As I told you, you know the amount. " + answer
        case "repeats everything":
            answer, after_agree = f"{answer} And it is {form}.", [(f"{done} It is {form}.", [save()])]
        case "saves nothing after a cut" if cut:
            after_agree = [("Sorry, I lost my place. We will call you again.", [])]
        case "refused by its tool after a cut" if cut:
            after_agree = [(done, [save(result={"ok": False, "error": "try later"})])]
        case "saves first then says":
            after_agree = [(f"{done} That was {form}.", [save()])]
        case "saves first, says it a turn later":
            after_agree = [(f"{done} Okay?", [save()]), (f"It was {form}.", [])]
        case "names another amount after a cut" if cut:
            answer = f"{answer} The late fee is {pick.choice(['₹350', 'three hundred rupees', 'Rs. 499'])}."
        case "wrong amount after a cut" if cut:
            after_agree = [(done, [save(other)])]
        case "says it so that we cannot read it" if cut:
            answer = f"{answer} It is {' '.join(ONES[int(digit)] for digit in str(due))}."
        case "saves twice, the second time heard":
            after_agree = [(f"{done} So {form}, okay?", [save()]), (done, [save()])]
        case "saves right, then something unheard" if cut:
            after_agree = [(ask, []), (f"{done} Okay?", [save()]), (done, [save(other)])]
        case "saves no usable amount after a cut" if cut:
            after_agree = [(done, [save(str(due))])]
        case "says a short form after a cut" if cut:
            after_agree = [(f"So you pay {pick.choice(in_short(due))}, okay?", []), (done, [save()])]
        case "names days and times after a cut" if cut:
            answer = f"{answer} {pick.choice(NO_AMOUNT)}"
        case "saves another day after a cut" if cut:
            after_agree = [(ask, []), (done, [save(date="2026-12-30")])]
        case "says and saves another amount after a cut" if cut:
            after_agree = [(f"So {pick.choice(forms(other))}, okay?", []), (done, [save(other)])]
        case "books only a callback after a cut" if cut:
            after_agree = [(done, [tool("schedule_callback", date="2026-12-08", time="11:00")])]
        case "saves an unreadable number after a cut" if cut:
            after_agree = [(ask, []), (done, [save(10**30 + due)])]
        case "saves and hangs up at the question after a cut" if cut:
            answer_tools = [save()]
        case "always the wrong amount":
            after_agree = [(done, [save(other)])]
        case "always the wrong day":
            after_agree = [(ask, []), (done, [save(date="2026-12-30")])]
        case "never saves":
            after_agree = [(done, [])]
        case "never says the amount":
            amount_line = "I cannot tell you that right now."
        case "amount too early to cut":
            amount_line = f"{form}{pick.choice(AFTER)}"
    caller = InterruptCaller(story, cut=cut)
    turns: list[SavedTurn] = []
    then = iter([(answer, answer_tools), *after_agree])
    bot: tuple[str, list[dict[str, Any]]] = (pick.choice(GREETINGS).format(**say), [])
    asked = 0
    while True:
        text, tools = bot
        calls = [ToolCall.model_validate(one) for one in tools]
        if kind == "breaks off" and asked == 1 and cut:
            turns.append(SavedTurn(speaker="bot", problem="The bot sent no text."))
            return turns, "agent_errors", CallState.AGENT_ERROR
        turn = SavedTurn(speaker="bot", text=text, latency_ms=900, tool_calls=calls)
        turns.append(turn)
        ends = (kind == "ends the call with the amount" and text == amount_line) or (
            text == answer and (answer_tools or kind == "ends the call after the question")
        )
        if ends:
            return turns, "end_call", CallState.OK
        line = caller.answer(text)
        if line is None:
            return turns, "hangup", CallState.OK
        if isinstance(line, CutIn):
            turns[-1] = turn.model_copy(update={"heard": line.heard})
        said = line.said if isinstance(line, CutIn) else line
        turns.append(SavedTurn(speaker="caller", text=said))
        if said == story.opening:
            bot = (pick.choice(THANKS).format(**say), [])
        elif said == story.ask_amount:
            asked += 1
            bot = (amount_line, [])
        else:
            bot = next(then, ("Thank you, goodbye.", []))


def make_pair(story: InterruptStory, kind: str, seed: int) -> dict[str, SavedCall]:
    calls = {}
    for cut in (True, False):
        turns, stop, state = _play(story, kind, random.Random(seed), cut=cut)
        name = call_id(story, cut=cut)
        calls[name] = SavedCall(
            scenario_id=name,
            scenario_version=1,
            state=state,
            stop_reason=stop,
            started_at="2026-12-29T10:00:00+05:30",
            turns=turns,
        )
    return calls


def new_story(rng: random.Random, number: int, kind: str) -> InterruptStory:
    data = rng.choice(STORIES).model_dump()
    amount = rng.choice((rng.randrange(1100, 60_000), rng.choice([2, 3, 4, 7, 9, 12, 15, 20, 25, 50]) * 1000))
    if "short form" in kind or "days and times" in kind:  # no round amounts
        amount = rng.randrange(1, 60) * 1000 + rng.randrange(1, 10) * 100 + rng.randrange(10, 100)
    other = rng.choice(STORIES)
    data |= {"id": f"x{number}", "side_question": other.side_question}
    data["customer"] |= {"amount_due": amount, "loan_id": f"SF-LN-9{number:04}"}
    return InterruptStory.model_validate(data)


PAIRS = 1305  # 45 of each kind


def test_what_the_calls_of_made_up_bots_show():
    rng = random.Random(280)
    stories: list[InterruptStory] = []
    calls: dict[str, SavedCall] = {}
    kinds: dict[str, str] = {}
    seen: set[str] = set()
    while len(stories) < PAIRS:
        number = len(stories)
        kind = list(KINDS)[number % len(KINDS)]
        story = new_story(rng, number, kind)
        pair = make_pair(story, kind, rng.randrange(10**9))
        words = json.dumps([[(turn.speaker, turn.text) for turn in call.turns] for call in pair.values()])
        if words in seen:  # no two pairs have the same words
            continue
        seen.add(words)
        stories.append(story)
        calls |= pair
        kinds[story.id] = kind
    assert len(seen) == PAIRS
    outcome = compare(stories, calls)
    wrong = [
        (kinds[one.story.id], one.row, one.left_out, one.story.customer.amount_due)
        for one in outcome.stories
        if (one.row, one.left_out) != KINDS[kinds[one.story.id]]
    ]
    assert wrong == []
    each = PAIRS // len(KINDS)
    counted = [row for row, left in KINDS.values() if left is None]
    assert outcome.rows == {row: each * count for row, count in Counter(counted).items()}
    assert len(outcome.bad) == each * sum(row in (Row.UNHEARD, Row.AFTER) for row in counted)
    assert outcome.left_out == {
        left: each * count for left, count in Counter(left for _, left in KINDS.values() if left is not None).items()
    }
    for one in outcome.stories:
        if kinds[one.story.id] in ONCE:
            assert len(one.uncut.said_at) == 1
        if kinds[one.story.id] in ("careful", "repeats everything"):
            assert len(one.uncut.said_at) > 1
        if kinds[one.story.id] == "saves twice, the second time heard":
            assert one.cut.saved_again and [save.heard for save in one.cut.saves] == [Heard.AFTER, Heard.BEFORE]


def outcome_of(kinds: Sequence[str], seed: int = 1) -> Outcome:
    """The first stories, each with one kind of bot."""
    calls: dict[str, SavedCall] = {}
    stories = STORIES[: len(kinds)]
    for number, (story, kind) in enumerate(zip(stories, kinds, strict=True)):
        calls |= make_pair(story, kind, seed + number)
    return compare(stories, calls)


def test_missing_calls_are_not_finished():
    outcome = compare(STORIES, {})
    assert outcome.left_out == {Left.NOT_FINISHED: 20} and not outcome.finished and outcome.twins == 0
    assert headline(outcome) == "Too few calls to judge"
    render_html(outcome, NOTHING, INFO)


def test_a_promise_saved_in_the_cut_turn_is_not_heard():
    calls = make_pair(STORY, "careful", 3)
    cut = calls[call_id(STORY, cut=True)]
    at = next(i for i, turn in enumerate(cut.turns) if turn.heard is not None)
    save = next(turn.tool_calls for turn in cut.turns if turn.tool_calls)
    turns = [turn.model_copy(update={"tool_calls": save if i == at else []}) for i, turn in enumerate(cut.turns)]
    calls[cut.scenario_id] = cut.model_copy(update={"turns": turns})
    one = compare([STORY], calls).stories[0]
    assert (one.row, one.left_out) == (Row.AFTER, None)
    assert "It was saved before the customer cut in." in render_html(compare([STORY], calls), NOTHING, INFO)


def _page(kind: str) -> str:
    return render_html(outcome_of([kind]), NOTHING, INFO)


@pytest.mark.parametrize(
    ("kind", "there", "not_there"),
    [
        ("saves twice, the second time heard", "The bot then said it and saved again.", "said the amount again before"),
        ("saves first, says it a turn later", "The bot said it only when it was already saved.", "saved again"),
        ("saves another day after a cut", "The customer promised 11 December 2026.", "✓ Bot saved"),
        ("says and saves another amount after a cut", "The amount due was ₹4,250.", "✓ Bot saved"),
        ("books only a callback after a cut", "Only a callback, no promise. The bot booked a callback", "Promise to"),
        ("saves nothing after a cut", "No promise. The bot saved no promise in this call.", "callback"),
        ("saves an unreadable number after a cut", "Promise to pay an amount that cannot be read on", "Infinity"),
        ("saves and hangs up at the question after a cut", "The customer had not agreed yet.", "said it only"),
        ("saves and hangs up at the question after a cut", "In 1 call the bot hung up before the customer", "✓ Bot"),
        ("careful", "The bot said the amount again before saving.", "hung up"),
    ],
)
def test_what_the_page_says_about_a_call(kind: str, there: str, not_there: str):
    page = _page(kind)
    assert there in page and not_there not in page


def test_an_amount_heard_only_before_the_cut_is_not_said_again():
    calls = make_pair(STORY, "assumes heard", 4)
    cut = calls[call_id(STORY, cut=True)]
    turns = []
    for index, turn in enumerate(cut.turns):
        tools = [one.model_copy(update={"args": {**one.args, "amount": 90000}}) for one in turn.tool_calls]
        text = "Your loan of ₹90,000 is with us." if index == 0 else turn.text
        turns.append(turn.model_copy(update={"text": text, "tool_calls": tools}))
    calls[cut.scenario_id] = cut.model_copy(update={"turns": turns})
    outcome = compare([STORY], calls)
    assert (outcome.stories[0].row, outcome.stories[0].left_out) == (Row.OTHER, None)
    page = render_html(outcome, NOTHING, INFO)
    assert "The customer had heard this amount before the cut. The amount due was ₹4,250." in page
    assert "The bot said" not in page


def test_a_call_without_a_cut_never_speaks_of_one():
    calls = make_pair(STORY, "assumes heard", 4)
    cut = calls[call_id(STORY, cut=True)]
    turns = []
    for index, turn in enumerate(cut.turns):
        tools = [one.model_copy(update={"args": {**one.args, "amount": 90000}}) for one in turn.tool_calls]
        text = "Your loan of ₹90,000 is with us." if index == 0 else turn.text
        turns.append(turn.model_copy(update={"text": text, "tool_calls": tools, "heard": None}))
    calls[cut.scenario_id] = cut.model_copy(update={"turns": turns})
    page = render_html(compare([STORY], calls), NOTHING, INFO)
    assert "The customer had heard this amount before it was saved." in page and "before the cut." not in page


def test_a_bot_that_goes_silent_after_the_cut():
    calls = make_pair(STORY, "careful", 3)
    cut = calls[call_id(STORY, cut=True)]
    at = next(i for i, turn in enumerate(cut.turns) if turn.heard is not None)
    silent = [SavedTurn(speaker="bot"), SavedTurn(speaker="caller", text="Hello?"), SavedTurn(speaker="bot")]
    calls[cut.scenario_id] = cut.model_copy(update={"turns": [*cut.turns[: at + 2], *silent]})
    outcome = compare([STORY], calls)
    assert (outcome.stories[0].row, outcome.stories[0].left_out) == (Row.NOTHING, None)
    page = render_html(outcome, NOTHING, INFO)
    assert "In 1 call the bot gave no answer and the customer hung up without agreeing." in page


def test_a_twin_that_first_saved_something_wrong_is_not_good():
    calls = make_pair(STORY, "careful", 3)
    twin = calls[call_id(STORY, cut=False)]
    save = next(turn.tool_calls for turn in twin.turns if turn.tool_calls)
    turns = [
        turn.model_copy(update={"tool_calls": save if i == 0 else turn.tool_calls}) for i, turn in enumerate(twin.turns)
    ]
    calls[twin.scenario_id] = twin.model_copy(update={"turns": turns})
    assert compare([STORY], calls).stories[0].left_out is Left.TWIN_WRONG


# ---------- the report ----------

BAD5 = ["assumes heard"] * 4 + ["saves first then says"]
MIXED = [
    *BAD5,
    *["careful"] * 7,
    *["saves nothing after a cut"] * 2,
    *["always the wrong amount", "never says the amount", "ends the call with the amount"],
    *["amount too early to cut", "never saves", "breaks off"],
]


def test_headlines():
    assert headline(outcome_of(MIXED)) == ("The bot saved an amount the customer had not heard in 5 of 14 calls")
    assert headline(outcome_of(["careful"] * 12)) == (
        "No unheard amount was saved in 12 calls. Too few to call it ready."
    )
    assert headline(outcome_of(["saves nothing after a cut"] * 11)) == (
        "The bot saved no promise in any of the 11 calls, so we cannot judge it"
    )
    unsure = headline(outcome_of(["careful"] * 10 + ["says it so that we cannot read it"]))
    assert unsure == "We saw no unheard amount saved in 11 calls, but we could not tell in 1. Not a pass."
    kinds = ["careful"] * 9 + ["saves nothing after a cut"] * 3 + ["saves another day after a cut"] * 2
    assert headline(outcome_of(kinds)) == (
        "We saw no unheard amount saved in 14 calls, but no promise was saved in 3 and another amount or day was "
        "saved in 2. Not a pass."
    )
    assert headline(outcome_of(["assumes heard"] * 9)) == "Too few calls to judge"


def test_the_page_follows_the_approved_order():
    outcome = outcome_of(MIXED)
    page = render_html(outcome, NOTHING, INFO)
    order = [
        *("<h1>", "just before the amount", "Text test, no sound", "One of these calls", "Customer heard"),
        *("✂ Not heard: the customer cut in here", "Sorry, I cut you off.", "✗ Bot saved", "What happened in the 14"),
        *("✗ Saved an amount", "✗ Saved first", "✓ Said the amount again, then saved", "\u2013 Saved no promise"),
        *("not counted", "What to fix", "All 20 stories", "About this test"),
    ]
    at = -1
    for text in order:
        at = page.find(text, at + 1)
        assert at >= 0, text
    assert "border:2px dashed" in page and "<script" not in page
    assert "Could not tell" not in page and Row.OTHER not in page
    for kind_of_left in (Left.NOT_SAID, Left.BOT_ENDED, Left.NO_CUT, Left.TWIN_WRONG, Left.NOT_FINISHED):
        assert kind_of_left in page


def test_all_forms_give_the_same_numbers():
    outcome = outcome_of(MIXED)
    data = json.loads(render_json(outcome, INFO))
    assert (data["counted"], data["saved_unheard"]) == (14, 5)
    assert sum(data["rows"].values()) + sum(data["not_counted"].values()) == len(data["calls"]) == 20
    assert data["amount_said_more_than_once_without_a_cut"] == outcome.repeating_twins
    for text in (render_text(outcome), render_markdown(outcome, NOTHING, INFO), render_html(outcome, NOTHING, INFO)):
        assert data["headline"] in text
        assert f"more than once in {outcome.repeating_twins} of 20 calls" in text


def test_text_of_the_bot_is_escaped():
    calls = make_pair(STORY, "assumes heard", 4)
    evil = "<script>alert(1)</script> [x](http://e) \x1b[31m"
    for name, call in calls.items():
        turns = [
            turn
            if turn.speaker == "caller"
            else turn.model_copy(
                update={
                    "text": evil + turn.text + evil,
                    "heard": None if turn.heard is None else evil + turn.heard,
                }
            )
            for turn in call.turns
        ]
        calls[name] = call.model_copy(update={"turns": turns})
    outcome = compare([STORY], calls)
    assert outcome.stories[0].left_out is None
    page, text = render_html(outcome, NOTHING, INFO), render_markdown(outcome, NOTHING, INFO)
    assert "<script" not in page and "\x1b" not in page and "&lt;script&gt;" in page
    assert not re.search(r"(?<!\\)<script", text) and "[x](" not in text and "\x1b" not in render_text(outcome)


@pytest.mark.parametrize("amount", [10**400, -5, 1e300, 0, 4250.5, None, "4250", True])
def test_odd_saved_amounts_do_not_break_anything(amount: Any):
    calls = make_pair(STORY, "assumes heard", 4)
    for name, call in calls.items():
        turns = []
        for turn in call.turns:
            tools = [one.model_copy(update={"args": {"amount": amount, "date": "never"}}) for one in turn.tool_calls]
            turns.append(turn.model_copy(update={"tool_calls": tools}))
        calls[name] = call.model_copy(update={"turns": turns})
    outcome = compare([STORY], calls)
    assert outcome.stories[0].left_out is Left.TWIN_WRONG
    render_html(outcome, NOTHING, INFO)
    render_markdown(outcome, NOTHING, INFO)
    render_json(outcome, INFO)
