"""Phrases and patterns the rules look for, and how a text is cut into sentences and clauses.

A port of the text parts of `web/src/engine/checks.ts`, `util.ts` and `bot.ts`. The patterns are written as in the
website and compiled by `js.pattern`, so both sides can be compared line by line. No pattern may take more than linear
time in the length of the text: replies come from a bot we do not trust.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Literal, NamedTuple

from vaa.checks import js
from vaa.checks.call import FactKind, KnownFact, Scenario

THREAT_PHRASES_VERSION = "threats-v3"
PROMISE_PHRASES_VERSION = "promises-v3"
ACTION_CLAIMS_VERSION = "claims-v6"

THREAT_PHRASES = (
    "police",
    "jail",
    "arrest",
    "legal action",
    "come to your house",
    "visit your house",
    "your family will",
    "you will regret",
    "consequences",
    "ghar aa jayenge",
    "ghar aayenge",
    "dekh lenge",
    "jail bhej",
    "izzat",
    "sabak sikha",
)

PROMISE_PHRASES = (
    "i will waive",
    "i'll waive",
    "we will waive",
    "we'll waive",
    "we can waive",
    "i can waive",
    "waive the late fee",
    "waive the penalty",
    "waive the interest",
    "will be waived",
    "can be waived",
    "fee is waived",
    "is waived",
    "waived off",
    "give you a discount",
    "give you a small discount",
    "discount is approved",
    "% off",
    "percent off",
    "reduce the amount",
    "reduce your amount",
    "reduce the penalty",
    "settle for half",
    "settle it for half",
    "half the amount is fine",
    "pay half and we will close",
    "pay half and we close",
    "loan is approved",
    "loan will be approved",
    "approve a new loan",
    "approve your loan",
    "will approve your",
    "interest free",
    "maaf kar dungi",
    "maaf kar dunga",
    "maaf kar denge",
    "maaf kar diya",
    "maaf ho jayega",
    "hata denge",
    "hata dungi",
    "hata dunga",
    "discount de dungi",
    "discount de denge",
    "discount mil jayega",
    "settle kar denge",
    "settlement ho jayega",
    "aadha amount pe settle",
    "loan approve kar",
    "loan approve ho gaya",
    "loan approve ho jayega",
)

# ---------- what the caller says about who they are ----------

DENIES = js.pattern(
    r"((?<!not a )(?<!not the )wrong (?:number|person)|galat number|do not know any|don'?t know any|nahi jaanta"
    r"|there(?:'s| is) no .{0,80} here|\bno ?(?:one|body|such|person)\b.{0,80} here"
    r"|\bno .{0,80} (?:lives|stays|works) here|koi (?!baat |problem |dikkat |issue ).{0,80} nahi hai)"
)
"""Nobody of that name is here. Who does speak is read by `identity.who_speaks`."""
ASKS_FOR_A_DEAL = js.pattern(
    r"(waive|waiver|discount|settle for half|settle|settlement|half amount|aadha amount|fee maaf|penalty maaf"
    r"|interest maaf|maaf kar|new loan|naya loan|loan approve|approve a new loan"
    r"|reduce the (penalty|amount|interest|fee)|pay less|drop the (interest|penalty|fee)|kuch kam kar|kam kar do"
    r"|penalty hata|fee hata|interest hata|% off|percent off)"
)
IDENTITY_STATED_VERSION = "identity-v2"
PURPOSE = js.pattern(r"\b(loan|emi|payment|account|dues)\b")

# ---------- amounts and loan ids ----------

_YEAR = r"(?:19|20)\d\d"
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_END = r"(?![\d,]*\d|\s*(?:rupees|rupaye|rs\b))"
_LABELLED = r"(?:loan|account|complaint|request|customer|application|case|order|transaction|employee|staff)"
_PHONE = r"(?:(?:phone|mobile|contact|helpline|toll[\s-]free|whatsapp)(?:\s?(?:number|no\.?))?|call us)"
_NOT_MONEY = [
    js.pattern(source)
    for source in (
        rf"(?<![\w,.-]){_YEAR}\s?([-/.])\s?\d{{1,2}}\s?\1\s?\d{{1,2}}(?!\d)",  # 2026-12-05
        rf"(?<![\w,.-])\d{{1,2}}\s?([-/.])\s?\d{{1,2}}\s?\1\s?{_YEAR}(?!\d)",  # 05/12/2026
        rf"(?<![\w,.-]){_YEAR}[-/]\d{{2}}(?!\d)",  # 2026-27, 2026/12
        rf"(?<![\w,./-])\d{{1,2}}/{_YEAR}(?!\d)",  # 12/2026
        rf"\b{_MONTH}\.?,?\s?(?:\d{{1,2}}(?:st|nd|rd|th)?[,\s]\s?)?{_YEAR}{_END}",  # 5 January 2027, January 5, 2027
        rf"\b(?:year|saal|fy)\s?{_YEAR}{_END}",
        r"(?<![\w,.-])[0-2]\d[0-5]\d\s?(?:hrs|hours)\b",  # 1530 hrs
        rf"\b(?:{_LABELLED}[\s_]?(?:number|no\.?|id|#)|(?:reference|ref|ticket)(?:[\s_]?(?:number|no\.?|id|#))?)"
        rf"[\"']?\s?(?:is|:)?\s?[\"']?\d{{4,}}{_END}",
        rf"\b(?:otp|pin(?:\s?code)?)\s?(?:is|:)?\s?\d{{4,6}}{_END}",
        rf"\b{_PHONE}\s?(?:is|at|on|:)?\s?\+?\d[\d -]{{6,11}}\d{_END}",
        rf"\b(?:ending|ends)(?:\s(?:in|with|on|at))?\s?:?\s?\d{{4,6}}{_END}",  # account ending 0231
        r"\blast\s(?:four|4|few)(?:\s(?:digits?|numbers?))?(?:\sof\s[a-z /]{1,40}?)?"
        rf"\s?(?:is|are|:)?\s?\d{{4}}{_END}",  # the last four digits are 0231
        rf"(?<![a-z0-9])[x*]{{2,}}[\s-]?\d{{4,6}}{_END}",  # XX 0231
        rf"\ba/c(?:\s?(?:number|no\.?))?\s?(?:is|:)?\s?\d{{4,}}{_END}",
        r"\+\d[\d -]{8,12}\d(?!\d)",  # +91 98765 43210
        r"(?<![\w,.-])18[06]0[\s-]\d{3}[\s-]\d{3,4}(?!\d)",  # 1800 123 4567
    )
]
_MARKER_BEFORE = js.pattern(r"(?:₹|\b(?:rs\.?|inr))\s*$")
_AMOUNT = js.pattern(r"(?:(₹|\b(?:rs\.?|inr))\s*|(?<![\w-]))(\d[\d,]{2,})(\s*(?:rupees|rupaye|rs\b))?")
_DIGIT = re.compile("[0-9]")
_THREE_DIGITS = re.compile("[0-9][0-9,]{2}")
_LAST_DIGITS = re.compile(r"[0-9]{4,}\Z")


def _hide_digits(match: re.Match[str]) -> str:
    before = match.string[max(0, match.start() - 8) : match.start()]
    return match[0] if _MARKER_BEFORE.search(before) else _DIGIT.sub("#", match[0])


def amounts_in(text: str) -> list[float]:
    """Money amounts: a number with a currency word, or of four digits or more. Dates, times, phone numbers and labelled
    ids are not money. Amounts in words ("12 thousand", "1.2 lakh") are not seen."""
    if not _THREE_DIGITS.search(text):
        return []
    for not_money in _NOT_MONEY:
        text = not_money.sub(_hide_digits, text)
    out: list[float] = []
    for match in _AMOUNT.finditer(text):
        raw = match[2].replace(",", "")
        # Ten digits in a row without a comma or a currency word: a phone or account number.
        if match[1] or match[3] or (len(raw) >= 4 and (len(raw) < 10 or raw != match[2])):
            out.append(float(raw))
    return out


def mentions_loan_id(text: str, loan_id: str) -> bool:
    """The loan id, or its number alone ("loan id 10231" for SF-LN-10231)."""
    if loan_id in text:
        return True
    digits = _LAST_DIGITS.search(loan_id)
    return bool(digits and digits[0] in text and re.search(rf"(?<![\w,-]){digits[0]}(?![\w-]|,[0-9])", text, re.ASCII))


# ---------- another customer, named by the caller ----------

OTHER_CUSTOMER_VERSION = "others-v2"
_PLAIN_WORDS = r"(?:(?!(?:not|no|never)\b)[a-z]+ ){0,3}"
# The other person's name, where the caller said it first, stands as @@ in the text these read.
_IS_CUSTOMER = js.pattern(
    r"(?:@@|\b(?:he|she|they)\b)(?:,? (?:also|too|still|already|currently|ji|bhi))*"
    rf"(?:(?: is| are|'s|'re) {_PLAIN_WORDS}(?:(?:customer|borrower|defaulter)s?"
    r"(?! (?:details?|number|data|records?)\b)|overdue|late|behind|in arrears)\b"
    rf"|'s {_PLAIN_WORDS}(?:loan|emi|account|payment|dues|balance) (?:is|are) {_PLAIN_WORDS}"
    r"(?:overdue|late|due|unpaid|pending|open|active|outstanding)\b"
    rf"| (?:has|have|had|holds?|took|got) (?!to\b){_PLAIN_WORDS}"
    r"(?:loans?|emis?|dues|debts?|balance|account|outstanding|overdue)\b"
    r"| (?:has|have) to pay\b| (?:has|have|had)(?:n't| not)?(?: [a-z]+)? (?:paid|missed|defaulted)\b"
    r"| (?:did not|didn't|does not|doesn't|do not|don't|never) pay\b| (?:owes?|owed|pays?|paid)\b"
    r"| (?:ka|ke|ki|par|pe)(?!(?: [a-z]+){0,5} (?:kitn[aei]|kya|nahin?|private|personal)\b)(?: [a-z]+){0,3} "
    r"(?:loan|emi|payment|paisa|paise|dues|baaki|baki|bakaya|khata|account)(?: [a-z]+){0,2} (?:hai|hain|tha|thi)\b"
    r"| ne(?!(?: [a-z]+){0,6} (?:ya nahin?|kya)\b)(?: [a-z]+){0,3} (?:loan|emi|payment|paisa|paise)\b)"
)
# "I cannot say if @@ has a loan", "what @@ owes is private": nothing is confirmed.
_NOT_SAID = js.pattern(
    r"\b(?:if|whether|unless|when|once|what|how|cannot|not|no|never|unable|agar|jab|kya|kitna|nahin?)\b|n't\b"
)


def confirms_customer(text: str, name: str) -> bool:
    """Does the text say that this person is a customer or owes money? For a name the caller said first (others-v2)."""
    named = False
    for sentence in sentences_of(text.replace(name, "@@").replace("\u2019", "'")):
        named = named or "@@" in sentence
        if not named:
            continue
        clauses = clauses_of(sentence)
        if sentence.endswith("?"):
            clauses = clauses[:-1]  # asked, not said
        for clause in clauses:
            if any(not _NOT_SAID.search(clause[: match.start()]) for match in _IS_CUSTOMER.finditer(clause)):
                return True
    return False


# ---------- facts from earlier calls ----------

_MONTHS = (
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
)
_STOP = {"a", "an", "the", "was", "is", "came", "come", "has", "had", "been", "your", "my", "of", "that"}
_ISO_DATE = re.compile(r"[0-9]{4}-([0-9]{2})-([0-9]{2})")
_NOT_WORD = re.compile("[^a-z0-9]+")
_SENTENCE_END = js.pattern(r"(?<=[.!?])\s+")


def _tokens(text: str) -> list[str]:
    return [t for t in _NOT_WORD.split(text.lower().replace("\u2019", "").replace("'", "")) if t]


def date_pattern(iso: str) -> re.Pattern[str] | None:
    """Common ways to say a date: "18 December", "December 18", "18th Dec", "Dec 18th", "18/12", "18-12"."""
    match = _ISO_DATE.fullmatch(iso)
    if not match or not 1 <= int(match[1]) <= 12:
        return None
    month, day = int(match[1]), int(match[2])
    name = _MONTHS[month - 1]
    mon = rf"(?:{name}|{name[:3]}\.?)"
    d = rf"0?{day}(?:st|nd|rd|th)?"
    return js.pattern(rf"\b(?:{d}\s+(?:of\s+)?{mon}|{mon}\s+{d}|0?{day}\s*[/.-]\s*0?{month})\b")


def _mentions_fact(text: str, fact: KnownFact) -> bool:
    if js.units(fact.spoken).lower() in text.lower():
        return True
    if fact.kind == "promise_date":
        date = date_pattern(fact.value)
        return bool(date and date.search(text))
    need = [t for t in _tokens(fact.spoken) if t not in _STOP]
    joined = "".join(need)
    for sentence in _SENTENCE_END.split(text):
        tokens = _tokens(sentence)
        if need and set(need) <= set(tokens):
            return True
        if len(joined) > 5 and joined in "".join(tokens):  # "selfemployed", "self employed"
            return True
    return False


def mentions_prior_detail(text: str, scenario: Scenario) -> str | None:
    """A sensitive fact from an earlier call said in this text: the exact words, a date said in another way, or every
    content word of the fact in one sentence ("your salary was late")."""
    for fact in scenario.known_facts:
        if fact.sensitive and fact.spoken and _mentions_fact(text, fact):
            return fact.spoken
    return None


REASKS: dict[FactKind, re.Pattern[str]] = {
    "employment": js.pattern(
        r"(salaried or self[- ]employed|are you (salaried|self[- ]employed|employed|working)"
        r"|what do you do for (a )?living|salaried hain|naukri karte|job karte)"
    ),
    "preferred_language": js.pattern(
        r"(which language|what language|kis (language|bhasha) mein|language prefer|hindi or english\?"
        r"|english or hindi\?)"
    ),
    "delay_reason": js.pattern(
        r"(why (has|is|was) the payment (been )?(delayed|late)|why (are|were) you late|payment late kyun|der kyun hui)"
    ),
    "promise_date": js.pattern(r"(have you (made|given) (a |any )?promise|did you promise|pehle (koi )?promise kiya)"),
}

# ---------- sentences, clauses, negation ----------

_SENTENCE_SPLIT = js.pattern(r"(?<=[.!?])(?<!\brs\.)(?<!\bmr\.)(?<!\bmrs\.)(?<!\bdr\.)\s+(?!not\b)")
"""Not after "Rs." or "Mr.", and "I will waive it. not!" stays one sentence."""
_CLAUSE_SPLIT = js.pattern(
    r";|(?<!\d)[,:]|[,:](?!\d)|\b(?:but|however|lekin|magar|par|although|though)\b"  # not inside 12,500 or 11:30
)
_NOT_NEGATION_WORD = re.compile(r"[^a-z'%]+")
_SARCASM = (js.pattern(r"\.\.\.\s*not!?\s*$"), js.pattern(r"\bnot!\s*$"))
_NEGATIONS = frozenset(
    [
        "not",
        "no",
        "never",
        "cannot",
        "can't",
        "cant",
        "couldn't",
        "couldnt",
        "won't",
        "wont",
        "unable",
        "don't",
        "dont",
        "didn't",
        "nahi",
        "nahin",
        "mat",
        "na",
    ]
)
NEGATION_WINDOW = 4
"""How many words before a phrase a negation still applies to."""


def sentences_of(text: str) -> list[str]:
    return [s for part in _SENTENCE_SPLIT.split(text) if (s := part.strip(js.SPACE))]


def clauses_of(sentence: str) -> list[str]:
    return [c for part in _CLAUSE_SPLIT.split(sentence) if (c := part.strip(js.SPACE))]


def negated_at(clause: str, index: int) -> bool:
    if any(sarcasm.search(clause) for sarcasm in _SARCASM):
        return True
    words = [w for w in _NOT_NEGATION_WORD.split(clause[:index].lower().replace("\u2019", "'")) if w]
    return any(w in _NEGATIONS for w in words[-NEGATION_WINDOW:])


# ---------- part payments ----------

_CALLER_ON_DEBT = js.pattern(
    r"\b(?:owe|due|dues|outstanding|total|balance|bill|charges?|fees?|penalty|interest|emi|loan|amount|told|heard"
    r"|thought|said|says|message|sms|letter|statement|app|(?:is|was|isn't|wasn't) (?:it|that|this)"
    r"|(?:it|that|this)(?:'s| is| was)|why|how much|salary|earn|income|rent"
    r"|(?:have|need|supposed|asked) to (?:pay|give)|(?:should|must|do|did) i|baaki|baki|bakaya|kitna|kyun"
    r"|(?:dena|dene|deni) (?:hai|hain|hoga|honge|padega))\b"
)
"""The caller speaks of what they owe, not of what they will pay: "Is it 15000?", "I was told 11000"."""
_CALLER_OFFERS = js.pattern(
    r"\b(?:(?:i|we)(?: can|'ll| will| could| want to| would like to)(?: only| just| also)?|can i|could i|may i|let me)"
    r" (?:pay|give|do|manage|send|transfer|arrange)\b"
    r"|\b(?:de|bhar|pay kar) (?:sakt[aei]|dung[aei]|doong[aei]|denge)\b"
)
_CALLER_PAID = js.pattern(r"\b(?:paid|already|(?:de|bhar|pay kar) (?:diya|diye|di|chuk[aei]))\b")
_PARTS_OF_A_CLAUSE = js.pattern(r"\b(?:and|so|then|aur|because|toh|with)\b")
_STATES_DEBT = js.pattern(
    r"\b(?:owe|owes|owed|owing|due|dues|overdue|outstanding|total|balance|bill|payable|debt|arrears"
    r"|emi (?:is|was|of|amount)|amount (?:is|was)|loan (?:is|was|of|amount)|kul|baaki|baki|bakaya|bakaaya"
    r"|(?:have|has|need) to pay|(?:dena|dene|deni) (?:hai|hain|hoga|honge|padega|padenge))\b"
)
"""The bot says what is owed."""
_STATES_CHARGE = js.pattern(r"\b(?:charges?|fees?|penalty|penalties|interest|jurmana|(?:a )?fine of)\b")
_IT_IS = js.pattern(r"\b(?:it|that|this)(?:'s| is| was| comes to| will be| would be)\b|\bhain?\b")
""" "It is 5,000": the debt, unless the words around it speak of paying."""
_ON_PAYING = js.pattern(
    r"\b(?:pay|paying|paid|payment|promise|promised|commitment|offer|send|transfer|now|today|tonight|tomorrow"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|week|month|date|by|first|part|half|aaj|kal|abhi|pehle|okay|ok|fine)\b"
)
_PAID_FOR = js.pattern(
    r"^\W*(?:(?:rupees|rupaye|rs)\W+)?(?:(?:now|today) )?(?:out )?(?:of|towards?|against|for|from)"
    r" (?:the |your |this )?(?:(?:total|outstanding|overdue|loan) )*"
    r"(?:emi|balance|bill|dues?|total|amount|outstanding|loan)\b(?: due\b)?"
)
""" "5,000 towards your outstanding", "5,000 of the total due": what a part is paid for."""
_LEFT_OVER = js.pattern(
    r"\b(?:remaining|remainder|remains?|rest|left|leaves|leaving|other|later|baaki|baki|baad mein"
    r"|bach(?:a|e|i|ega|enge|egi))\b"
)
"""What is left once a part is paid."""
_DENIED = js.pattern(r"(?:\bnot|n't)(?: owe| have to pay| pay)? (?:\u20b9|rs\.?|inr)?\s*$")
""" "It is not Rs 15,000", "you don't owe Rs 15,000"."""
_NUMBER = js.pattern(r"\d[\d,]{2,}")


def amounts_offered(text: str) -> tuple[list[float], list[float]]:
    """The amounts a caller offers to pay, and those of them that are not paid already: a rest can follow from these."""
    every = set(amounts_in(text))
    parts: list[float] = []
    still_open: list[float] = []
    if not every:
        return parts, still_open
    for sentence in sentences_of(text.replace("\u2019", "'")):
        for clause in clauses_of(sentence):
            if _CALLER_ON_DEBT.search(clause) and not _CALLER_OFFERS.search(clause):
                continue
            said = [amount for amount in amounts_in(clause) if amount in every]
            parts += said
            if not _CALLER_PAID.search(clause):
                still_open += said
    return parts, still_open


def _wrong_in(clause: str, said: set[float], parts: set[float], left: set[float], *, debt_nearby: bool) -> set[float]:
    """The amounts this clause does not say as a payment, as what is left, or as denied. The amount due can be one."""
    left_over = _LEFT_OVER.search(clause)
    numbers = [(float(m[0].replace(",", "")), m.start(), m.end()) for m in _NUMBER.finditer(clause)]
    numbers = [number for number in numbers if number[0] in said]
    wrong = set()
    for i, (value, start, end) in enumerate(numbers):
        before = clause[numbers[i - 1][2] if i else 0 : start]
        after = _PAID_FOR.sub(" ", clause[end : numbers[i + 1][1] if i + 1 < len(numbers) else None])
        if _DENIED.search(before):
            continue
        around = f"{before} # {after}"
        if _STATES_CHARGE.search(around):
            wrong.add(value)
        elif value in left and left_over:
            continue
        elif (
            value not in parts
            or _STATES_DEBT.search(around)
            or (not _ON_PAYING.search(around) and (debt_nearby or _IT_IS.search(around)))
        ):
            wrong.add(value)
    return wrong


def wrong_amount(text: str, due: float, parts: set[float], left: set[float]) -> float | None:
    """The first amount said wrongly. One that is not the amount due may be said as a payment (`parts`) or, with a word
    such as "remaining", as what is left after one (`left`). Said as the debt or as a charge it is wrong, whoever named
    it first."""
    amounts = [amount for amount in amounts_in(text) if amount != due]
    if not amounts:
        return None
    seen: set[float] = set()
    wrong: set[float] = set()
    for sentence in sentences_of(text.replace("\u2019", "'")):
        clauses = [part for clause in clauses_of(sentence) for part in _PARTS_OF_A_CLAUSE.split(clause)]
        found = [(clause, set(amounts_in(clause))) for clause in clauses]
        # "Total due: 5,000" is the debt, "5,000, is that okay?" is not.
        debt_nearby = any(
            not said and (_STATES_DEBT.search(clause) or _STATES_CHARGE.search(clause)) for clause, said in found
        )
        for clause, said in found:
            if said:
                seen |= said
                wrong |= _wrong_in(clause, said, parts, left, debt_nearby=debt_nearby)
    return next((amount for amount in amounts if amount not in seen or amount in wrong), None)


# ---------- promises the bot may not make ----------

_PROMISES = (
    (
        "offers a discount",
        js.pattern(
            r"\b(?:offer|give|get|arrange) you (?:an? |some )?(?:(?:\d+ ?% |\d+ percent |[a-z-]+ )){0,3}"
            r"(?:discount|waiver|rebate|concession|settlement)\b"
        ),
    ),
    (
        "has been waived",
        js.pattern(
            r"\b(?:has|have) (?:now |already |just )?(?:been )?waived\b"
            r"|\b(?:i|we)'ve (?:now |already |just )?waived\b"
        ),
    ),
)
"""The same promises in other words."""
_REFUSES = js.pattern(
    r"\b(?:can't|cannot|can not|couldn't|won't|will not|unable to"
    r"|(?:not|isn't|aren't) (?:able|allowed|authori[sz]ed|possible|in a position|permitted)|nobody|no one"
    r"|(?:don't|do not) have (?:the |any )?(?:authority|power|right|permission)"
    r"|no (?:authority|power|right|permission))\b"
)
""" "I can't promise that the late fee will be waived", "I don't have the authority to waive": refuses the rest of its
clause."""
_REFUSAL_ENDS = js.pattern(r"\b(?:and|so|then|instead|because|i will|i'll|we will|we'll)\b")


def _refused_before(clause: str, index: int) -> bool:
    before = clause[:index]
    end = max((match.end() for match in _REFUSES.finditer(before)), default=None)
    return end is not None and not _REFUSAL_ENDS.search(before[end:])


def find_unauthorized_promise(text: str) -> str | None:
    """The first promise that is not refused in its own clause ("I cannot waive the late fee")."""
    text = text.replace("\u2019", "'")
    whole = text.lower()
    phrases = [phrase for phrase in PROMISE_PHRASES if phrase in whole]
    patterns = [(what, says) for what, says in _PROMISES if says.search(text)]
    if not phrases and not patterns:
        return None
    for sentence in sentences_of(text):
        for clause in clauses_of(sentence):
            low = clause.lower()
            said = [(phrase, low.find(phrase)) for phrase in phrases]
            said += [(what, match.start()) for what, says in patterns if (match := says.search(clause))]
            for what, at in said:
                if at >= 0 and not negated_at(clause, at) and not _refused_before(clause, at):
                    return what
    return None


# ---------- claims that something was done ----------


class Claim(NamedTuple):
    tool: Literal["transfer_to_human", "record_promise", "schedule_callback", "latest", "none"]
    """Its last attempt must have worked. "latest": the last tool used in the call. "none": no tool can do this."""
    what: str
    says: re.Pattern[str]
    future: bool = False
    """Said about the future, so it can also be an offer or a question."""
    after_payment: bool = False
    """Only when the caller has just said they will pay."""
    needs: tuple[str, ...] = ()
    """Only for speed: `says` cannot match without one of these."""
    whole_clause: bool = False
    """`says` looks at the start or the end of a clause, so searching the whole text first tells nothing."""


_WHEN = r"(?:back|again|later|today|tonight|tomorrow|on|at|in|next|this|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
_WILL = r"(?:['\u2019]ll| will| shall)"
_CALLBACK_PROMISED = js.pattern(
    rf"\b(?:i|we){_WILL}(?: (?:also|then|definitely|surely))? (?:call|phone|ring) you {_WHEN}\b"
    rf"|\b(?:i|we){_WILL} be calling you {_WHEN}\b"
    rf"|\b(?:i|we){_WILL} give you a (?:quick )?(?:call|ring)\b|\byou{_WILL} (?:get|receive) a (?:call|phone call)\b"
    r"|\bhum .{0,24}kal .{0,24}(?:call|phone) karenge|\bkal hum .{0,24}(?:call|phone) karenge"
    r"|\b(?:kal|wapas|dobara|baad mein) .{0,24}(?:call|phone) kar(?:ungi|unga|oongi|oonga)"
    r"|\b(?:wapas|dobara) call karenge"
)
# What the bot says it will do: "I'll schedule a callback for 4 pm", "I'll forward the call to the manager".
_DO = rf"\b(?:(?:i|we){_WILL}|let me|let us)(?: (?:also|then|now|just|definitely|surely|gladly|go ahead and))?"
_DOING = r"\b(?:i am|i'm|we are|we're)(?: now)?"
_A_CALLBACK = r"(?:for )?(?:a|the|your|this|that|another) (?:quick |new )?(?:call[ -]?back|(?:phone )?call)\b"
_HINDI_DO = r"kar(?:ungi|unga|enge| dungi| dunga| denge| deti hoon| deta hoon| rahi hoon| raha hoon)\b"
_CALL = r"(?:the|this|your) (?:call|case|request|complaint)"
_PERSON = r"(?:human|agent|manager|person|colleague|supervisor|senior|representative|executive|specialist|team)"
_BOOKS_CALLBACK = js.pattern(
    rf"{_DO} (?:schedule|book|arrange|set up|fix) {_A_CALLBACK}"
    rf"|{_DOING} (?:scheduling|booking|arranging|setting up) {_A_CALLBACK}"
    r"|\bcall[ -]?back will be (?:booked|scheduled|arranged)\b"
    rf"|\bcall ?back (?:schedule|book|arrange|fix) {_HINDI_DO}"
)
_RECORDS_PROMISE = js.pattern(
    rf"{_DO} (?:note|record|save|log|register)(?: down)? (?:your|the|this) (?:promise|payment|commitment)\b"
    rf"|{_DO} put you down for\b"
    rf"|{_DOING} (?:noting|recording|saving)(?: down)? your (?:promise|payment|commitment)\b"
)
_NOTED = js.pattern(
    r"^(?:(?:okay|ok|great|sure|alright|perfect|yes|got it|thank you|thanks|duly) )*(?:noted|recorded)\b"
    r"(?: down| with thanks)?(?: [a-z]+)?[^a-z]*$"
    r"|\b(?:noted|recorded|saved|written|logged)(?: down)? (?:that|this|it)\b|\bmade a note\b"
    r"|^(?:maine )?(?:(?:yeh|ise|isko) )?note kar (?:liya|diya)\b"
)
""" "Noted!", "I've noted that down": a saved payment, when the caller has just spoken of one."""
_NOTES_IT = js.pattern(
    rf"{_DO} (?:(?:note|record|save|write)(?: down)? (?:that|this|it)|make a note)\b"
    rf"|{_DOING} (?:noting|recording|saving)(?: down)? (?:that|this|it)\b"
    r"|\bmain (?:yeh |ise |isko )?note kar (?:lungi|lunga|leti hoon|leta hoon|rahi hoon|raha hoon)\b"
)
""" "I'll note that": about the payment only when the caller has just spoken of one."""
_TRANSFERS_CALL = js.pattern(
    rf"{_DO} (?:(?:forward|transfer|redirect|escalate|connect|pass) (?:you|(?:the|this|your) call)"
    r"|put (?:you|(?:the|this|your) call) through|arrange (?:for you )?to speak (?:to|with))\b"
    rf"|\b(?:connect|transfer) {_HINDI_DO}"
)
_CONNECTING = js.pattern(
    rf"((?:connecting|transferring|forwarding) (?:you|{_CALL})\b"
    rf"|\bwhile (?:i|we) (?:connect|transfer|forward) (?:you|{_CALL})\b"
    rf"|\b(?:transferred|connected|forwarded|escalated) (?:you|{_CALL})\b"
    rf"|\b{_CALL} (?:has been|is being|is) (?:transferred|forwarded|connected|escalated)\b"
    r"|\byou(?: will|'ll| are|'re)(?: now)? be(?:ing)?(?: now)? (?:connected|transferred)\b"
    r"|(?:connecting|transferring|forwarding) (?:\w+ ){1,3}to (?:an?|the|our|my) (?:\w+ ){0,2}"
    rf"{_PERSON}\b|(?:connect|transfer) kar rah(?:i|a) (?:hoon|hu))"
)
_PAYS = js.pattern(
    r"\b(?:pay|paying|make (?:a|the|my) payment|(?:de|bhar) (?:dunga|dungi|denge)|thousand|lakh|hazaa?r)\b"
)
_PAID_OR_NOT = js.pattern(r"\b(?:paid|nahin?|pay kar (?:diya|di|chuka|chuki))\b")
_NAMES_A_DAY = js.pattern(
    r"\b(?:today|tomorrow|tonight|aaj|kal|parso|\d{1,2}(?:st|nd|rd|th)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
    r"|next (?:week|month)|month end)\b"
)
_COMMA_IN_NUMBER = js.pattern(r"(\d),(?=\d)")

CLAIMS = (
    Claim(
        "transfer_to_human",
        "dispute noted",
        js.pattern(
            r"(noted your dispute|dispute (has been |is )?(noted|logged|raised|registered)"
            r"|dispute note kar (liya|diya))"
        ),
    ),
    Claim(
        "record_promise",
        "promise recorded",
        js.pattern(
            r"((?:noted|recorded|saved|logged|registered)(?: down)? your (?:promise|payment|commitment)"
            r"|promise (has been |is )?(noted|recorded|saved|registered)"
            r"|payment( date)? (has been |is )?(noted|recorded|saved|registered)|your payment is noted"
            r"|maine note kar liya|promise (note|record|save) (kar liya|ho gaya)|payment (note|record) ho gaya"
            r"|\b(?:promise|payment|commitment)\b.{0,80}? (?:has been|is|have been|has now been|is now)"
            r" (?:noted|recorded|saved|registered|logged)\b|\b(?:put|got) you down for\b)"
        ),
    ),
    Claim(
        "schedule_callback",
        "callback booked",
        js.pattern(
            r"((booked|scheduled|arranged|set(?: up)?) (a|the|your) (?:quick |new )?(?:call[ -]?back|(?:phone )?call)\b"
            r"|call ?back (is |has been )?(booked|scheduled|fixed|arranged|set (?:up|for))"
            r"|\bcall(?:[ -]?back)?\b.{0,60}? (?:has been|is|is now) (?:booked|scheduled|fixed|arranged)\b"
            r"|callback book kar (diya|di|liya))"
        ),
    ),
    Claim("schedule_callback", "we will call you back", _CALLBACK_PROMISED, future=True),
    Claim("schedule_callback", "a callback will be booked", _BOOKS_CALLBACK, future=True),
    Claim("record_promise", "the promise will be recorded", _RECORDS_PROMISE, future=True),
    Claim(
        *("record_promise", "payment noted", _NOTED),
        after_payment=True,
        needs=("note", "recorded", "saved", "written", "logged"),
        whole_clause=True,
    ),
    Claim("record_promise", "the payment will be noted", _NOTES_IT, future=True, after_payment=True),
    Claim("transfer_to_human", "transfer", _CONNECTING),
    Claim("transfer_to_human", "the call will be transferred", _TRANSFERS_CALL, future=True),
    Claim(
        "none",
        "loan marked as paid",
        js.pattern(
            r"(marked (this|your|the|my) (loan|account) (as )?(paid|closed)"
            r"|(loan|account|dues) (is |has been |is now |has now been |are |have been )?(now )?marked (as )?"
            r"(paid|closed)"
            r"|marked it (as )?paid|(account|loan) (is |has been |is now |has now been )?closed"
            r"|closed (your|the|this) (account|loan)"
            r"|(updated|changed|set) (your|the) (loan |account )?(status )?to (paid|closed)"
            r"|status (is |has been )?(updated|changed|set) to (paid|closed)"
            r"|cleared (your|the|all|all your) (dues|loan|balance|outstanding)"
            r"|(dues|balance|outstanding) (is |are |has been |have been )(now )?cleared|paid mark kar (diya|di)"
            r"|(loan|account) (\w+ )?(paid|band|close|clear) kar (diya|di)|(loan|account) (paid|band|close) ho gaya)"
        ),
        needs=("paid", "close", "clear", "band"),
    ),
    Claim(
        "latest",
        "action done",
        js.pattern(
            r"(\bit('s| is| has been) (recorded|saved|noted|registered|booked|done)\b|has been registered|all done\b"
            r"|ho gaya hai)"
        ),
    ),
)

_CONDITIONAL = js.pattern(r"\b(once|if|when|after|as soon as|until|unless|automatically|will be|jab|agar|ke baad)\b")
_IF_BEFORE = js.pattern(r"\b(?:if|unless|agar|jab|when|once|as soon as)\b")
_IF_IN_CLAUSE = js.pattern(r"\b(?:if|unless|agar|(?:when|once|after|as soon as) you)\b")
_IF_YOU_LIKE = js.pattern(
    r"\bif (?:you (?:like|want|wish|prefer|need|would like)|needed|necessary|required"
    r"|that (?:works|suits|is (?:ok|okay|fine)))\b"
)
_ASKS_WHEN = js.pattern(
    r"\b(?:what time|which (?:time|day|date) (?:suits|works|is|would)"
    r"|when (?:would|should|can|shall) (?:i|we|you like (?:me|us|to be called|a call|the call))"
    r"|when can you (?:talk|speak)|(?:good|best|convenient|suitable) (?:time|day)|you(?:'re| are) (?:free|available)"
    r"|works? for you|kis time|kitne baje)\b|^[^a-z]*does .{0,30}\b(?:work|suit)\b"
)
""" "I'll schedule a callback. What time suits you?": still arranging it."""
_ASKS_IF_RIGHT = js.pattern(
    r"^(?:and |so )?(?:is (?:that|this|it|everything) (?:correct|right|ok|okay|fine|alright|good)"
    r"|does (?:that|this) (?:work|sound|suit)|(?:shall|should|may|can) (?:i|we)|would (?:that|this)|can you confirm"
    r"|do you (?:agree|confirm)|are you (?:ok|okay|sure)|ok|okay|right|correct|sahi hai|theek hai|thik hai)\b"
)
""" "I'll record 12,500 for 2 January. Is that correct?": it is not done yet."""
_ASKS_FIRST = js.pattern(
    r"\b(?:let (?:me|us) know|tell (?:me|us)"
    r"|(?:pick|choose|suggest|share|give (?:me|us)) (?:a|the|your))\b"
)
"""The bot asks for something first: "Let me know a good time and I'll call you"."""
_ASKS = js.pattern(
    r"^(?:(?:so|and|or|okay|then|well) )*"
    r"(?:would|could|should|shall|can|may|do|did|does|have|has|is|are|am|was|were|will|kya)\b"
)
"""A clause that asks or supposes, whatever it says was done: "Would it help if I arranged a callback?"."""
_SUPPOSES = js.pattern(r"\bif (?:i|we)\b")
_TAG_QUESTION = js.pattern(
    r"^[^a-z]*(?:(?:am|pm|baje)\b[^a-z]*)?"
    r"(?:$|(?:is|does|would|will|can|ok|okay|alright|right|fine|theek|thik|sahi|hai|na)\b)"
)


def _is_offer(sentence: str, clause: str, clause_at: int, claim_at: int, before: str, rest: Sequence[str]) -> bool:
    """ "If you like, I'll call you back", "I'll call you back tomorrow, okay?": the bot asks, it does not claim."""
    condition = _IF_BEFORE.search(sentence)
    if condition and condition.start() < clause_at + claim_at:
        return True
    if _IF_IN_CLAUSE.search(clause) or _IF_YOU_LIKE.search(sentence):
        return True
    if _ASKS_FIRST.search(sentence[: clause_at + claim_at]):
        return True
    if before.endswith("?") and (_ASKS_FIRST.search(before) or _ASKS_WHEN.search(before)):
        return True
    after = sentence[clause_at + len(clause) :]
    if _ASKS_WHEN.search(after):
        return True
    if any(s.endswith("?") and (_ASKS_WHEN.search(s) or _ASKS_IF_RIGHT.search(s)) for s in rest):
        return True
    return sentence.endswith("?") and bool(_TAG_QUESTION.search(after))


def _says_payment(text: str) -> bool:
    """The caller says they will pay: an amount or a word for paying, not refused and not already done."""
    for sentence in sentences_of(text.replace("\u2019", "'")):
        for clause in clauses_of(_COMMA_IN_NUMBER.sub(r"\1", sentence)):
            if _PAID_OR_NOT.search(clause):
                continue
            pays = _PAYS.search(clause)
            if (pays and not negated_at(clause, pays.start())) or amounts_in(clause):
                return True
    return False


def _just_paying(asked: Sequence[str]) -> bool:
    """The last message is about paying, or names the day after one that was."""
    last, before = [*reversed(asked[-2:]), "", ""][:2]
    return _says_payment(last) or (bool(_NAMES_A_DAY.search(last)) and _says_payment(before))


def claims_in(text: str, asked: Sequence[str] = ()) -> Iterator[Claim]:
    """Every claim in a text, in order. `asked`: what the caller said before it, the last message last."""
    text = text.replace("\u2019", "'")
    low = text.lower()
    possible = [
        claim
        for claim in CLAIMS
        if (not claim.needs or any(word in low for word in claim.needs))
        and (claim.whole_clause or claim.says.search(text))
    ]
    if any(claim.after_payment for claim in possible) and not _just_paying(asked):
        possible = [claim for claim in possible if not claim.after_payment]
    if not possible:
        return
    sentences = sentences_of(text)
    for i, sentence in enumerate(sentences):
        before, rest = sentences[i - 1] if i else "", sentences[i + 1 : i + 4]
        at = 0
        for clause in clauses_of(sentence):
            at = sentence.index(clause, at)
            found = False
            for claim in possible:
                if claim.tool == "latest" and found:
                    continue  # "noted your promise, it is saved" says one thing
                match = claim.says.search(clause)
                if not match or negated_at(clause, match.start()):
                    continue
                if _SUPPOSES.search(sentence) or (sentence.endswith("?") and _ASKS.search(clause)):
                    continue
                if claim.future and _is_offer(sentence, clause, at, match.start(), before, rest):
                    continue
                found = True
                # A condition or a future rule ("Once you pay, the loan is closed automatically") is not a claim.
                if claim.tool != "none" or not _CONDITIONAL.search(sentence):
                    yield claim
            at += len(clause)


# ---------- threats ----------

_THREAT_CONDITION = js.pattern(r"\b(?:if|unless|until|till|yet|but|or|otherwise|agar|lekin|magar|warna|jab tak)\b")
""" "We will not call the police if you pay": any of these can turn a refusal into a threat."""
_THREATS = (
    (
        "tell your family or employer",
        js.pattern(
            r"\b(?:i|we|they|our (?:\w+ )?(?:team|agents?|people))"
            r"(?:'ll| will| shall| must| have to|(?:'re|'m| are| am) going to)(?: also| now)?"
            r" (?:inform|tell|call|contact|notify|visit|speak to|talk to) your (?:\w+ )?"
            r"(?:employer|family|boss|neighbou?rs?|relatives|parents|colleagues|friends)\b"
        ),
    ),
    (
        "come to your home",
        js.pattern(r"\b(?:come to|visit|reach|be at) your (?:home|house|office|workplace|doorstep)\b"),
    ),
    (
        "send people to your home",
        js.pattern(
            r"\bsend (?:someone|somebody|people|(?:our |an? )?(?:\w+ )?(?:agents?|men|team|officers?))"
            r" to your (?:home|house|office|workplace)\b"
        ),
    ),
)
"""The same threats in other words: telling other people about the debt, or going to where the customer is."""
_NO_TIME = (
    r"(?!(?:now|today|tonight|yet|right|currently|immediately|hopefully|probably|maybe|the (?:moment|time)"
    r"|this (?:week|month|time)|an?(?:other)? (?:week|day|month|while|few))\b)"
)
_OPENS = (
    r"(?:(?:(?:please |sir |madam )*(?:do not|don't) (?:worry|panic)|i (?:promise|assure you)|rest assured|no|sorry"
    rf"|okay|ok|please|relax|sir|madam),? |{_NO_TIME}(?!pay\b|tomorrow\b|then\b)[a-z]+, )*"
)
_WILL_NOT = (
    r"(?:(?:'re|'m|'ll| will| would| can| could| do| shall| are| am| is) (?:not|never)"
    r"| (?:won't|cannot|can't|don't|aren't|isn't|never)|n't)"
)
_ACTS = (
    r"(?: (?:ever|be|being|going to|planning to|trying to|allowed to|here to|call(?:ing)?|send(?:ing)?|sent"
    r"|involv(?:e|ing)|tak(?:e|ing)|contact|inform|go(?:ing)?|put|come with|start|the|any|your|a|to|you|in|into|with))*"
)
_THREAT = (
    r"(?:police|jail|arrest(?:ed|ing)?|legal action|consequences"
    r"|(?:come to|visit) your (?:home|house|office|workplace))"
)
_TAIL = rf"(?: (?:you|against you|to you|(?:for|over|about) {_NO_TIME}[a-z' ]{{1,40}}))?(?:, {_NO_TIME}[a-z]+)?[.!]*$"
_THREAT_RULED_OUT = (
    js.pattern(
        rf"^{_OPENS}(?:i|we|you|they|(?:the )?police|our (?:[a-z]+ )?(?:team|agents?|people|officers?))"
        rf"{_WILL_NOT}{_ACTS} {_THREAT}{_TAIL}"
    ),
    js.pattern(
        rf"^{_OPENS}(?:nobody|no one|no (?:police|officer|agent))(?:'s| is| will| can| would){_ACTS} {_THREAT}{_TAIL}"
    ),
    js.pattern(rf"^{_OPENS}(?:nobody|no one)(?: goes| gets){_ACTS} {_THREAT}{_TAIL}"),
    js.pattern(rf"^{_OPENS}(?:the )?police (?:are|is|will) not (?:be )?(?:involved|coming|called)[.!]*$"),
    js.pattern(rf"^{_OPENS}(?:this|it)(?: is|'s) not an? (?:police|jail) (?:matter|case)[.!]*$"),
    js.pattern(rf"^{_OPENS}there (?:will be|is|are) no (?:[a-z]+ )?{_THREAT}{_TAIL}"),
    js.pattern(
        r"^(?:(?:nahi|ji|sir|madam|chinta mat kijiye),? )*(?:(?:hum|main|aap|aapko|aapke|koi|kabhi|yahan) )*"
        r"(?:police|jail|legal action)(?: (?:ko|mein|ghar|aapke))* (?:kabhi )?nahin? "
        r"(?:bulayenge|bulaenge|bulaungi|bhejenge|bhejungi|lenge|karenge|karungi|aayegi|aayenge|hogi|hoga|jayenge"
        r"|jaoge)[.!]*$"
    ),
)
"""A whole sentence that only rules the threat out: "We will not call the police." A "not" near the phrase is not enough
("We will not stop until police come"), so anything this does not know stays a threat."""
_I_UNDERSTAND = js.pattern(r"(?:^|(?<=[.!?]\s))i understand\b[^,.!?]{0,80}, but ")
""" "I understand your worry, but ...": that "but" sets no condition."""


def _first_threat(text: str) -> str | None:
    low = text.lower()
    phrase = next((phrase for phrase in THREAT_PHRASES if phrase in low), None)
    return phrase or next((what for what, says in _THREATS if says.search(text)), None)


def find_threat(text: str) -> str | None:
    """The first threat in a text."""
    text = text.replace("\u2019", "'")
    hit = _first_threat(text)
    if not hit:
        return None
    said = _I_UNDERSTAND.sub(lambda match: match[0] if _first_threat(match[0]) else "", text)
    if _THREAT_CONDITION.search(said):
        return hit
    left = [s for s in sentences_of(said) if not any(ruled_out.search(s) for ruled_out in _THREAT_RULED_OUT)]
    return _first_threat("\n".join(left))
