"""Reads one customer message: rules first, then a language model, then one agreed answer.

    message -> rules (our process, sees everything) -> privacy filter -> model -> checks -> agreed reading

The model adds meaning the rules miss and can stop a doubtful yes. It can never add a yes: a
reading that would release a TMS write always needs the rules, which are deterministic.
"""

import re
from dataclasses import replace
from datetime import date, timedelta

from . import llm, nlu
from .nlu import ADDRESS_WORDS, PLACE_WORDS, Understanding, fold

RELEASES_A_WRITE = {"yes", "refuse", "not_ordered", "prepaid", "opt_out"}
DOUBT = {
    "no",
    "opt_out",
    "off_topic",
    "hesitate",
    "human",
    "promise",
    "status",
    "amount",
    "identity",
    "wants",
    "reattempt",
    "change_address",
}
KEEPS, GIVES_UP = {"wants", "reattempt"}, {"refuse", "not_ordered"}
SHORT = {"yes", "no", "thanks", "greeting", "address"}

_DAYISH = re.compile(
    r"\d|week|month|days?|hafte|mahin|\bdin\b|tarikh|weekend|festival|दिन|हफ्त|महीन|நாள்|நாட்|வார|மாத|"
    + "|".join(p.pattern for p in (*(p for _, p in nlu.DAY_WORDS), *nlu.WEEKDAYS, *nlu.MONTHS))
)
_TIMEISH = re.compile(
    r"\d|early|late|after|before|office|work|school|lunch|dinner|breakfast|sun\b|sunset|jaldi|baad|pehle|khane|बाद|पहले|ऑफिस|பிறகு|முன்|வேலை|"
    + "|".join(p.pattern for p in nlu.SLOT_WORDS.values())
)


def worth_asking(text: str, u: Understanding, expecting: str | None) -> bool:
    """Skip the model for STOP, for short plain answers, and for anything that may hold an address."""
    if u.has("opt_out") or u.has_address:
        return False
    folded = fold(text)
    if expecting and (re.search(r"\d", folded) or ADDRESS_WORDS.search(folded) or PLACE_WORDS.search(folded)):
        return False
    return not (u.confidence >= 0.8 and len(folded.split()) <= 3 and set(u.intents) <= SHORT)


def read(
    text: str,
    rules: Understanding,
    today: date,
    expecting: str | None,
    confirming: bool,
    question: str,
    reason: str,
    known: list[str],
) -> tuple[Understanding, llm.Opinion | None]:
    """The agreed reading, and what the model said if it was asked."""
    if not worth_asking(text, rules, expecting):
        return rules, None
    opinion = llm.ask(nlu.for_llm(text, known, rules), today, question, reason)
    if not opinion.reading:
        return rules, opinion
    agreed = agree(rules, opinion.reading, fold(text), today, confirming)
    agreed.why = tidy_note(opinion.reading.why)
    agreed.opening = safe_opening(opinion.reading.opening, agreed.language or opinion.reading.language)
    return agreed, opinion


def agree(
    rules: Understanding, model: llm.Reading, folded: str, today: date, confirming: bool
) -> Understanding:
    """One reading out of two. `note` says which side was followed and why."""
    said, sure = set(model.intents) - {"unclear"}, model.confidence
    day = model.day if _DAYISH.search(folded) else None  # a day nobody mentioned is an invention
    if day and not today <= day <= today + timedelta(days=60):
        day = None
    slot = model.slot if model.slot != "none" and _TIMEISH.search(folded) else None
    language = rules.language or model.language
    out = replace(rules, intents=list(rules.intents), language=language, source="both")

    if confirming and rules.has(*RELEASES_A_WRITE):
        against = said & DOUBT if rules.has("yes") else said & (KEEPS | {"no", "hesitate"})
        if rules.has("yes") and said & GIVES_UP:
            against |= said & GIVES_UP
        if against and "yes" not in said and sure >= 0.7:
            return replace(
                out,
                intents=["hesitate"],
                date=None,
                slot=None,
                note="Rules read an answer, the model saw doubt. Asked again.",
            )
        out.note = (
            "Both read the same answer."
            if said & set(rules.intents)
            else "The model was not sure. Rules decided."
        )
        return out

    if rules.confidence < 0.6:
        useful = [i for i in model.intents if i in said]
        if "opt_out" in said and sure >= 0.6:
            note = "The model thinks this means stop. Asked the customer to reply STOP to be sure."
            return replace(out, intents=["maybe_stop"], source="llm", note=note)
        if sure < 0.6 or not useful:
            return replace(out, source="rules", note="Neither rules nor the model could place this message.")
        note = "Rules did not know this phrase. The model did."
        if confirming and set(useful) & RELEASES_A_WRITE:
            useful = [i for i in useful if i not in RELEASES_A_WRITE] or ["hesitate"]
            note = "Only the model read an answer, which is not enough to change a shipment. Asked again."
        if "reattempt" in useful and not (day or slot):
            useful = ["wants" if i == "reattempt" else i for i in useful]
        found = Understanding(language, useful, confidence=sure, source="llm", note=note)
        if "reattempt" in useful:
            found.date, found.slot = day.isoformat() if day else None, slot
        return found

    keeps = bool(KEEPS & set(rules.intents)), bool(KEEPS & said)
    gives_up = bool(GIVES_UP & set(rules.intents)), bool(GIVES_UP & said)
    if sure >= 0.8 and (
        (gives_up[0] and keeps[1] and not gives_up[1]) or (keeps[0] and gives_up[1] and not keeps[1])
    ):
        return replace(
            out,
            intents=["torn"],
            date=None,
            slot=None,
            note="Rules and the model disagree on keep or return. Asked the customer.",
        )
    if rules.has("reattempt") and "reattempt" in said and sure >= 0.7:
        # The calendar is the rules' job. The model only fills what they left open.
        if not rules.date and day:
            out.date = day.isoformat()
        if not rules.slot and slot:
            out.slot = slot
    same = said & set(rules.intents)
    if "opt_out" in said and sure >= 0.8 and rules.intents:
        out.intents.append("maybe_stop")  # the reply will remind them how to stop
    out.note = (
        "Rules and the model agree."
        if same
        else "The model read it differently. Rules were sure, so they decided."
    )
    return out


# What the model wrote, before anyone sees it --------------------------------------------------------------

_CLAIMS = re.compile(
    r"\d|https?:|www\.|₹|\brs\b|%|\?|\[|\]"
    r"|\b(?:i|we|they|courier|team|agent)(?:'ll|'ve| will| can| shall| have| has| are going| am going)\b|\bwill\b|\bpromise|\bguarantee|\bensure|\bsure\b"
    r"|book|schedul|confirm|cancel|return|refund|discount|cashback|compensat|free|\bpaid\b|payment|deliver(?:ed|y is)|\bdone\b|updated|changed|arrang|reschedul"
    r"|\b(?:karenge|denge|dunga|dungi|sakte|sakta|sakti|karunga|karungi|ho gaya|ho gayi|bhejenge|milega|milegi|aayega|aayenge|wapas|muft)\b"
    r"|करेंगे|देंगे|दूंगा|दूंगी|सकते|सकता|सकती|भेजेंगे|मिलेगा|आएगा|आएंगे|हो गया|हो गई|वापस|रद्द|छूट|रिफंड|बुक|मुफ्त|पुष्टि|भुगतान"
    r"|செய்வோம்|செய்கிறோம்|முடியும்|தருவோம்|அனுப்புவோம்|வருவார்|வரும்|கிடைக்கும்|பதிவு|உறுதி|ரத்து|திருப்பி|தள்ளுபடி|இலவச|பணம்|கட்டண",
    re.IGNORECASE,
)


def safe_opening(text: str, language: str) -> str:
    """The model's sentence if it is harmless and in the right script, else nothing."""
    text = " ".join(text.split()).strip("\"' ")
    if not text or len(text) > 160 or _CLAIMS.search(fold(text)):
        return ""
    if len(re.findall(r"[.!।]", text)) > 2:
        return ""
    hindi, tamil = bool(re.search(r"[\u0900-\u097f]", text)), bool(re.search(r"[\u0b80-\u0bff]", text))
    latin = bool(re.search(r"[A-Za-z]{3}", text))
    fits = {
        "hi": hindi and not tamil and not latin,
        "ta": tamil and not hindi and not latin,
        "en": latin and not hindi and not tamil and nlu.detect_language(text) in ("en", None),
        "hinglish": latin and not hindi and not tamil and nlu.detect_language(text) != "en",
    }
    return text if fits.get(language) else ""


def tidy_note(text: str) -> str:
    return re.sub(r"\d{3,}", "[NUMBER]", " ".join(text.split()))[:200]
