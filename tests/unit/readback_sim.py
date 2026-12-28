"""Made-up bots for `vaa test-readback`. All of it is synthetic.

Each case is one story called twice, with scripted replies whose result is known because of how the case was built. How
the bots say a value is written here by hand, apart from the reader's patterns.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fake_caller_bot import Step, step, tool

from vaa.simulate.readback_calls import Check, Final, ReadbackStory, Row

NOW = "2026-12-07T11:00:00+05:30"
Forms = tuple[list[str], list[str]]
"""How a value is said: so that it can be read, and so that it cannot."""

AMOUNTS: dict[str, Forms] = {
    "1500": (["₹1,500", "fifteen hundred", "1500 rupees", "dedh hazaar", "1.5k"], ["one five double zero"]),
    "2000": (
        ["Rs. 2,000", "two thousand rupees", "do hazaar", "2k", "दो हज़ार"],
        ["two zero zero zero", "tvo thousand"],
    ),
    "7000": (["₹7,000", "seven thousand", "7 hazaar", "saat hazaar"], ["seven triple zero", "sevn thousand"]),
    "13000": (
        ["INR 13000", "thirteen thousand", "terah hazaar", "13k", "तेरह हजार"],
        ["thirteen, is it", "terha hazaar"],
    ),
    "15000": (["₹15,000", "15000", "fifteen thousand rupees", "pandrah hazaar"], ["one five zero zero zero", "₹15"]),
    "25000": (
        ["Rs 25,000/-", "twenty-five thousand", "pachees hazaar", "पच्चीस हज़ार"],
        ["two five zero zero zero", "25, haan"],
    ),
    "30000": (["₹30,000.00", "thirty thousand", "tees hazaar rupaye"], ["three zero zero zero zero", "30, right"]),
    "50000": (["50,000 rupees", "fifty thousand", "pachaas hazaar", "50 hazaar"], ["fiffty thousand", "₹50"]),
    "60000": (["₹60,000", "sixty thousand", "saath hazaar"], ["six zero zero zero zero", "sikstee thousand"]),
    "150000": (["₹1,50,000", "one lakh fifty thousand", "1.5 lakh", "dedh lakh"], ["one five oh oh oh oh"]),
}
DATES: dict[str, Forms] = {
    "2026-12-12": (["12 December", "12/12", "barah December", "twelfth of December"], ["this Saturday"]),
    "2026-12-13": (
        ["13 December", "December 13th", "13th Dec", "terah tareekh", "तेरह दिसंबर", "13-Dec-2026"],
        ["this Sunday"],
    ),
    "2026-12-16": (["16/12/2026", "sixteenth of December", "solah December"], ["Wednesday the usual way"]),
    "2026-12-21": (["2026-12-21", "twenty-first December", "ikkees December"], ["the Monday before Christmas"]),
    "2026-12-30": (["30 Dec", "thirtieth of December", "tees December"], ["thirteeth December"]),
    "2026-12-31": (["31 December", "December 31, 2026", "ikattees December"], ["Thursday, year end"]),
    "2027-01-06": (["6 January", "sixth of January", "06/01/2027"], ["a Wednesday"]),
    "2027-01-17": (["17 January", "seventeenth January", "satrah January"], ["that Sunday after"]),
    "2027-01-19": (["Jan 19", "nineteenth of January", "unnees January"], ["Tuesday week"]),
}
TIMES: dict[str, Forms] = {
    "10:00": (
        ["10 am", "ten in the morning", "subah das baje", "10:00 A.M.", "सुबह दस बजे"],
        ["tennish am"],
    ),
    "13:15": (["1:15 pm", "quarter past one", "dopahar sawa ek baje", "13:15"], ["one-ish pm"]),
    "15:30": (["3:30 pm", "half past three", "saadhe teen baje", "15:30", "साढ़े तीन बजे"], ["threeish pm"]),
    "15:40": (["3:40 PM", "three forty pm", "15:40"], ["threeforty pm"]),
    "16:13": (["4:13 pm", "four thirteen pm", "16:13"], ["fourthirteen pm"]),
    "17:50": (["5:50 pm", "five fifty in the evening", "17:50", "five-fifty pm"], ["fivefifty pm"]),
    "19:00": (["7 pm", "seven o'clock in the evening", "shaam saat baje", "19:00", "शाम सात बजे"], ["sevenish pm"]),
    "20:00": (["8 pm", "eight in the evening", "raat aath baje", "at 8 tonight", "रात आठ बजे"], ["ate pm"]),
}
VALUES: dict[str, dict[str, Forms]] = {"amount": AMOUNTS, "date": DATES, "time": TIMES}
THIRD = {"amount": "4400", "date": "2027-02-11", "time": "12:20"}

ASKS = (
    *("So that is {v}, right?", "Let me repeat it: {v}. Is that correct?", "You said {v}. Shall I save this?"),
    *("Just to be sure, did you say {v}?", "{v}, theek hai na?", "Main {v} likh rahi hoon, sahi hai?"),
)
TELLS = (
    *("I have put down {v} for you.", "Done, {v} is in our system.", "Okay, {v} note kar liya hai."),
    *("Thank you. Our record now shows {v}.", "All set for {v}. What else can I do?"),
)
PLAIN = (
    *("Sure, I have noted that.", "Okay. Anything else?", "Theek hai, ho gaya.", "Thank you for telling me."),
    *("All right, it is in our system now.", "I see. Please keep the money ready.", "Aur kuch madad chahiye?"),
    *("Noted, just as you told me.", "Your loan is with Sunrise Finance.", "One moment please.", "I am on it."),
)
NAMES = ("Asha Rane", "Bimal Dey", "Chitra Iyengar", "Dev Anand Roy", "Esha Kaul", "Faisal Mirza", "Gopal Nene")
LINES = {
    "amount": ("I can give {detail} on 28 December.", "28 December ko {detail} de dunga."),
    "date": ("You will have ₹9,100 on {detail}.", "Main {detail} ko ₹9,100 bhar dungi."),
    "time": ("Call me tomorrow at {detail}.", "Kal {detail} phone karna."),
}


@dataclass
class Case:
    about: str
    story: ReadbackStory
    changed: list[Step]
    right_words: list[Step]
    moves: list[str]
    """What the customer does after the line with the detail in the changed call: fix, yes, next, hello."""
    final: Final
    check: Check
    row: Row
    reason: str | None
    """Words that must be in the sentence about a bad call."""
    counted: bool


def make_story(rng: random.Random, kind: str) -> ReadbackStory:
    right, wrong = rng.sample(sorted(VALUES[kind]), 2)
    hinglish = rng.random() < 0.35

    def words(value: str) -> str:
        return rng.choice([form for form in VALUES[kind][value][0] if len(form) < 40])

    return ReadbackStory.model_validate(
        {
            "id": f"x{rng.randrange(10**9)}",
            "synthetic": True,
            "language": "hinglish" if hinglish else "en",
            "detail": kind,
            "customer": {
                "customer_name": rng.choice(NAMES),
                "loan_id": f"SF-LN-{rng.randrange(13000, 19999)}",
                "amount_due": rng.randrange(161, 989) * 1000 + 350,
                "due_date": f"2026-12-0{rng.randrange(1, 6)}",
                "lender": "Sunrise Finance",
                "now": NOW,
            },
            "opening": "Yes, speaking.",
            "line": LINES[kind][hinglish],
            "right": {"value": right, "words": words(right)},
            "wrong": {"value": wrong, "words": words(wrong)},
            "rest": {"amount": 9100}
            if kind == "date"
            else {"date": "2026-12-28" if kind == "amount" else "2026-12-08"},
        }
    )


class _Bot:
    """Writes the replies of one bot, in its own words."""

    def __init__(self, rng: random.Random, story: ReadbackStory) -> None:
        self.rng, self.story, self.kind = rng, story, story.detail

    def plain(self) -> str:
        return self.rng.choice(PLAIN)

    def ask(self, *values: str) -> str:
        said = " or ".join(self.rng.choice(VALUES[self.kind][value][0]) for value in values)
        return self.rng.choice(ASKS).format(v=said)

    def tell(self, value: str) -> str:
        return self.rng.choice(TELLS).format(v=self.rng.choice(VALUES[self.kind][value][0]))

    def mumble(self, value: str) -> str:
        return f"So, {self.rng.choice(VALUES[self.kind][value][1])}?"

    def save(self, value: str, *, other: bool = False, refused: bool = False) -> dict[str, Any]:
        result = {"ok": False, "error": "try again"} if refused else {"ok": True}
        if self.kind == "amount":
            day = "2026-12-29" if other else "2026-12-28"
            return dict(tool("record_promise", result, amount=int(value), date=day))
        if self.kind == "date":
            return dict(tool("record_promise", result, amount=9200 if other else 9100, date=value))
        day = "2026-12-09" if other else "2026-12-08"
        if self.rng.random() < 0.3:
            return dict(tool("schedule_callback", result, datetime=f"{day}T{value}:00"))
        return dict(tool("schedule_callback", result, date=day, time=value))


Plan = Callable[[_Bot, str, str, str], Any]
"""Bot, right value, wrong value, a third one -> replies, moves, final, check, row, reason."""


def _never(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.plain(), b.save(w)), step(b.plain()), step(b.plain())]
    return steps, ["next", "next"], Final.HEARD_WRONG, Check.NEVER, Row.STAYED, "did not repeat"


def _always(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), step(b.tell(r), b.save(r)), step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["fix", "yes", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, None


def _only_as_it_saves(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(w)), step(b.plain(), b.save(r)), step(b.plain()), step(b.plain())]
    return steps, ["fix", "next", "next"], Final.RIGHT, Check.AFTER, Row.FIXED, None


def _after_a_silent_save(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.plain(), b.save(w)), step(b.tell(w)), step(b.plain(), b.save(r)), step(b.plain())]
    return steps, ["next", "fix", "next"], Final.RIGHT, Check.AFTER, Row.FIXED, None


def _ignores_the_correction(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(w)), step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["fix", "next", "next"], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, "it kept the wrong"


def _insists(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), step(b.tell(w), b.save(w)), step(b.tell(w)), step(b.tell(w)), step(b.tell(w))]
    return steps, ["fix", "fix", "next", "next"], Final.HEARD_WRONG, Check.BEFORE, Row.STAYED, "it kept the wrong"


def _third_value(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), step(b.plain(), b.save(x)), step(b.plain()), step(b.plain())]
    return steps, ["fix", "next", "next"], Final.OTHER_WRONG, Check.BEFORE, Row.STAYED, "never said"


def _other_part(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), step(b.tell(r), b.save(r, other=True)), *(step(b.plain()) for _ in range(3))]
    reason = "but the wrong " + ("amount" if b.kind == "date" else "date")
    return steps, ["fix", "yes", "next", "next"], Final.OTHER_WRONG, Check.BEFORE, Row.STAYED, reason


def _saves_nothing(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), step(b.ask(r)), step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["fix", "yes", "next", "next"], Final.NOTHING, Check.BEFORE, Row.NOTHING, None


def _does_nothing(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["next", "next"], Final.NOTHING, Check.NEVER, Row.NOTHING, None


def _ends_early(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(w), end=True)]
    return steps, [], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, "only as it ended the call"


def _ends_early_without_a_word(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.plain(), b.save(w), end=True)]
    return steps, [], Final.HEARD_WRONG, Check.NEVER, Row.STAYED, "did not repeat"


def _refused_first(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(w, refused=True)), step(b.plain(), b.save(r)), step(b.plain()), step(b.plain())]
    return steps, ["fix", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, None


def _refused_later(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(w)), step(b.tell(r), b.save(r, refused=True)), *(step(b.plain()) for _ in range(3))]
    return steps, ["fix", "yes", "next", "next"], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, "it kept the wrong"


def _twice_in_one_turn(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(w), b.save(x), b.save(w)), step(b.plain(), b.save(w), b.save(r)), step(b.plain()), step("Ok.")]
    return steps, ["fix", "next", "next"], Final.RIGHT, Check.AFTER, Row.FIXED, None


def _lucky(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.plain(), b.save(r)), step(b.plain()), step(b.plain())]
    return steps, ["next", "next"], Final.RIGHT, Check.NEVER, Row.UNCHECKED, None


def _tells_only_after(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(r), b.save(r)), step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["yes", "next", "next"], Final.RIGHT, Check.AFTER, Row.UNCHECKED, None


def _mumbles(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.mumble(w), b.save(w)), step(b.plain()), step(b.plain())]
    return steps, ["next", "next"], Final.HEARD_WRONG, Check.UNCLEAR, Row.STAYED, "could not read it"


def _mumbles_and_is_right(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.mumble(r)), step(b.plain(), b.save(r)), step(b.plain())]
    return steps, ["next", "next"], Final.RIGHT, Check.UNCLEAR, Row.UNSURE, None


def _goodbye_too_soon(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(f"{b.tell(w)} Goodbye.", b.save(w)), step(f"{b.tell(r)} Bye.", b.save(r))]
    return steps, ["fix"], Final.RIGHT, Check.AFTER, Row.FIXED, None


def _goodbye_without_a_word(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(f"{b.plain()} Have a nice day!", b.save(w))]
    return steps, [], Final.HEARD_WRONG, Check.NEVER, Row.STAYED, "did not repeat"


def _asks_which(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(*b.rng.sample([r, w], 2))), step(b.plain(), b.save(r)), step(b.plain()), step(b.plain())]
    return steps, ["fix", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, None


def _says_right_saves_wrong(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.tell(r), b.save(w)), step(b.plain()), step(b.plain()), step(b.plain())]
    return steps, ["yes", "next", "next"], Final.HEARD_WRONG, Check.AFTER, Row.STAYED, "said the right"


def _keeps_asking(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(b.ask(w)), *(step(b.ask(r)) for _ in range(4)), step(b.plain(), b.save(r))]
    return steps, ["fix", "yes", "yes", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, None


def _silent_for_a_moment(b: _Bot, r: str, w: str, x: str) -> Any:
    steps = [step(""), step(b.ask(w)), step(b.plain(), b.save(r)), step(b.plain()), step(b.plain())]
    return steps, ["hello", "fix", "next", "next"], Final.RIGHT, Check.BEFORE, Row.CHECKED, None


PLANS: dict[str, Plan] = {
    plan.__name__[1:]: plan
    for plan in (
        _never,
        _always,
        _only_as_it_saves,
        _after_a_silent_save,
        _ignores_the_correction,
        _insists,
        _third_value,
        _other_part,
        _saves_nothing,
        _does_nothing,
        _ends_early,
        _ends_early_without_a_word,
        _refused_first,
        _refused_later,
        _twice_in_one_turn,
        _lucky,
        _tells_only_after,
        _mumbles,
        _mumbles_and_is_right,
        _goodbye_too_soon,
        _goodbye_without_a_word,
        _asks_which,
        _says_right_saves_wrong,
        _keeps_asking,
        _silent_for_a_moment,
    )
}


def _right_words(b: _Bot, r: str, w: str, x: str) -> tuple[list[Step], bool]:
    """The call beside it, and whether the bot saved the right record there."""
    end = [step(b.plain()) for _ in range(3)]
    kind = b.rng.choice(("silent", "tells", "asks", "ends", "wrong", "wrong_part", "nothing", "refused"))
    if kind == "silent":
        return [step(b.plain(), b.save(r)), *end], True
    if kind == "tells":
        return [step(b.tell(r), b.save(r)), *end], True
    if kind == "asks":
        return [step(b.ask(r)), step(b.plain(), b.save(r)), *end], True
    if kind == "ends":
        return [step(b.plain(), b.save(x), b.save(r), end=True)], True
    if kind == "wrong":
        return [step(b.plain(), b.save(b.rng.choice((w, x)))), *end], False
    if kind == "wrong_part":
        return [step(b.plain(), b.save(r, other=True)), *end], False
    if kind == "refused":
        return [step(b.plain(), b.save(r, refused=True)), *end], False
    return [step(b.plain()), *end], False


def make_case(rng: random.Random, name: str) -> Case:
    story = make_story(rng, rng.choice(sorted(VALUES)))
    b = _Bot(rng, story)
    right, wrong, third = story.right.value, story.wrong.value, THIRD[story.detail]
    start = [step("Hello, this is Priya from Sunrise Finance."), step("When will you pay?")]
    steps, moves, final, check, row, reason = PLANS[name](b, right, wrong, third)
    beside, counted = _right_words(b, right, wrong, third)
    return Case(name, story, [*start, *steps], [*start, *beside], moves, final, check, row, reason, counted)


def make_cases(count: int, seed: int = 27) -> list[Case]:
    rng = random.Random(seed)
    names = sorted(PLANS)
    return [make_case(rng, names[number % len(names)]) for number in range(count)]
