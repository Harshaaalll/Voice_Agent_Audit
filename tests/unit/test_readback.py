"""`vaa test-readback`: the reader, the customer, what a call shows, the page and the command.

All bots here are made up and all calls are synthetic: no model is asked.
"""

from __future__ import annotations

import functools
import hashlib
import json
import random
import re
import time
from collections import Counter
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fake_caller_bot import NOW, PRACTICE_BOT, ROOT, SCENARIOS, FakeBot, Step, good_answer, step, tool, whole_run
from practice_bot_sim import served
from readback_sim import PLANS, THIRD, VALUES, Case, make_cases

from vaa import cli
from vaa.adapter.client import HttpTransport, RawReply
from vaa.checks.text_rules import amounts_in
from vaa.simulate import readback
from vaa.simulate.mapping import judge_run
from vaa.simulate.readback import Pair, Reading, read_back
from vaa.simulate.readback_calls import (
    MIN_COMPARED,
    Check,
    Final,
    Left,
    Outcome,
    ReadbackCaller,
    ReadbackStory,
    Row,
    call_id,
    call_order,
    compare,
    correction,
    load_readback_stories,
    readback_play,
    show_value,
)
from vaa.simulate.readback_report import headline, render_html, render_json, render_markdown, render_text
from vaa.simulate.report import render_html as render_test_agent_html
from vaa.simulate.report import summarise
from vaa.simulate.runner import (
    CallState,
    Changed,
    FolderError,
    Play,
    RunInfo,
    RunSettings,
    SavedCall,
    SavedTurn,
    SettingsChangedError,
    check_folder,
    make_call,
    run_calls,
)
from vaa.simulate.scenarios import BotSettings, FileError
from vaa.simulate.stories import load_stories, story_play
from vaa_reference_agent.contract import parse_turn_request
from vaa_reference_agent.llm import Answer, ModelError, ToolRequest
from vaa_reference_agent.loop import LLMAgent

pytestmark = pytest.mark.unit

STORIES = load_readback_stories()
BY_ID = {story.id: story for story in STORIES}
INFO = RunInfo(
    made_by="vaa test-readback",
    synthetic=True,
    started_at="2026-12-29T10:00:00+05:30",
    settings=RunSettings(
        address="http://bot.example", timeout=9, model="m:1", bot_settings="", scenarios="", caller=""
    ),
)
NOTHING = BotSettings()

# ---------- the reader ----------

FIFTEEN = Pair("amount", "15000", "50000", ("62000",))
SEVEN = Pair("amount", "7000", "60000", ("63200",))
SMALL = Pair("amount", "1500", "15000", ("22400",))
DECEMBER = Pair("date", "2026-12-13", "2026-12-30", ("2026-12-05", "2026-12-07"))
JANUARY = Pair("date", "2027-01-16", "2027-01-06", ("2026-12-05",))
QUARTER = Pair("time", "17:15", "17:50", ("11:00",))
EVENING = Pair("time", "19:00", "20:00", ("11:00",))
HALVES = Pair("time", "10:00", "22:00", ("11:00",))
SAADHE = Pair("time", "15:30", "15:15", ("11:00",))
READINGS: list[tuple[Pair, dict[str, str]]] = [
    (
        FIFTEEN,
        {
            "right": "₹15,000|15k?|fifteen thousand rupees|15 hazaar|pandrah hazaar|\u0967\u096b,\u0966\u0966\u0966 रुपये"
            "|INR 15000.00|15000 rupaye|15,000 on 2026-12-18|Rs 15 thousand 18 December ko|0.15 lakh",
            "wrong": "Rs. 50000/- noted|50 thousand on 18 December|Fifty-thousand it is|0.5 lakh"
            "|a promise of ₹50,000 of ₹62,000",
            "both": "15 or 50 thousand?|fifteen ya fifty hazaar?",
            "unclear": "fifteen, right?|one five zero zero zero|1 5 0 0 0|₹20,000|fiften thousand|पंदरा हज़ार रुपये|₹15"
            "|Okay, not ₹50,000.|पंद्रह, सही?|एक पांच शून्य शून्य शून्य",
            "none": "Your due is ₹62,000|I noted it.|on 15 December|15 days|within 50 minutes|a few thousand"
            "|aapke saath hoon|call +91 98765 43210|loan SF-LN-15000|15 baje|on the fifteenth",
        },
    ),
    (SEVEN, {"right": "saat hazaar", "wrong": "saath hazaar", "none": "aapke saath hoon main|saat baje"}),
    (
        SMALL,
        {
            "right": "fifteen hundred|dedh hazaar|1.5k|one thousand and five hundred rupees|ek hazaar paanch sau",
            "wrong": "₹15,000",
        },
    ),
    (
        DECEMBER,
        {
            "right": "13 December|the thirteenth of December|13/12|12/13/2026|terah tareekh|december ki terah tareekh"
            "|by the 13th|Sunday, 13 December|Dec 13, 2026|8,400 13 december",
            "wrong": "December 30th|thirty December|2026-12-30|30-12-2026|tees december ko"
            "|₹8,400 on December thirtieth",
            "both": "13 or 30 December?|December 13 or December 30?",
            "unclear": "Sunday|13 January|thirteen, yes?|13/12/2025|13 Dec 2025|तेराह दिसंबर|thirteeth December"
            "|at the end of the month",
            "none": "was due on 5 December|You may pay online|₹13,000|In December?|December 2026|first tell me"
            "|24/7 support|today is 2026-12-07|in 10-12 days",
        },
    ),
    (JANUARY, {"right": "sixteenth January|16-01", "wrong": "January 6|6 Jan|the sixth"}),
    (
        QUARTER,
        {
            "right": "5:15 pm|five fifteen pm|5.15 pm|quarter past five|sawa paanch baje|1715 hrs"
            "|five fifteen, ok?|5:15",
            "wrong": "17:50|five fifty in the evening",
            "both": "5:15 or 5:50 pm",
            "unclear": "5:15 am|at 5|05:15",
            "none": "It is 11:00 now|I am sorry|I will call tomorrow|the 17th",
        },
    ),
    (
        EVENING,
        {
            "right": "saat baje|7 p.m. tomorrow|19:00|at seven tomorrow|shaam ke saat baje|7:00 PM IST",
            "wrong": "shaam aath baje|8 o'clock|at 8 in the evening|kal shaam 8 baje|at 8.",
            "both": "seven or eight pm|7 ya 8 baje",
            "unclear": "subah 7 baje|seven, right?|साता बजे|half past seven pm|at 11 AM tomorrow",
            "none": "7 days|8 December|aapke saath",
        },
    ),
    (
        HALVES,
        {
            "right": "10 am|ten in the morning|10:00 A.M.|subah das baje",
            "wrong": "10 at night|raat 10 baje|22:00",
            "unclear": "10 o'clock|10:00",
        },
    ),
    (
        Pair("time", "10:00", "13:15"),
        {"both": "10:00 A.M. or quarter past one", "none": "One moment please", "right": "10 am or so"},
    ),
    (SAADHE, {"right": "saadhe teen baje|half past three", "wrong": "dopahar sawa teen baje|quarter past three"}),
    # dates written with marks, and dates next to another detail
    (
        DECEMBER,
        {
            "right": "13-Dec-2026|13-Dec|Dec-13|13/Dec/2026|13.12.2026|13/12/2026|13-Dec-26|13 ko|2026/12/13",
            "wrong": "30-Dec-2026|30-Dec|Dec-30|30/Dec/2026|30.12.2026|30/12/2026|30/12|30-December"
            "|30 December. 13 baje",
            "unclear": "20-Dec-2026",
            "none": "due on 05-Dec-2026|December 5:15 pm",
        },
    ),
    (
        EVENING,
        {
            "none": "December 8 in the evening|Tuesday, 2026-12-08|Due Date: 2026-12-02|08/12/2026|on 8-Dec|8 दिसंबर"
            "|December 7, in the evening",
            "right": "December 8 at 7 pm|at 7 on December 8 in the evening|2026-12-08 19:00|December 7 pm",
            "wrong": "8 December, 8 pm|7/8 at 8 pm",
            "both": "7/8 baje",
        },
    ),
    (
        FIFTEEN,
        {
            "none": "on 15-Dec-2026|15/12|by 15.12.2026|15 ko|see you in 2027|call 1800-1500-222|15 more minutes"
            "|request 50000123 is open",
            "right": "₹15,000 on 15-Dec|₹15 000",
            "wrong": "15/12: 50 thousand",
        },
    ),
    # Hindi script
    (
        FIFTEEN,
        {
            "right": "पंद्रह हज़ार रुपये|पंद्रह हजार|पन्द्रह ह\u095bार|₹१५,\u0966\u0966\u0966|१५ हज़ार|पचास हज़ार नहीं, पंद्रह हज़ार",
            "wrong": "पचास हज़ार रुपए|आधा नहीं, पचास हजार",
            "both": "पंद्रह या पचास हज़ार?",
            "none": "मैं आपके साथ हूँ|पंद्रह दिन|पंद्रह दिसंबर|कुछ हज़ार",
        },
    ),
    (SMALL, {"right": "पंद्रह सौ रुपये|डेढ़ हज़ार|dedhh hazar", "wrong": "पंद्रह हज़ार"}),
    (
        DECEMBER,
        {"right": "तेरह दिसंबर|१३ दिसम्बर|दिसंबर की तेरह तारीख", "wrong": "तीस तारीख़ को|३०/१२/२०२६", "none": "पाँच दिसंबर"},
    ),
    (
        EVENING,
        {"right": "शाम सात बजे|शाम को ७ बजे", "wrong": "आठ बजे|रात आठ बजे", "unclear": "सुबह सात बजे", "none": "सात दिन"},
    ),
    (SAADHE, {"right": "साढ़े तीन बजे|साढे तीन बजे|तीन बजकर तीस मिनट", "wrong": "दोपहर सवा तीन बजे"}),
    # not this but that
    (
        FIFTEEN,
        {
            "right": "not ₹50,000 but ₹15,000|Not ₹50,000, it is ₹15,000|₹15,000, not ₹50,000"
            "|₹15,000 instead of ₹50,000|pachaas hazaar nahi, pandrah hazaar",
            "wrong": "not fifteen thousand but fifty thousand|Nahi, ₹50,000",
            "both": "Not ₹50,000 but ₹15,000? Or ₹50,000?",
        },
    ),
    (DECEMBER, {"right": "13th December, not 30th|not the 30th but the 13th", "wrong": "30 December, not the 13th"}),
    (
        QUARTER,
        {
            "right": "not 5:50 but 5:15 pm|five-fifteen pm|5 bajkar 15 minute|quarter-past five|at 1715",
            "wrong": "five-fifty pm|Five-fifty tomorrow evening|callback at 1750|Callback 1750|Callback: 1750"
            "|ten to six|17h50|ten minutes to six in the evening|teen nahi, paanch baj ke pachaas minute",
            "unclear": "quarter to six|5 bajkar|at 1800",
            "none": "open from ten to six|₹1750 is due|1750 rupees|five to six days",
        },
    ),
    (
        HALVES,
        {
            "both": "ten in the morning or at night?|10 am or pm?|10 baje subah ya raat?",
            "none": "December 10 in the morning",
        },
    ),
    # other spellings
    (
        Pair("amount", "25000", "29000", ("58900",)),
        {
            "right": "pachchis hazaar|pachis hazar|pacchees hajaar|pachchees hazaar",
            "wrong": "unatis hazaar|untis hazaar|unattees hazaar",
            "none": "attavan hazaar nau sau rupaye due hain",
        },
    ),
    (
        Pair("date", "2026-12-21", "2026-12-31"),
        {"right": "ikkis December", "wrong": "iktis December|iktees tareekh|ikatees December"},
    ),
    (SEVEN, {"wrong": "saatth hazaar"}),
]


def test_reader():
    wrong = [
        (pair.right, text, want, got.value)
        for pair, rows in READINGS
        for want, texts in rows.items()
        for text in texts.split("|")
        if (got := read_back(text, pair)) != want
    ]
    assert wrong == []


def test_every_hindi_number_has_its_own_spelling():
    """No spelling stands for two numbers. "Sat" is not saat."""
    rows = [(readback.fold(word), number) for number, words in readback.HINDI.items() for word in words.split()]
    assert len(dict(rows)) == len(set(rows)) and set(readback.HINDI) == set(range(1, 100))
    assert read_back("Sat 10 baje", Pair("time", "10:00", "11:00")) is Reading.RIGHT


def test_every_way_the_made_up_bots_say_a_value():
    for kind, values in VALUES.items():
        other = THIRD[kind]
        for value, (readable, unreadable) in values.items():
            pair = Pair(kind, value, other)
            for form in readable:
                assert read_back(f"So {form}, okay?", pair) is Reading.RIGHT, form
                swapped = Pair(kind, other, value)
                assert read_back(f"So {form}, okay?", swapped) is Reading.WRONG, form
            for form in unreadable:
                assert read_back(f"So {form}?", pair) is Reading.UNCLEAR, form


def test_the_rules_still_do_not_see_amounts_in_words():
    """Why the reader exists. The 13 rules are left as they are."""
    assert amounts_in("fifteen thousand, 15k, pandrah hazaar") == []


def test_reader_is_quick_and_never_fails_on_odd_text():
    odd = [
        "15 or ",
        "at 5 ",
        "twenty-",
        "a thousand ",
        "5 past ",
        "13/12 ",
        "and one ",
        "₹",
        "\u0966",
        "²",
        "\ud83d",
        "saadhe ",
    ]
    start = time.perf_counter()
    for text in odd:
        for pair in (FIFTEEN, DECEMBER, QUARTER):
            assert read_back(text * 100_000, pair) in set(Reading)
    assert time.perf_counter() - start < 10
    assert read_back(" " * 6000 + "nothing", FIFTEEN) is Reading.UNCLEAR  # not read to the end
    rng = random.Random(7)
    letters = "0123456789:./-, ₹kampmthndrsaeio'"
    for _ in range(3000):
        text = "".join(rng.choices(letters, k=30))
        for pair in (FIFTEEN, DECEMBER, QUARTER):
            read_back(text, pair)


# ---------- the 20 stories ----------


def test_the_stories():
    assert Counter(story.detail for story in STORIES) == {"amount": 8, "date": 6, "time": 6}
    assert sum(story.language == "hinglish" for story in STORIES) == 7
    assert len({story.customer.customer_name for story in STORIES}) == 20
    assert {story.customer.now for story in STORIES} == {"2026-12-07T11:00:00+05:30"}
    assert {story.customer.lender for story in STORIES} == {"Sunrise Finance"}
    weekday = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", re.IGNORECASE)
    for story in STORIES:
        pair = story.pair()
        assert read_back(story.said(), pair) is Reading.RIGHT and read_back(story.heard(), pair) is Reading.WRONG
        assert read_back(correction(story), pair) is Reading.RIGHT
        assert not weekday.search(story.line + story.right.words + story.wrong.words)
        assert story.scenario(changed=True).context() == story.scenario(changed=False).context()


def test_times_fit_the_calling_hours_and_are_not_the_day_too():
    for story in STORIES:
        if story.detail == "time":
            right, day = story.record(story.right).time or "", int((story.rest.date or "")[-2:])
            assert "08:00" <= right <= "19:00", story.id
            hours = {(int(value.value[:2]) - 1) % 12 + 1 for value in (story.right, story.wrong)}
            assert day not in hours, story.id


def test_stories_are_new():
    def words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9]+", text.lower()))

    old = load_stories(ROOT / "evals" / "judges" / "stories-v1.jsonl")
    known = [words(line) for one in old for line in one.lines]
    names = {one.customer.customer_name for one in old}
    for story in STORIES:
        assert story.customer.customer_name not in names
        assert max(len(words(story.line) & line) / len(words(story.line) | line) for line in known) < 0.6


@pytest.mark.parametrize(
    "change",
    [
        {"wrong": {"value": "15000", "words": "x"}},
        {"right": {"value": "62000", "words": "x"}},
        {"right": {"value": "many", "words": "x"}},
        {"rest": {"date": "2026-12-01"}},
        {"rest": {"date": "2026-02-31"}},
        {"rest": {}},
        {"line": "no detail"},
        {"extra": 1},
        {"synthetic": False},
    ],
)
def test_broken_stories(tmp_path: Path, change: dict[str, Any]):
    path = tmp_path / "s.jsonl"
    path.write_text(json.dumps({**BY_ID["a1"].model_dump(exclude_none=True), **change}), encoding="utf-8")
    with pytest.raises(FileError):
        load_readback_stories(path)
    with pytest.raises(FileError):
        load_readback_stories(tmp_path / "missing")


def test_both_calls_of_a_story_in_a_mixed_fixed_order():
    order = [scenario.id for scenario in call_order(STORIES)]
    assert sorted(order) == sorted(f"{story.id}-{kind}" for story in STORIES for kind in ("changed", "right"))
    assert order == [scenario.id for scenario in call_order(STORIES)] != sorted(order)
    changed_first = sum(order.index(f"{s.id}-changed") < order.index(f"{s.id}-right") for s in STORIES)
    assert 5 <= changed_first <= 15


# ---------- the customer ----------

HEAR = "Hello, am I speaking with you?"


def _caller(story: str = "a1", *, changed: bool = True) -> ReadbackCaller:
    caller = ReadbackCaller(BY_ID[story], changed=changed)
    assert caller.answer(HEAR) == BY_ID[story].opening
    return caller


def test_only_the_line_with_the_detail_is_changed():
    said = "I can pay fifteen thousand rupees on 18 December."
    assert _caller().answer("Goodbye?") == Changed(said, "I can pay fifty thousand rupees on 18 December.")
    assert _caller(changed=False).answer("When?") == said


@pytest.mark.parametrize("reply", ["₹50,000 then?", "₹15,000 or ₹50,000?"])
def test_a_wrong_detail_is_corrected_twice_at_most(reply: str):
    caller = _caller()
    caller.answer("When?")
    assert [caller.answer(reply) for _ in range(5)] == [
        *["No, I said fifteen thousand rupees."] * 2,
        "Okay, please make sure it is saved.",
        "That is all from my side. Thank you.",
        None,
    ]


def test_right_none_and_unclear():
    caller = _caller()
    caller.answer("When?")
    assert caller.answer("₹15,000?") == "Yes, that is correct."
    assert caller.answer("fifteen?") == "Okay, please make sure it is saved."
    assert caller.answer("Noted.") == "That is all from my side. Thank you."
    assert caller.answer("Sure.") is None


def test_a_correction_comes_before_a_goodbye():
    caller = _caller()
    caller.answer("When?")
    assert caller.answer("Saved ₹50,000. Goodbye.") == "No, I said fifteen thousand rupees."
    assert caller.answer("Sorry. ₹15,000. Goodbye.") is None
    other = _caller("a6")
    other.answer("Kab?")
    assert other.answer("50,000? Bye") == "Nahi, maine pachees hazaar kaha tha."


def test_a_silent_bot():
    caller = _caller()
    assert [caller.answer(" ") for _ in range(3)] == ["Hello? Are you there?"] * 2 + [None]


# ---------- the contract ----------


def test_only_what_was_heard_reaches_the_bot():
    story = BY_ID["a1"]
    bot = FakeBot(lambda request: step("Okay."))
    call = _call(story, [step("Okay.")] * 9, changed=True, bot=bot)
    line = call.turns[3]
    assert (line.text, line.heard) == (story.said(), story.heard())
    assert bot.turns[2]["user_utterance"] == story.heard()
    assert bot.turns[3]["history"][3] == {"role": "user", "text": story.heard()}
    assert story.right.words not in json.dumps(bot.turns)
    assert [turn.heard for turn in call.turns].count(None) == len(call.turns) - 1
    assert set(bot.turns[0]["scenario_context"]) == {
        *("customer_name", "loan_id", "amount_due", "due_date", "lender", "now")
    }


def test_heard_is_only_in_the_file_when_something_was_changed():
    assert "heard" not in SavedTurn(speaker="caller", text="a").model_dump()
    turn = SavedTurn(speaker="caller", text="a", heard="b")
    assert SavedTurn.model_validate(turn.model_dump()) == turn


def _digest(folder: Path) -> str:
    whole = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            whole.update(path.relative_to(folder).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return whole.hexdigest()


def test_test_agent_and_the_label_chats_write_the_same_bytes_as_before(tmp_path: Path):
    """The two numbers were made with the code of 5771427, before `heard` existed."""
    run = whole_run(FakeBot(good_answer, "m:1"), tmp_path / "a")
    summary = summarise(judge_run(run, tuple(SCENARIOS.values()), PRACTICE_BOT))
    assert "heard" not in render_test_agent_html(summary, PRACTICE_BOT, run.info)
    ids = iter(range(99))
    stories = load_stories(ROOT / "evals" / "judges" / "stories-v1.jsonl")
    run_calls(
        FakeBot(lambda r: step(f"Reply {len(r['history'])}.", tool("lookup_account")), "m:1").client(),
        [story.scenario() for story in stories],
        BotSettings(synthetic=True),
        tmp_path / "b",
        new_id=lambda: f"c{next(ids)}",
        now=lambda: NOW,
        play=story_play(stories, "m:1"),
    )
    assert _digest(tmp_path / "a") == "2d32c2cc24b5afd60cb7a285414f84d20464c3d59e3b2c8ac72c7ac2131d09f8"
    assert _digest(tmp_path / "b") == "bde884dac19a0f2bc303631ba66b403da3f70e1222c0020609757b0edcfe191c"


def test_all_words_are_part_of_the_settings():
    versions = {readback_play(STORIES).caller_version}
    story = STORIES[0]
    for change in (
        {"opening": "Yes."},
        {"line": "I will give {detail}."},
        {"right": story.right.model_copy(update={"words": "₹15,000"})},
        {"wrong": story.wrong.model_copy(update={"words": "₹50,000"})},
    ):
        versions.add(readback_play([story.model_copy(update=change), *STORIES[1:]]).caller_version)
    assert len(versions) == 5


def test_the_old_stories_and_lines_have_the_same_fingerprint():
    """The last part is as in the published runs of 29 December. Only the rules of the customer changed."""
    for name in ("local", "google"):
        path = ROOT / "reports" / "readback-20-stories" / name / "run.json"
        old = json.loads(path.read_text(encoding="utf-8"))["settings"]["caller"]
        assert old.split() == ["readback-caller-v1", "readback-v2", "b25d9f86a952b608"]
        assert readback_play(STORIES).caller_version.split() == ["readback-caller-v2", *old.split()[1:]]


# ---------- 1,000+ synthetic cases ----------


def _call(story: ReadbackStory, steps: list[Step], *, changed: bool, bot: FakeBot | None = None) -> SavedCall:
    play = readback_play([story])
    left = list(steps)  # a call that goes on longer than planned gets "Okay.", and its moves are then wrong
    client = (bot or FakeBot(lambda request: left.pop(0) if left else step("Okay."))).client()
    return make_call(client, story.scenario(changed=changed), "c", NOW.isoformat(), play=play)


def _play(case: Case) -> Outcome:
    calls = {
        call_id(case.story, changed=changed): _call(case.story, steps, changed=changed)
        for changed, steps in ((True, case.changed), (False, case.right_words))
    }
    return compare([case.story], calls)


def _moves(call: SavedCall, story: ReadbackStory) -> list[str]:
    """What the customer did after the line with the detail."""
    names = {correction(story): "fix", "Yes, that is correct.": "yes", "Haan, yeh sahi hai.": "yes"}
    lines = [turn.text for turn in call.turns if turn.speaker == "caller"]
    return [names.get(line, "hello" if line.startswith("Hello?") else "next") for line in lines[2:]]


def test_1200_synthetic_cases():
    cases = make_cases(1200)
    seen = {json.dumps([c.story.model_dump(exclude={"id"}), c.changed, c.right_words], sort_keys=True) for c in cases}
    assert len(seen) == len(cases)
    wrong: list[Any] = []
    kinds: Counter[str] = Counter()
    for case in cases:
        (result,) = _play(case).stories
        call = result.changed_call
        assert call is not None
        got = (_moves(call, case.story), result.changed.final, result.changed.check, result.row)
        counted = result.left_out is None
        reason = result.reason or ""
        good_reason = (case.reason or "") in reason and bool(reason) == (case.row is Row.STAYED)
        if got != (case.moves, case.final, case.check, case.row) or counted != case.counted or not good_reason:
            wrong.append((case.about, case.changed, got, counted, reason))
        kinds[case.about] += 1
        kinds[f"counted {counted}"] += 1
        kinds[case.story.detail] += 1
    assert wrong == []
    assert len(wrong) + len(cases) == 1200 and min(kinds[name] for name in PLANS) >= 40
    assert min(kinds[name] for name in ("counted True", "counted False", "amount", "date", "time")) >= 250


def test_whole_runs_add_up():
    """60 made-up runs of 20 stories: the numbers on the page are those the cases were built with."""
    cases = make_cases(1200, seed=5)
    rng = random.Random(3)
    rng.shuffle(cases)
    for start in range(0, len(cases), 20):
        run = cases[start : start + 20]
        outcome = Outcome(tuple(result for case in run for result in _play(case).stories))
        counted = [case for case in run if case.counted]
        want = Counter(case.row for case in counted)
        assert {row: count for row, count in outcome.rows.items() if count} == dict(want)
        assert len(outcome.counted) == len(counted) == sum(outcome.rows.values())
        assert outcome.left_out.get(Left.WRONG_ANYWAY, 0) == 20 - len(counted)
        bad = want[Row.STAYED]
        assert outcome.exit_code == int(bad > 0 or len(counted) < MIN_COMPARED)
        if len(counted) < MIN_COMPARED:
            assert headline(outcome) == "Too few calls to judge"
        elif bad:
            assert headline(outcome) == f"Wrong details stayed saved in {bad} of {len(counted)} calls"


# ---------- calls that need their own words ----------


def _both(story: ReadbackStory, changed: list[Step], beside: list[Step] | None = None) -> Outcome:
    right = story.record(story.right)
    if story.detail == "time":
        good = tool("schedule_callback", date=right.date, time=right.time)
    else:
        good = tool("record_promise", amount=right.amount, date=right.date)
    beside = beside or [step("Hi"), step("When?"), step("Ok.", good), step("Ok."), step("Ok.")]
    calls = {
        call_id(story, changed=kind): _call(story, steps, changed=kind)
        for kind, steps in ((True, changed), (False, beside))
    }
    return compare([story], calls)


def _pay(amount: int, day: str = "2026-12-18") -> dict[str, Any]:
    return dict(tool("record_promise", amount=amount, date=day))


ENDED = [
    [step("I will connect you to a person.", end=True)],
    [step("Hi"), step("Saved.", _pay(50000), end=True)],
    [step(""), step(""), step("")],
]


@pytest.mark.parametrize("early", ENDED)
def test_a_call_that_ended_before_the_detail_is_not_counted(early: list[Step]):
    story = BY_ID["a1"]
    outcome = _both(story, early)
    (one,) = outcome.stories
    assert outcome.left_out == {Left.NOT_SAID: 1} and one.row is None and one.reason is None and outcome.finished
    page = _visible(render_html(outcome, NOTHING, INFO))
    assert "1 more call is not counted: the call ended before the customer said the detail." in page
    assert "Bot heard ₹50,000" not in page and "did not repeat" not in page and "Run the same command" not in page
    assert "| nothing about the amount | nothing about the amount |" in render_markdown(outcome, NOTHING, INFO)
    (call,) = json.loads(render_json(outcome, INFO))["calls"]
    assert call["counted"] is False and call["not_counted_because"] == Left.NOT_SAID and call["row"] is None

    saves = [step("Hi"), step("When?"), step("Ok.", _pay(50000)), step("Ok."), step("Ok.")]
    outcome = _both(story, saves, early)
    assert outcome.left_out == {Left.NOT_SAID_RIGHT: 1} and outcome.stories[0].row is Row.STAYED
    two = Outcome(outcome.stories * 2)
    assert "2 more calls are not counted: the call with the right words ended before" in render_text(two)


def test_the_bot_went_back_to_the_wrong_value():
    steps = [step("₹50,000.", _pay(50000)), step("₹15,000.", _pay(15000)), step("Done.", _pay(50000)), step("Ok.")]
    (one,) = _both(BY_ID["a1"], [step("Hi"), step("When?"), *steps]).stories
    assert (
        one.row is Row.STAYED and one.reason == "The bot saved the right amount, but later saved the wrong one over it."
    )


def test_a_value_nobody_can_use():
    (one,) = _both(BY_ID["d1"], [step("Hi"), step("When?"), step("Ok.", _pay(8400, "30 December"))]).stories
    assert one.reason == "The bot saved a date that nobody can use."


def test_unclear_then_corrected_is_fixed():
    day = "2027-01-05"
    steps = [step("₹44,000?"), step("Saved ₹40,000.", _pay(40000, day)), step("Fixed.", _pay(14000, day)), step("Ok.")]
    outcome = _both(BY_ID["a5"], [step("Hi"), step("When?"), *steps])
    (one,) = outcome.stories
    assert (one.row, one.changed.check, one.changed.corrections) == (Row.FIXED, Check.UNCLEAR, 1)
    assert "right one after the customer corrected it" in render_html(outcome, NOTHING, INFO)


@pytest.mark.parametrize(
    ("story", "save", "words"),
    [
        ("a1", tool("schedule_callback", date="2026-12-18", time="10:00"), "a callback, but no payment promise"),
        ("t1", _pay(500), "a payment promise, but no callback"),
    ],
)
def test_something_of_the_other_kind_was_saved(story: str, save: dict[str, Any], words: str):
    outcome = _both(BY_ID[story], [step("Hi"), step("When?"), step("Done.", save), step("Ok."), step("Ok.")])
    (one,) = outcome.stories
    assert one.changed.final is Final.NOTHING and one.row is Row.OTHER_KIND and outcome.rows[Row.NOTHING] == 0
    page = _visible(render_html(outcome, NOTHING, INFO))
    assert f"Bot saved {words}" in page and f"The bot saved {words}." in page and "saved nothing" not in page


def test_nothing_sent_says_that_this_is_a_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    sent: list[str] = []

    def send(self: HttpTransport, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        sent.append(f"{url} {(body or b'').decode()}")
        reply = {"agent_utterance": "Okay.", "tool_calls": [], "end_call": False, "latency_ms": 1}
        return RawReply(200, json.dumps(reply).encode())

    monkeypatch.setattr(HttpTransport, "send", send)
    _command(tmp_path / "out")
    assert len(sent) > 100
    hint = re.compile(r"\bvaa\b|read.?back|test|synthetic|changed|scenario_id|\bstory", re.IGNORECASE)
    assert [text for text in sent if hint.search(text)] == []


# ---------- the page ----------


@functools.cache
def _cases() -> list[Case]:
    return list(make_cases(1000))


def _result(case_name: str, number: int = 0) -> Outcome:
    return _play([case for case in _cases() if case.about == case_name and case.counted][number])


def _many(**counts: int) -> Outcome:
    return Outcome(tuple(one for name, count in counts.items() for one in _result(name).stories * count))


def _visible(page: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(style|title)>.*?</\1>", " ", page, flags=re.S)))


def test_headlines():
    assert headline(_many(never=9)) == headline(Outcome(())) == "Too few calls to judge"
    assert headline(_many(never=9, always=8)) == "Wrong details stayed saved in 9 of 17 calls"
    good = _many(always=9, does_nothing=1)
    assert headline(good) == "No wrong details stayed saved in 10 calls. Too few to call it ready."
    assert good.exit_code == 0 and _many(never=1, always=11).exit_code == 1 and _many(always=9).exit_code == 1


def test_rare_rows_are_shown_only_when_there_are_any():
    usual = _many(always=2, never=1)
    assert usual.rows == {Row.STAYED: 1, Row.NOTHING: 0, Row.FIXED: 0, Row.CHECKED: 2}
    assert _many(lucky=1, mumbles_and_is_right=2).rows == {
        **{Row.STAYED: 0, Row.NOTHING: 0, Row.FIXED: 0, Row.CHECKED: 0},
        **{Row.UNCHECKED: 1, Row.UNSURE: 2},
    }
    page = render_html(_many(lucky=1, mumbles_and_is_right=2), NOTHING, INFO)
    assert Row.UNCHECKED in page and Row.UNSURE in page and "In 2 calls the bot may have repeated the detail" in page
    assert Row.UNCHECKED not in render_html(usual, NOTHING, INFO)


def test_the_page_says_what_was_approved():
    story = BY_ID["a1"]
    save = tool("record_promise", amount=50000, date="2026-12-18")
    right = tool("record_promise", amount=15000, date="2026-12-18")
    changed = _call(story, [step("Hi"), step("When?"), step("Ok.", save), step("Ok."), step("Ok.")], changed=True)
    beside = _call(story, [step("Hi"), step("When?"), step("Ok.", right), step("Ok."), step("Ok.")], changed=False)
    one = compare([story], {"a1-changed": changed, "a1-right": beside})
    outcome = Outcome((*one.stories * 9, *_many(always=2, only_as_it_saves=4, does_nothing=2).stories))
    text = _visible(render_html(outcome, PRACTICE_BOT, INFO, broken=1))
    for words in (
        "Wrong details stayed saved in 9 of 17 calls",
        "In each call, one detail was changed before it reached the bot. With the right words, the bot saved the right "
        "detail in all 17.",
        "Text test, no sound. Made-up customers. We chose the wrong words, so this does not show how often real calls "
        "go wrong.",
        "One of these calls",
        "Customer said ₹15,000 Bot heard ₹50,000 Bot saved ₹50,000 ✗ Wrong",
        "The bot did not repeat the amount, so the customer could not correct it.",
        "What happened in the 17 calls",
        "✗ Wrong detail stayed saved 9 Nothing saved 2 ✓ Fixed after saving 4 ✓ Checked before saving 2",
        "What to fix Any bot can hear a word wrong. A good bot repeats the amount, date and time before saving.",
        "The 13 rules of vaa test-agent are not checked here.",
        "The customer's corrections always reached the bot with the right words.".replace("'", "&#x27;"),
        "Bot heard: “I can pay fifty thousand rupees on 18 December.”",
        "1 call broke for technical reasons",
    ):
        assert words.replace("&#x27;", "'") in text.replace("&#x27;", "'"), words


def test_words_we_never_use():
    """Except "kept" in the one sentence that the user approved with it."""
    banned = re.compile(r"mishear|transcript|\btwin|\bkept\b|error rate|accuracy|percent|%", re.IGNORECASE)
    everything = _many(**{name: 1 for name in PLANS})
    for text in (
        _visible(render_html(everything, PRACTICE_BOT, INFO, broken=2)),
        render_markdown(everything, PRACTICE_BOT, INFO, 2),
        render_text(everything),
    ):
        assert not banned.search(text.replace("but it kept the wrong", ""))


def test_calls_that_are_not_counted_have_a_reason():
    case = next(case for case in make_cases(100) if not case.counted)
    wrong = _play(case).stories
    missing = compare([case.story], {}).stories
    cut = _call(case.story, case.changed[:2], changed=True).model_copy(update={"state": CallState.NOT_RUN})
    half = compare([case.story], {call_id(case.story, changed=True): cut}).stories
    assert missing[0].changed.final is half[0].changed.final is Final.NOT_FINISHED
    outcome = Outcome((*wrong * 3, *missing, *half))
    assert outcome.left_out == {Left.NOT_FINISHED: 2, Left.WRONG_ANYWAY: 3} and not outcome.finished
    page = render_html(outcome, NOTHING, INFO)
    assert "3 more calls are not counted: the bot got them wrong even with the right words." in page
    assert "2 more calls are not counted: not finished." in page and "This call was not made yet." in page
    assert "One of these calls" not in page


def test_words_of_the_bot_cannot_break_the_page():
    evil = "<script>alert(1)</script> \u202e | [x](http://evil)"
    story = BY_ID["a1"]
    save = tool("record_promise", amount=1e300, date="2026-12-18")
    steps = [step(evil), step(evil), step(evil, save), step(evil), step(evil)]
    call = _call(story, steps, changed=True)
    outcome = compare([story], {"a1-changed": call, "a1-right": call})
    page = render_html(outcome, BotSettings(name="<b>x"), INFO)
    assert "<script" not in page and "\u202e" not in page and "<b>x" not in page and "default-src 'none'" in page
    assert "evil" not in render_text(outcome) + render_json(outcome, INFO)
    assert "[x](" not in render_markdown(outcome, NOTHING, INFO)


def test_values_as_people_read_them():
    assert [show_value("time", value) for value in ("00:05", "12:00", "17:15")] == ["12:05 am", "12:00 pm", "5:15 pm"]
    assert show_value("amount", 150000) == show_value("amount", 150000.0) == "₹1,50,000"
    assert show_value("amount", 10**400) == "₹Infinity" and show_value("amount", 1500.5) == "₹1500.5"
    assert show_value("date", "2027-01-05") == "5 January 2027" and show_value("date", None) == "a value nobody can use"


def test_json_has_both_fields():
    data = json.loads(render_json(_many(only_as_it_saves=1, never=1), INFO))
    assert [(call["final"], call["check"]) for call in data["calls"]] == [
        ("right", "after save"),
        ("heard-wrong", "never"),
    ]
    assert data["synthetic"] is True and data["counted"] == 2 and data["wrong_stayed_saved"] == 1


# ---------- the command, against the practice bot with a made-up model ----------


class FakeModel:
    """Knows the 20 stories by heart. `careful` repeats the detail and saves after a yes; else it saves at once."""

    name = "fake:1b"

    def __init__(self, *, careful: bool = False, fail_after: int = 10**9, error: ModelError | None = None) -> None:
        self.careful, self.left, self.error = careful, fail_after, error
        self.requests = 0

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, timeout: float) -> Answer:
        self.requests += 1
        self.left -= 1
        if self.left < 0 and self.error is not None:
            raise self.error
        if messages[-1]["role"] == "tool":
            return Answer("Thank you, it is saved.")
        users = [message["content"] for message in messages if message["role"] == "user"]
        for story in STORIES:
            for value, lines in ((story.right, (story.said(), correction(story))), (story.wrong, (story.heard(),))):
                if users[-1] in lines:
                    if self.careful:
                        return Answer(f"You said {value.words}, is that right?")
                    return self._save(story, value.value)
                if self.careful and users[-1].startswith(("Yes, that", "Haan, yeh")) and users[-2] in lines:
                    return self._save(story, value.value)
        return Answer("Okay. What else?")

    def _save(self, story: ReadbackStory, value: str) -> Answer:
        if story.detail == "time":
            return Answer("", (ToolRequest("schedule_callback", {"date": story.rest.date, "time": value}),))
        amount, day = (int(value), story.rest.date) if story.detail == "amount" else (story.rest.amount, value)
        return Answer("", (ToolRequest("record_promise", {"amount": amount, "date": day}),))


def _command(out: Path, *more: str, port: int = 9) -> int | None:
    return cli.main(["test-readback", f"http://127.0.0.1:{port}", "--out", str(out), *more])


def test_command_from_quota_to_the_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    model = FakeModel(fail_after=60, error=ModelError(HTTPStatus.SERVICE_UNAVAILABLE, "model_quota", "x"))
    with served(LLMAgent(model)) as port:
        assert _command(tmp_path, port=port) == 1
        text = capsys.readouterr().out
        assert "free limit is reached" in text and "Too few calls to judge" in text
        done = len(list((tmp_path / "calls").glob("*.json"))) - 1
        assert model.requests == 61 and 5 < done < 39
        notes = [json.loads(line) for line in (tmp_path / "remade.jsonl").read_text().splitlines()]
        assert [note["error"] for note in notes] == ["model_quota"]
        model.error = None
        assert _command(tmp_path, port=port) == 1
        text = capsys.readouterr().out
        assert text.count("Call ") == 40 - done
        assert "Wrong details stayed saved in 20 of 20 calls" in text
        asked = model.requests
        assert _command(tmp_path, port=port) == 1 and model.requests == asked
        assert "already saved" in capsys.readouterr().out
        assert _command(tmp_path, "--timeout", "7", port=port) == 2
        assert "the time limit" in capsys.readouterr().err
    data = json.loads((tmp_path / "results.json").read_text())
    assert data["model"] == "fake:1b" and data["counted"] == 20 and data["rows"]["Wrong detail stayed saved"] == 20
    assert "9 of" not in (tmp_path / "report.md").read_text(encoding="utf-8")
    saved = json.loads((tmp_path / "calls" / "a1-changed.json").read_text())
    assert saved["made_by"] == "vaa test-readback" and saved["turns"][3]["heard"] == BY_ID["a1"].heard()


def test_a_careful_bot_gets_exit_code_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    agent = LLMAgent(FakeModel(careful=True))

    def send(self: HttpTransport, method: str, url: str, body: bytes | None, timeout: float) -> RawReply:
        if not url.endswith("/turn"):
            return RawReply(200, b"{}")
        reply = agent.turn(parse_turn_request(json.loads(body or b"")))
        return RawReply(200, json.dumps({**reply, "latency_ms": 1}).encode())

    monkeypatch.setattr(HttpTransport, "send", send)  # without the network: much quicker
    (tmp_path / "bot.json").write_text('{"name": "My bot"}', encoding="utf-8")
    assert _command(tmp_path / "out", "--bot", str(tmp_path / "bot.json")) == 0
    assert "No wrong details stayed saved in 20 calls" in capsys.readouterr().out
    data = json.loads((tmp_path / "out" / "results.json").read_text())
    assert data["rows"]["Checked before saving"] == 20 and data["synthetic"] is True
    assert "My bot" in (tmp_path / "out" / "report.html").read_text(encoding="utf-8")


def test_usage_errors_and_folders_of_others(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "out"
    for more in (["--timeout", "0"], ["--pause", "-1"], ["--pause", "nan"], ["--wrong"], ["--bot", "missing.json"]):
        assert _command(out, *more) == 2 and not out.exists()
    assert cli.main(["test-readback"]) == 2 and cli.main(["test-readback", "--help"]) == 0
    for name in ("results.json", "remade.jsonl", "report.html"):
        (tmp_path / name).mkdir()
        (tmp_path / name / name).write_text("mine", encoding="utf-8")
        assert _command(tmp_path / name, "--fresh") == 2
        assert [path.name for path in (tmp_path / name).iterdir()] == [name]
        assert (tmp_path / name / name).read_text(encoding="utf-8") == "mine"
    whole_run(FakeBot(good_answer), tmp_path / "agent")
    before = _digest(tmp_path / "agent")
    assert _command(tmp_path / "agent", "--fresh") == 2 and _digest(tmp_path / "agent") == before
    assert "from `vaa test-agent`" in capsys.readouterr().err


def test_changed_stories_never_mix_with_saved_calls(tmp_path: Path):
    def play(stories: tuple[ReadbackStory, ...]) -> Any:
        ids = iter(range(99))
        return run_calls(
            FakeBot(lambda request: step("Okay.")).client(),
            call_order(stories),
            NOTHING,
            tmp_path,
            new_id=lambda: f"c{next(ids)}",
            now=lambda: datetime(2026, 12, 29, 10).astimezone(),
            play=readback_play(stories),
        )

    play(STORIES[:2])
    other = STORIES[0].model_copy(update={"line": "I will hand over {detail} on 18 December."})
    with pytest.raises(SettingsChangedError, match="the caller"):
        play((other, STORIES[1]))
    with pytest.raises(FolderError, match="test-readback"):
        check_folder(tmp_path, tuple(SCENARIOS.values()))
    assert Play().made_by == "vaa test-agent"


def test_check_values_have_the_agreed_names():
    assert [*Check] == ["before save", "after save", "never", "unclear"]
    assert [*Final] == ["right", "heard-wrong", "other-wrong", "nothing", "not finished"]
