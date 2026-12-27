"""Reads one customer message: rules first, then a language model, then one agreed answer.

    message -> rules (our process, sees everything) -> privacy filter -> model -> checks -> agreed reading

The model adds meaning the rules miss and can stop a doubtful yes. It can never add a yes: a
reading that would release a TMS write always needs the rules, which are deterministic. If the yes comes with
words the rules do not know, both are needed: no objection found by the rules, and a plain yes read by the model.
"""

import re
from dataclasses import replace
from datetime import date, timedelta

from . import consent, llm, nlu, schedule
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
    r"week|month|days?|hafte|mahin|\bdin\b|tarikh|weekend|festival|दिन|हफ्त|महीन|நாள்|நாட்|வார|மாத|"
    + "|".join(p.pattern for p in (*(p for _, p in nlu.DAY_WORDS), *nlu.WEEKDAYS, *nlu.MONTHS))
)
_TIMEISH = re.compile(
    r"\d|quarter|half|clock|noon|\bbaj|बज|மணி|early|late|after|before|office|work|school|lunch|dinner|breakfast|sun\b|sunset|jaldi|baad|pehle|khane|बाद|पहले|ऑफिस|பிறகு|முன்|வேலை|"
    + "|".join(
        (
            *(p.pattern for p in nlu.SLOT_WORDS.values()),
            rf"(?<![\w\u0900-\u0bff])(?!(?:ek|do|एक|दो|ஒரு)(?!\w))(?:{nlu._HOUR_WORD})(?![\w\u0900-\u0bff])",
        )
    )
)


PLAIN = {"yes", "thanks", "greeting"}


def _only_yes(rules: Understanding, asked: dict) -> bool:
    """A yes, perhaps with thanks, "I want it", or the same day and time once more."""
    same = all(not mine or mine == asked.get(k) for k, mine in (("date", rules.date), ("slot", rules.slot)))
    return rules.has("yes") and same and set(rules.intents) <= PLAIN | KEEPS and not rules.has_address


def may_hold_address(text: str, u: Understanding, expecting: str | None) -> bool:
    folded = fold(text)
    if u.has_address or nlu.NEW_PLACE.search(folded) or len(set(ADDRESS_WORDS.findall(folded))) > 1:
        return True
    return bool(
        expecting and (re.search(r"\d", folded) or ADDRESS_WORDS.search(folded) or PLACE_WORDS.search(folded))
    )


def worth_asking(text: str, u: Understanding, expecting: str | None, unusual_yes: bool = False) -> bool:
    """Skip the model for STOP, for short plain answers, and for anything that may hold an address."""
    if u.has("opt_out") or u.has_address:
        return False
    if unusual_yes:
        return True
    folded = fold(text)
    if may_hold_address(text, u, expecting):
        return False
    return not (u.confidence >= 0.8 and len(folded.split()) <= 3 and set(u.intents) <= SHORT)


def read(
    text: str,
    rules: Understanding,
    today: date,
    expecting: str | None,
    asked: dict | None,
    question: str,
    reason: str,
    known: list[str],
) -> tuple[Understanding, llm.Opinion | None]:
    """The agreed reading, and what the model said if it was asked. `asked` is the change we are waiting for
    a yes on: {"rto": bool, "date": …, "slot": …}, or None when no yes is expected."""
    # Two readers for a yes in unusual words: the rules see a yes and nothing against it, the model must agree.
    unusual = frozenset()
    if asked and not asked.get("rto") and not rules.agrees and _only_yes(rules, asked):
        unusual = consent.near_yes(nlu.unswap(fold(text)))
    again = bool(
        asked and asked.get("rto") and not rules.agrees_return and consent.near_return(nlu.unswap(fold(text)))
    )
    if not worth_asking(text, rules, expecting, bool(unusual) or again):
        return rules, None
    shown = nlu.for_llm(text, known, rules)
    opinion = llm.ask(shown, today, question, reason)
    if not opinion.reading:
        return rules, opinion
    agreed = agree(rules, opinion.reading, fold(text), today, asked)
    # `agree` has already dropped the yes if the model saw another time or any doubt.
    said, unseen = set(opinion.reading.intents), shown.count("[")
    if unusual and "yes" in agreed.intents and "yes" in said <= PLAIN | KEEPS and opinion.reading.confidence >= 0.9 and unseen <= 1:  # fmt: skip
        agreed.agrees, agreed.intents, agreed.date, agreed.slot = unusual, ["yes"], None, None
        agreed.note = (
            "A yes in unusual words. The rules found nothing against it, and the model read a plain yes too."
        )
    if again and said & {"yes", "refuse"} and said <= {"yes", "refuse", "thanks"} and opinion.reading.confidence >= 0.9 and unseen <= 1:  # fmt: skip
        agreed.agrees_return, agreed.intents, agreed.date, agreed.slot = True, ["refuse"], None, None
        agreed.note = "They named the return again in unusual words. The rules found nothing against it, and the model read the same."
    agreed.why = tidy_note(opinion.reading.why)
    agreed.opening = safe_opening(opinion.reading.opening, agreed.language or opinion.reading.language)
    return agreed, opinion


_SENDS_BACK = re.compile(
    r"cancel|return|refus|wapas|wapis|वापस|रद्द|कैंस|रिटर्न|ரத்து|கேன்ச|ரிட்டர்|திருப்பி|thiruppi"
)


_TODAYISH = re.compile(
    nlu.DAY_WORDS[1][1].pattern
    + r"|(?<![a-z])(?:now|right away|asap|immediately|urgent\w*|abhi|turant|jaldi|earliest|soon\w*|ippo\w*|ippa\w*|ippave|udane|"
    r"mon\w*|som\w*|thingal\w*|week\w*|day|days|din)(?![a-z])|अभी|तुरंत|जल्दी|फौरन|सोमवार|मंडे|दिन|இப்ப|இப்போ|உடனே|சீக்கிரம்|திங்க|நாள்"
)
# What a wish for another address may be read from. Behind a "[WORD]" the model likes to guess one.
_PLACEISH = re.compile(
    r"(?<![a-z])(?:add?res+\w*|pata|patta|place|location|pin\w*|flat|house|home|shift\w*|mov(?:e|ed|ing)|ghar|office|makan|room|street|road|area|city|town|gaon|village|veedu|vee?t\w*|there|elsewhere|somewhere|wahan|yahan|jagah|send\s+it\s+to|deliver\s+to)(?![a-z])"
    r"|पता|पते|एड्रेस|अड्रेस|ऐड्रेस|जगह|पिन|घर|मकान|ऑफिस|दफ्तर|दुकान|शिफ्ट|वहां|यहां|गांव|शहर|முகவரி|அட்ரஸ்|வீடு|வீட்|இடம்|இடத்|ஆபீஸ்|கடை|அங்க|ஊரு|ஊர்|பின்"
)


def _names_day(folded: str, day: date | None, today: date) -> bool:
    """Is there anything in the message the model can have this day from? Of the figures only its own number counts:
    "subah 11" is an hour."""
    if not day:
        return False
    if re.search(rf"(?<!\d){day.day}(?!\d)", folded):
        return True
    if day == today:
        return bool(_TODAYISH.search(folded))  # "today" is what a model says when no day was given at all
    return bool(_DAYISH.search(re.sub(r"\d+", " ", folded)))


def agree(
    rules: Understanding, model: llm.Reading, folded: str, today: date, asked: dict | None
) -> Understanding:
    """One reading out of two. `note` says which side was followed and why."""
    said, sure = set(model.intents) - {"unclear"}, model.confidence
    if not _PLACEISH.search(folded) and not re.search(r"\d", folded) or nlu.keeps_address(folded):
        said.discard("change_address")
    if nlu.not_now(folded):
        said.discard("opt_out")
    no_hours = nlu.HOUR.sub(" ", nlu.HOUR_RANGE.sub(" ", folded))  # "before 5 pm" names no day
    day = (
        model.day if _names_day(no_hours, model.day, today) else None
    )  # a day nobody mentioned is an invention
    if day and not today <= day <= today + timedelta(days=60):
        day = None
    slot = model.slot if model.slot != "none" and _TIMEISH.search(folded) else None
    # "tmrw mrng" belongs to no language in particular, so it should not switch the conversation to another one.
    language = rules.language or (model.language if len(folded.split()) > 3 else None)
    out = replace(rules, intents=list(rules.intents), language=language, source="both")

    if asked and (rules.has("yes") or (asked.get("rto") and rules.has(*GIVES_UP))):
        if rules.date and rules.date == asked.get("date") and not nlu.several(folded, today)[0]:
            day = None  # "yes, Tuesday": one day is named, and the calendar is the rules' job
        new_time = "reattempt" in said and (
            (day and day.isoformat() != asked.get("date")) or (slot and slot != asked.get("slot"))
        )
        if asked.get("rto"):
            against = said & DOUBT
        else:
            # Naming the same time again, or saying they want it, is agreement.
            against = (said & (DOUBT | GIVES_UP)) - KEEPS | ({"reattempt"} if new_time else set())
        if rules.has("call_first"):
            against -= {"human"}  # "yes, and call me before you come"
        if rules.agrees:
            against -= {
                "change_address"
            }  # "yes, now it is correct": the whole reply agrees and names nothing to change
        if not against or sure < 0.7:
            out.note = (
                "Rules and the model agree."
                if said & set(rules.intents)
                else "The model was not sure. Rules decided."
            )
            return out
        # Not a plain answer. The yes goes, whatever else the customer said stays.
        intents = [i for i in rules.intents if i != "yes"]
        if asked.get("rto"):
            intents = [i for i in intents if i not in GIVES_UP]
        if not intents:
            intents = [i for i in model.intents if i in against & {"change_address", "human"}]
        if not intents and new_time:
            intents = ["reattempt"]
            out.date, out.slot = rules.date or (day.isoformat() if day else None), rules.slot or slot
        out.intents = intents or ["hesitate"]
        out.note = "Rules read a yes, the model saw more than that. Nothing is written until they confirm."
        return out

    if rules.date and rules.slot and rules.has("wants"):
        said -= (
            GIVES_UP  # "no no, I will take it myself today at one": a day, a time and a wish outweigh a doubt
        )
    keeps = bool(KEEPS & set(rules.intents)), bool(KEEPS & said)
    gives_up = bool(GIVES_UP & set(rules.intents)), bool(GIVES_UP & said)
    if keeps[0] and gives_up[1] and nlu.turned_down(folded, today)[1] and not _SENDS_BACK.search(folded):
        gives_up = gives_up[0], False  # "vendam" to a time of day is the word for refusing a parcel too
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

    if rules.confidence < 0.6:
        useful = [i for i in model.intents if i in said]
        if "opt_out" in said and sure >= 0.6:
            note = "The model thinks this means stop. Asked the customer to reply STOP to be sure."
            return replace(out, intents=["maybe_stop"], source="llm", note=note)
        if sure < 0.6 or not useful:
            return replace(out, source="rules", note="Neither rules nor the model could place this message.")
        note = "Rules did not know this phrase. The model did."
        if asked and set(useful) & RELEASES_A_WRITE:
            useful = [i for i in useful if i not in RELEASES_A_WRITE] or ["hesitate"]
            note = "Only the model read an answer, which is not enough to change a shipment. Asked again."
        if "reattempt" in useful and not (day or slot):
            useful = ["wants" if i == "reattempt" else i for i in useful]
        found = Understanding(language, useful, confidence=sure, source="llm", note=note)
        if "reattempt" in useful:
            found.date, found.slot = day.isoformat() if day else None, slot
        return found

    if rules.has("reattempt") and "reattempt" in said and sure >= 0.7:
        # One day named: the calendar is the rules' job, and the model only fills what they left open. Several days
        # named ("exam on the 15th, viva on the 16th, come the day after"): telling them apart is a question of
        # meaning, where the model is better. Either way the customer sees the date and has to say yes to it.
        many_days, many_times = nlu.several(folded, today)
        no_days, no_times = nlu.turned_down(folded, today)
        if day in no_days or slot in no_times:  # "not in the morning": the model may not bring that back
            day, slot = None if day in no_days else day, None if slot in no_times else slot
        if day and rules.date and day > schedule.last_day(today) >= date.fromisoformat(rules.date):
            day = None  # the rules counted to a day we can book, the model one too far
        if day and day.isoformat() != rules.date and (many_days or not rules.date):
            if rules.date:
                out.note = (
                    "Several days were named. The model told them apart, and the customer confirms the date."
                )
            out.date = day.isoformat()
        if slot and slot != rules.slot and (many_times or not rules.slot):
            out.slot = slot
    same = said & set(rules.intents)
    if "opt_out" in said and sure >= 0.8 and rules.intents:
        out.intents.append("maybe_stop")  # the reply will remind them how to stop
    if not out.note:
        out.note = (
            "Rules and the model agree."
            if same
            else "The model read it differently. Rules were sure, so they decided."
        )
    return out


# What the model wrote, before anyone sees it --------------------------------------------------------------

# Every word the opening sentence may use. There is no word here for a parcel, a courier, a day, money, a code
# or an action of ours, so the sentence can show sympathy but cannot state or ask for anything.
_SYMPATHY = """
a about all and annoying any apologies appreciate at be been both bother busy can clear completely confusing confusion day days difficult
disappointing feel for frustrating glad had happened happens hard have hear home how i i'm im inconvenience is it it's its kind know letting long
me mix-up must my no of okay on out patience problem really sense so sorry sounds staying telling thank thanks that that's the this to
totally trouble truly understand understandable understood upsetting us very wait waited waiting was we were when whole with work worries you
your you're makes tiring
aap aapka aapke aapki aapko afsos aur baat batane bahut bhar bilkul chahta chahte chahti din dhanyavaad dikkat ghar hai hain ho hoon hu hua hui
hum humein intezaar intezar is iske ka karna ke kharab khed ki ko koi laga liye maaf maafi main mein mushkil nahi pada padaa par pareshani poora
pura sakta sakti samajh samajhta samajhte samajhti se shukriya theek thoda ye yeh
आप आपका आपकी आपके आपको अफसोस और बात बताने बहुत भर बिल्कुल बिलकुल चाहता चाहते चाहती दिन धन्यवाद दिक्कत घर है हैं हो हूं हुआ हुई हम हमें इंतजार
इंतज़ार इस इसके का करना के खराब खेद की को कोई लगा लिए लिये माफ माफी मैं में मुश्किल नहीं पड़ा पर परेशानी पूरा पूरे सकता सकती समझ समझता समझते समझती से
शुक्रिया ठीक थोड़ा यह ये असुविधा क्षमा
மன்னிக்கவும் மன்னிக்க மன்னிப்பு புரிகிறது புரிந்தது நன்றி உங்கள் உங்களுக்கு நீங்கள் சிரமத்திற்கு சிரமத்துக்கு சிரமம் ஏற்பட்ட ஏற்பட்டதற்கு
காத்திருந்ததற்கு காத்திருந்தது காத்திருக்க வேண்டியிருந்தது வேண்டியிருந்ததற்கு நேரம் நீண்ட நாள் முழுவதும் வீட்டில் பரவாயில்லை எனக்கு நிலைமை சூழ்நிலை
சொன்னதற்கு தெரிவித்ததற்கு மிகவும் வருத்தம் வருந்துகிறோம் இதற்கு இது அது ஒரு
"""
SYMPATHY = {nlu.fold(w) for w in _SYMPATHY.split()}
_FEELING = re.compile(
    r"sorry|apolog|understand|understood|thank|worries|problem|frustrat|annoy|upsett|disappoint|difficult|hard|trouble|inconvenience|tiring|sense"
    r"|samajh|maaf|afsos|khed|shukriya|dhanyavaad|koi baat|dikkat|pareshani|समझ|माफ|अफसोस|खेद|शुक्रिया|धन्यवाद|कोई बात|दिक्कत|परेशानी|क्षमा"
    r"|மன்னி|புரி|நன்றி|பரவாயில்லை|வருத்த|வருந்து"
)
# "wait" is fine when it looks back. "Wait at home" would be an instruction.
_TELLS_TO_WAIT = re.compile(r"(?<!had to )\bwait\b|\bkarna\b(?! pada)|करना(?! पडा)|காத்திருக்க(?! வேண்டியிருந்த)")


def safe_opening(text: str, language: str) -> str:
    """The model's sentence if every word is on the list and it is in the right script, else nothing."""
    text = " ".join(text.split()).strip("\"' ")
    folded = nlu.fold(text)
    if not text or len(text) > 160 or not _FEELING.search(folded) or _TELLS_TO_WAIT.search(folded):
        return ""
    if len(re.findall(r"[.!।]", text)) > 2 or any(
        w not in SYMPATHY for w in re.split(r"[\s,.!।]+", folded) if w
    ):
        return ""
    hindi, tamil = bool(re.search(r"[\u0900-\u097f]", text)), bool(re.search(r"[\u0b80-\u0bff]", text))
    latin = bool(re.search(r"[A-Za-z]", text))
    if hindi + tamil + latin != 1:
        return ""
    spoken = nlu.detect_language(text)
    fits = {
        "hi": hindi,
        "ta": tamil,
        "en": latin and spoken in ("en", None),
        "hinglish": latin and spoken != "en",
    }
    return text if fits.get(language) else ""


def tidy_note(text: str) -> str:
    return nlu.hide_numbers(" ".join(text.split()))[:200]
