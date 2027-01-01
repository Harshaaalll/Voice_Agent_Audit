"""Does a sentence of a bot tie a value to what the customer wants: their payment promise or their callback?

Only for a value that the customer never said (`readback.read_reply`). "You will pay ₹23,000" is their promise. "After
that ₹6,800 is pending" and "Our office closes at 6 pm" are not. No list knows all other things a bot can talk about, so
a sentence must say that it is about the customer's own promise or callback, and no word in it may point to something
else. All other sentences stay open: the customer may miss an objection, but must not correct a pending amount.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple


class About(StrEnum):
    THE_CUSTOMERS = "the customer's own promise or callback"
    SOMETHING_ELSE = "something else"
    OUR_CALL = "the day on which the bot calls again"
    """Only for dates. It is often the same day as the promise, so that the value alone proves nothing."""
    OPEN = "nothing says what it is about"


class Sentence(NamedTuple):
    start: int
    end: int
    about: About


def _words(*patterns: str) -> re.Pattern[str]:
    """Whole words. Not `\\b`: it also stands inside words in Hindi script."""
    return re.compile(rf"(?<!\S)(?:{'|'.join(patterns)})(?!\S)")


_A_STORY = r"(?! (?:that )?(?:you|your|he|she|it|we|our|this|a|there|the(?! \ue000))(?!\S))"
"""After "I have noted" or "you said": a whole sentence follows, and that may be about anything. \\ue000 is a date."""
_NOTE = r"(?: now| just| also)? (?:note|save|record|put|write|book|set|mark|enter|confirm)"
_SAID_OR_NOTED = (
    rf"(?:noted|saved|recorded|registered){_A_STORY}|noting|saving|recording",
    r"(?:i|we)(?:'ve| have)(?: now| just| also)? (?:put|written|booked|set|marked|entered|confirmed)",
    rf"(?:shall|should|can|may) (?:i|we){_NOTE}|(?:i|we)(?:'ll| will| shall){_NOTE}",
    rf"(?:you(?:'ve| have)?(?: just)? (?:said|mentioned)|(?:did|do) you (?:say|mean)|i heard){_A_STORY}",
    r"let me (?:just )?(?:repeat|confirm|read)|just to (?:repeat|confirm|check|be sure)",
    r"is (?:that|this|it) (?:right|correct)|(?:right|correct) \?",
    # Hinglish and Hindi
    r"likh\S*|(?:note|save|record|darj) (?:kar|kiya|ki|ho)\S*|aapne(?: \S+){0,8} (?:kaha|bola|bataya)",
    r"sahi hai|(?:sahi|theek hai|thik hai)(?: na)? \?|(?:theek|thik) hai na",
    r"लिख\S*|(?:नोट|सेव|रिकॉर्ड|दर्ज) (?:कर|किया|की|हो)\S*|आपने(?: \S+){0,8} (?:कहा|बोला|बताया)",
    r"सही है|(?:सही|ठीक है)(?: ना| न)? \?|ठीक है (?:ना|न)",
)
_THE_PROMISE = (
    r"you(?:'ll| will| want to| would like to| wish to| plan to| agree to| are going to|'re going to| are|'re)"
    r"(?: be)? (?:pay|paying|give|giving|make|making|transfer|transferring|deposit|depositing|send|sending)",
    r"your(?: \S+)? payment (?:of|for|on|is|has)|promise|promises|promised|commitment",
    r"(?:bhar|jama|pay|payment|transfer|ada|bhugtan)(?: kar)? (?:denge|dengi|doge|karenge|karengi|karoge)",
    r"aap(?: \S+){0,12} (?:denge|dengi|doge|bharenge|bharengi)|vaada|waada|vada|wada",
    r"(?:भर|जमा|भुगतान)(?: कर)? (?:देंगे|देंगी|करेंगे|करेंगी)|आप(?: \S+){0,12} (?:देंगे|देंगी|भरेंगे)|वादा|वादे",
)
_THE_CALLBACK = (
    r"callback|call(?: -)? back|(?:call|ring|phone) you",
    r"(?:will|'ll|shall|should|can|may)(?: i| we)?(?: \S+)? (?:call|ring|phone)",
    r"(?:i|we)'ll(?: \S+)? (?:call|ring|phone)",
    r"(?:call|phone)(?: \S+)? kar\S*|(?:कॉल|फोन)(?: \S+)? कर\S*",
)
_THE_CUSTOMERS = {
    "amount": _words(*_SAID_OR_NOTED, *_THE_PROMISE),
    "date": _words(*_SAID_OR_NOTED, *_THE_PROMISE),
    "time": _words(*_SAID_OR_NOTED, *_THE_CALLBACK),
}

_NEVER_THE_PROMISE = (
    r"due|dues|overdue|owe\S*|outstanding|unpaid|emi|emis|inst\S*ments?|fees?|charge\S*|penalt\S*|interest|bounce\S*",
    r"number|id|reference|ref|ticket|loan (?:is|was|of|amount|started|ends|has)|bill\S*|statement|legal|notice",
    r"account|ending|digits?|code|otp|pin|card|complaint|dispute|plans?|options?|per|monthly|a month|each|every",
    r"already|paid|received|credited|debited|arrived|reached|came|cleared|late|failed|was|were|last|previous\S*|earlier",
    r"ago|original\S*|missed|broke\S*|later|next|if|unless|(?:did|has|have|could|is|are) not|\S+n't|never",
    r"instead|another|also|agar|kab|baad|pehle|pahle|tha|thi|kist\S*|kisht\S*|byaj|byaaj|jurmana|bakaya|bakaaya|baqaya",
    r"किस्त\S*|किश्त\S*|ईएमआई|ब्याज|जुर्माना|शुल्क|बकाया|बाद|पहले|अगर|कब|नंबर|था|थी|थे",
)
_SOMETHING_ELSE = {
    "amount": _words(
        *_NEVER_THE_PROMISE,
        r"pending|left|remain\S*|balance|rest|minimum|maximum|at least|at most|up to|total|extra|additional|limit",
        r"leav\S*|still|more|less|short\S*|deduct\S*|refund\S*|cashback|discount|waive\S*|offer|tax|salary|income",
        r"earn\S*|baaki|baki|baqi|shesh|bach\S*|kam|zyada|बाकी|शेष|बच\S*|कम|ज्यादा",
    ),
    "date": _words(
        *_NEVER_THE_PROMISE,
        r"check|visit\S*|meet\S*|message|sms|email|send you|expect|after|from|since|office|open\S*|clos\S*|holiday",
        r"start\S*|began|end|ends|expire\S*|valid|until|till",
    ),
    "time": _words(
        r"office|open\S*|clos\S*|shut\S*|hours|until|till|available|reach|portal|lines|bank|branch|only|between|allowed",
        r"instead|another|also|before|after|by|from|last|earlier|previous\S*|tried|called|calling|missed|received|us|if|unless|now|currently",
        r"number|id|reference|(?:saved|recorded|noted|registered) at|send|sent|sms|message|email|whatsapp|remind\S*",
        r"tak|daftar|khul\S*|band|abhi|pehle|pahle|humein|hume|hamein|sakte|sakti",
        r"ऑफिस|दफ्तर|कार्यालय|खुल\S*|बंद|तक|अभी|पहले|हमें|सकते|सकती",
    ),
}
_OUR_CALL = _words(
    r"call\S*|contact\S*|touch|ring|phone|reach (?:you|out)|remind\S*|follow\S*|sampark|yaad|कॉल\S*|फोन|संपर्क|याद"
)
_SHORT_FORM = re.compile(r" ['\u2019] (?=(?:ll|ve|re|d|m|s|t)(?!\S))")
_ENDS = frozenset(".!?…।;")


def sentences(tokens: Sequence[str], kind: str) -> list[Sentence]:
    """`kind`: of the value we look for. Small letters, as `readback` cuts a reply into words."""
    found: list[Sentence] = []
    start = 0
    for i, token in enumerate(tokens):
        if i + 1 < len(tokens) and (token not in _ENDS or (token == "." and i and tokens[i - 1] == "rs")):
            continue
        text = _SHORT_FORM.sub("'", " ".join(tokens[start : i + 1]))
        about = About.THE_CUSTOMERS if _THE_CUSTOMERS[kind].search(text) else About.OPEN
        if _SOMETHING_ELSE[kind].search(text):
            about = About.SOMETHING_ELSE
        if kind == "date" and _OUR_CALL.search(text):
            about = About.OUR_CALL
        found.append(Sentence(start, i + 1, about))
        start = i + 1
    return found
