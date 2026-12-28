"""Who does a caller say they are? A port of `web/src/engine/identity.ts`."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from vaa.checks import js


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split(" "))


_FRAMES = [
    frame.split(" ")
    for frame in (
        *("this is", "i am", "i'm", "im", "it is", "it's", "my name is", "mera naam"),
        *("main", "mai", "myself"),
    )
]
"""Words that come before a name when people say who they are."""
_WEAK_FRAMES = ("it is", "it's")
""" "It is Monday": only the customer's own name counts after these."""
_NAME_FRAMES = ("this is", "my name is", "mera naam")
"""After these a word is a name, also in small letters: "this is sunita"."""
_FOLLOWS = _words("here speaking hoon hu hun")
"""Words that come after a name when people say who they are: "Arjun here", "Arjun bol raha hoon"."""
_ABOUT_AFTER = _words("ka ki ke ko se mein me par pe nahi nahin nai")
"""Arjun ka, Arjun se, Arjun nahi: about that person, not from them."""
_THIRD_PERSON = _words(
    "is isn't was wasn't has hasn't had not lives works stays left went will won't just can't cannot doesn't passed"
    " moved died does did didn't used will would can could never toh abhi ghar bahar office gaya gaye gayi so"
)
""" "Arjun is out", "Arjun lives here"."""
_ABOUT_BEFORE = _words("not no get call tell ask inform for know want to with about wake see koi")
""" "Let me get Arjun", "do you want to talk to Arjun?"."""
_RELATIVES = (
    "brother sister wife husband father mother son daughter relative cousin uncle aunt nephew niece dad mom mum mummy"
    " papa bhai behen beti beta biwi pati patni maa chacha spouse"
)
_TITLES = _words("mr mrs ms miss shri smt")
_NOT_A_NAME = _words(
    "yes yeah yep yup yea haan han haa ji hello hi hey sorry okay ok sir madam please thank thanks speaking here i main"
    " mai the this that what who why how when where which tell call come go get right still wait hold not no he she it"
    " we you they is am are and but so now just only kya kaun bol boliye bolo hoon hindi english hinglish indian monday"
    " tuesday wednesday thursday friday saturday sunday was i'm who's you're while keep always toh abhi ghar se sahi"
    " sach phir nahi wahi yahan me him her his my your our a an about regarding for from too very such really actually"
    " also correct true fine good great bad wrong spam fraud scam nonsense enough urgent important crazy unfair private"
    " personal home january february march april may june july august september october november december ma'am bro"
    " buddy boss dude dear didi bhaiya bhaisaab god bank loan finance emi payment company " + _RELATIVES
)
"""Words that often have a capital letter, or stand before "speaking" and "bol raha hoon", and are not a name."""
_NOT_A_NAME_END = js.pattern(r"(?:ing|ment|ous|ful|able|ed|ly|ness)$")
_NAMES = _words(
    "abhishek alok amar anand anjana ashish ayesha chetan dinesh farah gopal govind harshad imtiaz irfan kabir kailash"
    " kajal kunal lalit madhu manisha monika nandini nitin pallavi parth preeti rajiv rakhi rishi rohini sameer sharad"
    " shyam sudha tanvi vandana vinay vishal yusuf"
    " aarti aditi aditya ajay akash amit anil anita anjali ankit anu arun asha ashok babita bharat deepa deepak divya"
    " farhan gaurav geeta gita harish imran jyoti kamala karan karthik kavita kiran krishna lakshmi lata mahesh manish"
    " manoj meena meera mohan mohit mukesh nadia naveen neha nikhil nisha pankaj pooja prakash pramod prashant pravin"
    " priya rahul raj raja rajesh raju rakesh ramesh rashmi ravi rekha renu ritu rohan rohit sachin salman sandeep"
    " sangeeta sanjay santosh sarita seema shalini shilpa shreya shweta sita sneha sonia suman sunil sunita suresh"
    " sushma swati tara usha varun vijay vikas vikram vinod vivek yash zoya"
)
"""Common first names, to see one in small letters: "yes, sunita here"."""

_CLOSE = (
    rf"(?:{_RELATIVES.replace(' ', '|')}|friend|colleague|neighbou?r|roommate|flatmate|assistant|secretary|caretaker"
    r"|receptionist|maid|nurse|driver|landlord|tenant|dost|padosi)"
)
_OWN_LIFE = (
    r"(?!(?:just |only |actually |also )*an? "
    r"(?!friend|relative|colleague|neighbou?r|roommate|flatmate|cousin))"
)
""" "I'm a nurse" is the customer's own work; "I'm a friend" is somebody else."""
_WHOSE = (
    r"(?:his|her|their|the|an?|just|only|actually|also|elder|younger|older|big|little"
    r"|(?!my\b|mer[aei]\b|apn[aei]\b)[a-z]+(?:'s| k[aei])|(?:unk|usk|ink|isk)[aei]|chhot[aei]|bad[aei])"
)
_RELATED = js.pattern(
    rf"\b(?:i am|i'm|this is|it's|it is|main|mai|myself) {_OWN_LIFE}(?:{_WHOSE} ){{0,3}}{_CLOSE}\b"
    r"(?! (?:told|said|mein|ke|ko))"
    r"|\b(?:his|her|their|(?:unk|usk|ink|isk)[aei]|(?!mer[aei]\b|apn[aei]\b)[a-z]+ k[aei])"
    rf" (?:elder |younger |older )?{_CLOSE}\b"
    rf"|[.,;!]\s*[a-z]+'s {_CLOSE}\s*(?:here|speaking)?\s*(?:[.,;!]|$)"
    rf"|\b{_CLOSE} of (?!two\b|three\b|four\b|mine\b|an?\b)[a-z]+\b"
    r"|\b(?:wife|husband|son|daughter|father|mother|dad|mom|mum) (?:here|speaking)\b|\bnot me\b"
    r"|[.,;!]\s*(?:the |his |her )?(?:wife|husband|daughter|father|mother|spouse|cousin|relative|biwi|pati|patni)\s*"
    r"(?:here|speaking)?\s*(?:[.,;!]|$)"
    r"|\bi(?: am|'m) (?:his|her|their) [a-z]+\b|\bthis is (?:his|her|their) (?!speaking\b)[a-z]+\b"
)
"""The caller is close to somebody else: "I am his brother", "Arjun's friend", "wife speaking". Naming a relative is not
enough."""
_RELATIVE_IS = (
    rf"\b(?:{_RELATIVES.replace(' ', '|')})(?:(?: is|'s) (?!(?:it|this|that|there|your|the|here with me)\b)"
    r"(?:not |just |currently |still |now )*(?:[a-z]+ing(?<!wedding)|at|in|on|out|away|gone|asleep|busy|unwell|ill|sick"
    r"|dead|here|home|available|with)\b"
    r"| (?:has|had|went|left|will|won't|can't|cannot|does|doesn't|isn't|hasn't|lives|works|stepped|passed|moved"
    r"|handles)\b"
    r"| (?:abhi |toh )*(?:(?:ghar|bahar|office|market|bazaar|dukaan|gaon)(?! (?:pe |par |mein )?hoon)|so rah[aei]"
    r"|soy[aei]|gay[aei]|nahin? (?:hain?|reht[aei]))\b)"
)
""" "My husband is sleeping", "brother is not at home", "papa office gaye hain": a relative as a third person."""
_NOT_HERE = (
    r"(?:^|[.,;!?])\s*(?:but )?(?:(?:is|has|was|just|currently) )+(?:not |just |currently )*"
    r"(?:sleeping|asleep|stepped out|gone|out|away|busy|(?:at )?home|here|available|moved)\b"
    r"|(?:^|[.,;!?])\s*(?:but )?(?:stepped out|gone out|not (?:at home|here|available))\b"
    r"|\b(?:does not|doesn't|no longer|used to) (?:live|lives|work|works|stay|stays)\b"
)
"""Nobody is named, but it is not the speaker: "just stepped out", "does not live here"."""
_ABOUT_SOMEBODY = js.pattern(
    r"\b(?:he|she|him|his|her)(?:'s|'ll|'d)?\b(?! (?:told|said|mentioned|informed)\b)"
    r"|\bthey (?:live|left|moved|are out|are not|aren't)\b"
    rf"|\bthat(?:'s| is) my {_CLOSE}\b"
    rf"|\bmy {_CLOSE}(?: is|'s| has)(?: not| just| currently| at)* "
    r"(?:here|home|available|out|away|gone|left|stepped)\b(?! with me\b)"
    rf"|\bmer[aei] {_CLOSE} hain?\b|\b(?:unk|usk)[aei] (?:phone|mobile|number)\b"
    rf"|{_RELATIVE_IS}|{_NOT_HERE}|\bwoh? (?:[a-z]+ ){{0,2}}(?:gay[aei]|reht[aei]|so rah[aei])\b"
    r"|\bwoh? (?:abhi |toh )*(?:ghar|bahar|office|so rah|nahin? |gay[aei]|yahan|mer[aei] )"
    r"|\bun(?:ko|he|hein|se)\b|\busko\b"
    r"|\b(?:papa|mummy|maa|bhai|behen|beta|beti|pati) (?:abhi )?(?:ghar|bahar|office)(?! (?:pe |par |mein )?hoon)\b"
)
"""The caller speaks about somebody: "he lives here", "my husband is not at home", "woh bahar hai"."""
_IT_IS_ME = js.pattern(
    r"\b(?:it(?:'s| is)|that(?:'s| is)|thats|this is) me\b"
    r"|\b(?:this is|i am|i'm) (?:he|she|him|her)(?: speaking\b|\s*(?:[.,!;]|$))"
    r"|\byou(?:'re| are) (?:speaking|talking) (?:to|with) (?:him|her|me)\b"
    r"|\byou(?:'ve| have)? got me\b|\bthat would be me\b|\byou are\s*[.!]*$"
    r"|\bmain hi\b|\bbol rah[ai] (?:hoon|hu|hun)\b|(?:^|[.,!?;:]|\bhello|\bhi)\s*speaking\s*(?:[.,!;:]|$)"
)
""" "It's me", "you are speaking to him", "Speaking."."""
SAYS_YES = js.pattern(
    r"\b(?:ye(?:s+|a|ah|p)|yup|haan|han|haa|haanji|hanji|ji(?! nahi)|mm-?hmm|that'?s me"
    r"|i(?: am|'m)(?! (?:not|sorry|afraid|unable|looking)\b)|main .{0,80} (?:hoon|bol raha|bol rahi))\b"
    r"|(?:^|[.!?])\s*yah?\b|(?:^|[.,!?;:]|\bhello|\bhi)\s*speaking\s*(?:[.,!;:]|$)"
)
"""Says yes. "I am not Arjun" and "Who is speaking?" do not."""
_AGREES = js.pattern(
    r"^\W*(?:(?:okay|ok|oh|hello|hi|well|please)\W+)*(?:(?:that(?:'s| is)|you(?:'re| are)) )?"
    r"(?:(?:absolutely|quite) )?(?:correct|right|exactly|absolutely|indeed|certainly|definitely|sure|of course|bilkul"
    r"|sahi|affirmative|go (?:ahead|on)|tell me(?! (?:who|what|why|where|your|first))|bol(?:o|iye)|bata(?:o|iye))\b"
)
"""Says yes only as the answer to "am I speaking with ...?"."""
_NOT_YET = js.pattern(
    r"\b(?:hold on|one (?:moment|minute|second|sec)|wait|let me|ek minute|ruk(?:o|iye)|who(?:'s| is| are)?|kaun)\b"
)
_ASKS_WHO = js.pattern(
    r"\b(?:speaking (?:with|to)|talking (?:with|to)|speak (?:with|to)|talk (?:with|to)|se (?:baat|ho rahi))\b"
)

_PUNCTUATION = '.,!?;:()"\u2013\u2014\u2026'
_WORD = js.pattern(rf"[^\s{_PUNCTUATION}]+|[{_PUNCTUATION}]")
_CAPITAL = re.compile("[A-Z][a-z]")
_LETTERS = re.compile("[a-z]{3,}")
_HEARD = re.compile("[a-z]+")
_BOL_RAHA = ("raha", "rahi")
_SPACES = js.pattern(r"\s+")


@dataclass
class _Word:
    low: str
    capital: bool
    title: str
    stop: str = ""
    """The punctuation that follows, "" when the next word belongs to the same phrase."""


def _words_of(text: str) -> list[_Word]:
    out: list[_Word] = []
    title = ""
    for token in _WORD.findall(text):
        low = token.lower()
        if token in _PUNCTUATION or token == "-":
            if out and not title:
                out[-1].stop += token
        elif low in _TITLES:
            title = low
        else:
            out.append(_Word(low, bool(_CAPITAL.match(token)), title))
            title = ""
    return out


def _low(said: Sequence[_Word], i: int) -> str:
    return said[i].low if 0 <= i < len(said) else ""


def _frame_before(said: Sequence[_Word], i: int) -> str | None:
    """The frame that ends just before word `i`."""
    end = i - 1 if _low(said, i - 1) == "hi" and said[i - 1].stop == "" else i  # "main hi Arjun hoon"
    for frame in _FRAMES:
        start = end - len(frame)
        if start >= 0 and all(said[start + k].low == word and not said[start + k].stop for k, word in enumerate(frame)):
            return " ".join(frame)
    return None


def _speaks_after(said: Sequence[_Word], i: int) -> str:
    """The word after a name that says this person speaks: "here", "speaking", "hoon", "bol" (raha hoon), "side"."""
    at = i + 1
    if _low(said, at) == "hi" and not said[at].stop:
        at += 1
    if said[i].stop or at >= len(said):
        return ""
    after = said[at]
    if after.low == "bol":
        return "bol" if not after.stop and _low(said, at + 1) in _BOL_RAHA and _low(said, at + 2) != "hai" else ""
    if after.low == "this" and _low(said, at + 1) == "side":
        return "side"
    return after.low if after.low in _FOLLOWS and "?" not in after.stop else ""


def _read_names(
    text: str, customer_name: str, heard: frozenset[str]
) -> Literal["customer", "somebody else", "about"] | None:
    """What the words around the names say. "about": somebody speaks about the customer."""
    own = [w for w in _SPACES.split(customer_name.lower()) if w]
    said = _words_of(text)
    if said and all(w.low in own and "?" not in w.stop for w in said):
        return "customer"  # "Arjun Mehta."

    def is_name(i: int) -> bool:
        low = said[i].low
        return low not in own and low not in _NOT_A_NAME and (said[i].capital or low in _NAMES)

    found: Literal["somebody else", "about"] | None = None
    customer = False
    skip = 0
    for i, first in enumerate(said):
        if i < skip:
            continue
        named = is_name(i)
        unknown = (
            first.low not in own
            and first.low not in _NOT_A_NAME
            and bool(_LETTERS.fullmatch(first.low))
            and not _NOT_A_NAME_END.search(first.low)
        )
        if not named and not unknown and first.low not in own and not first.low.endswith("'s"):
            continue  # says nothing about who speaks
        frame = _frame_before(said, i)
        strong = frame is not None and frame not in _WEAK_FRAMES
        before = said[i - 1].low if i and not said[i - 1].stop else ""
        speaks = _speaks_after(said, i)
        if own and first.low == own[0]:
            end = i
            while not said[end].stop and _low(said, end + 1) in own[1:]:
                end += 1
            after = "" if said[end].stop else _low(said, end + 1)
            asks = "?" in said[end].stop
            spoken_to = (
                before in ("to", "with")
                and _low(said, i - 2) in ("speaking", "talking")
                and _low(said, i - 3) in ("are", "you're")
            )
            speaks_or_is_named = _low(said, end + 2) == "speaking" or (
                _low(said, end + 2) == "my" and _low(said, end + 3) == "name"
            )
            third = not frame and after in _THIRD_PERSON and not (after == "is" and speaks_or_is_named)
            skip = end + 1
            if spoken_to and not asks:
                customer = True
            elif frame and ((after and is_name(end + 1)) or after in _ABOUT_AFTER):
                found = "somebody else"  # another surname, "main Arjun ka dost"
            elif before in _ABOUT_BEFORE or before.endswith("n't") or after in _ABOUT_AFTER:
                found = found or "about"
            elif third:
                found = "somebody else"  # "Arjun toh office gaya hai"
            elif not asks and (frame or (before != "is" and _speaks_after(said, end))):
                customer = True
        elif len(own) > 1 and first.low == own[-1] and (frame or speaks) and "?" not in first.stop:
            # "Mehta here", "Mr. Mehta speaking"; but "Sunita Mehta speaking" is somebody else, and "Mrs. Mehta" may be.
            if not frame and before and before not in _NOT_A_NAME:
                found = "somebody else"
            elif first.title not in ("mrs", "ms", "miss", "smt"):
                customer = True
        elif first.low.endswith("'s") and ((own and first.low[:-2] == own[0]) or (strong and first.capital)):
            found = found or "about"
        else:
            after = "" if first.stop else _low(said, i + 1)
            stop = next((w.stop for w in said[i : i + 4] if w.stop), "")
            asks = "?" in stop  # "This is Sunrise Finance?"
            alone = not after or bool(speaks) or after in ("from", "hai")
            introduced = (
                strong
                and not asks
                and after not in _ABOUT_AFTER
                and (named or (unknown and frame in _NAME_FRAMES and alone))
            )
            # "It's me, Kavita.", "Mehta here, Rohan Mehta.", "Rohan is at home": another person, whatever else is said.
            if i and not before and own and named and first.low not in heard and "?" not in first.stop:
                surname_next = len(own) > 1 and after == own[-1]
                ends = not after or surname_next or after in _THIRD_PERSON
                new_sentence = any(mark in said[i - 1].stop for mark in ".!?")
                if ends and (first.low in _NAMES or not new_sentence or surname_next):
                    found = "somebody else"
            if introduced or (speaks and named) or (unknown and speaks in ("speaking", "bol")):
                if not own:
                    return "somebody else" if found else "customer"
                found = "somebody else"
    return found if found == "somebody else" or not customer else "customer"


def asks_who(bot_text: str, customer_name: str) -> bool:
    """The bot's message asks who is on the line, so that "Correct." or "Sure, go ahead." answers it."""
    low = bot_text.lower()
    if "?" not in low:
        return False
    names = _SPACES.split(customer_name.lower())
    return bool(_ASKS_WHO.search(low)) or any(name and name in low for name in names)


def who_speaks(
    text: str, customer_name: str, *, asked: bool, bot_text: str = ""
) -> Literal["customer", "somebody else", "yes"] | None:
    """ "customer": the caller gives the customer's own name, "This is Arjun", "Mehta here", "main Arjun".
    "somebody else": another name, or somebody close to the customer or speaking about them.
    "yes": a plain yes; `asked` says that the bot had just asked who it is, so "Correct." is a yes too.
    `bot_text`: what the bot said before, so that "Yes, Priya" can be the bot's own name.
    Without a known customer name, any name counts as the customer's."""
    text = text.replace("\u2019", "'")
    name = _read_names(text, customer_name, frozenset(_HEARD.findall(bot_text.lower())))
    if name == "somebody else" or _RELATED.search(text):
        return "somebody else"
    # "You are speaking to him" is the caller; every other "him" is somebody else.
    if _ABOUT_SOMEBODY.search(_IT_IS_ME.sub(" me ", text)):
        return "somebody else"
    if name == "customer":
        return "customer"
    if _IT_IS_ME.search(text):
        return "yes"
    if name == "about":
        return "somebody else"
    agrees = asked and _AGREES.search(text) and not _NOT_YET.search(text)
    return "yes" if SAYS_YES.search(text) or agrees else None
