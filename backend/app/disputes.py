"""The customer says the courier's reason is wrong.

We keep both versions side by side, show which evidence the TMS really has, name what is missing, and leave
the judgement to a person. Nothing here says who is right, and nothing here blames the courier.
"""

import re

from . import cases, nlu
from .clock import IST, iso, parse_iso

_ = re.compile
_NO = r"(?:nahi|nahin|nhi|nai|ni)"
_WHO = r"(?:koi|kisi|rider|courier|banda|wo|woh|delivery\s*(?:boy|wala|guy)|bhaiya)"
CLAIMS: dict[str, tuple[str, set[str] | None, re.Pattern]] = {
    # key: (what the customer says, reasons it contradicts (None = any), how they say it)
    "nobody_came": (
        "Nobody came",
        None,
        _(
            r"\b(?:nobody|no body|no one|no-one|noone|no (?:rider|courier|delivery (?:boy|person|guy|man|agent)))\b(?:\s+\w+){0,3}\s+(?:came|come|visited|showed|arrived|attempted|turned up|reached|knocked|rang)"
            r"|\b(?:courier|rider|driver|he|boy) never (?:turned|showed) up|(?:koi|rider)\s+(?:bhi\s+)?(?:nahi|nhi)\s+pah?u\w+|कोई\s+\S*\s*(?:देने\s+)?नहीं\s+आया|டெலிவரி\s+\S+\s+வரல"
            r"|\b(?:he|she|they|you|you guys|rider|courier|driver|(?:delivery\s*)?(?:boy|person|guy|man|agent)|and)\s+(?:has |have )?(?:never|did not|didn'?t|hasn'?t|haven'?t|has not|have not)\s+(?:even\s+)?(?:came|come|attempted|attempt|visited|visit|arrived|arrive|showed up|show up|reached|ring|knock)\b"
            r"|^\W*(?:never|did not|didn'?t)\s+(?:even\s+)?(?:came|come|attempted|attempt|visited|visit|arrived|showed up|show up)\b|(?:there was |there were )?no (?:delivery )?attempts?\b|(?:fake|false) (?:delivery )?(?:attempt|remark|update|status)"
            rf"|{_WHO}\s+(?:bhi\s+|to\s+|toh\s+)?a+y[aie]\s+(?:hi\s+)?{_NO}|{_WHO}\s+(?:ne\s+)?(?:bhi\s+)?(?:delivery\s+)?{_NO}\s+(?:a+y[aie]|ki)\b|\bna\s+koi\s+a+ya"
            r"|कोई\s+(?:भी\s+)?(?:आया\s+(?:ही\s+)?नहीं|नहीं\s+आया)|(?:राइडर|कूरियर|डिलीवरी\s+(?:बॉय|वाला))\s+(?:नहीं\s+आया|आया\s+(?:ही\s+)?नहीं)"
            r"|யாரும(?:ே|்)\s*(?:\S+\s+)?(?:வரவில்லை|வரல|வரலை|வரவே\s+இல்ல)|ya+rum\s+(?:vara\w*)"
        ),
    ),
    "was_home": (
        "They were at home",
        {"CUSTOMER_NOT_REACHABLE"},
        _(
            r"\b(?:i|we|someone|somebody|my (?:mother|father|wife|husband|mom|dad|son|daughter|family|brother|sister))\s+(?:was|were|have been|had been)\s+(?:\w+\s+){0,2}(?:at\s+)?home\b(?! when| late|less| but)|^\W*was (?:at )?home\b|\b(?:i|we) waited\b.{0,20}\bhome\b"
            r"|\b(?:i|we)\s*(?:am|'m|are)\s+(?:at\s+)?home\s+(?:all|the whole|whole|entire|full)\b(?!.*(?:tomorrow|today|deliver))"
            r"|ghar\s+(?:pe|par|pr)\s+(?:hi\s+)?(?:baith[aei]\s+)?(?:tha|thi|the)\b|घर\s+पर\s+(?:ही\s+)?(?:था|थी|थे)"
            r"|வீட்(?:டில்|ல)\s*(?:தான்\s+)?(?:\S+\s+)?இருந்தேன்|(?:நாள்\s+முழுவதும்|முழு\s+நாளும்|நாள்\s+முழுக்க)\s+(?:நான்\s+)?வீட்டில்(?!\s+இருப்ப)|veetla\s+(?:dhan|than)\s+irundhen"
        ),
    ),
    "no_call": (
        "Nobody called",
        {"CUSTOMER_NOT_REACHABLE"},
        _(
            r"\b(?:nobody|no one|noone|no-one)\s+(?:even\s+)?(?:called|rang|phoned)|(?:never|not|didn'?t|haven'?t)\s+(?:even\s+)?(?:got|get|gotten|received?|have)\s+(?:any\s+|a\s+)?(?:phone\s+)?calls?\b|(?:no|zero) (?:missed )?calls? (?:came|received|from|also|at all)|\bgot no (?:phone )?calls?|phone (?:never|didn'?t|did not) r[ai]ng"
            r"|(?:ek|koi) (?:bhi )?(?:missed )?call (?:bhi )?(?:nahi|nhi) (?:hai|mila)|call\s+(?:kooda\s+)?varala"
            r"|\b(?:he|she|they|you|rider|courier|driver|(?:delivery\s*)?(?:boy|person|guy|man|agent)|and)\s+(?:never|did not|didn'?t|has not|hasn'?t)\s+(?:even\s+)?(?:called|call|rang|ring|phoned?)\b|phone was on\b"
            rf"|(?:koi|ek)\s+(?:bhi\s+)?(?:call|phone)\s+(?:bhi\s+)?{_NO}\s+a+(?:ya|yi)|kisi\s+ne\s+(?:bhi\s+)?(?:call|phone)\s+{_NO}|\bna\s+(?:call|phone)\s+a+(?:ya|yi)|(?:कोई|एक\s+भी)\s+(?:कॉल|फोन|फ़ोन)\s+(?:भी\s+)?नहीं\s+आ|किसी\s+ने\s+(?:भी\s+)?(?:कॉल|फोन|फ़ोन)\s+नहीं"
            r"|(?:போன்|அழைப்பு|கால்)\s+(?:எதுவும்\s+)?(?:வரவில்லை|வரல|வரவே\s+இல்ல|பண்ணல|பண்ணவில்லை)|(?:call|phone)\s+(?:varala|varave\s+illa|pannala)"
        ),
    ),
    "did_not_refuse": (
        "They did not refuse it",
        {"CUSTOMER_REFUSED"},
        _(
            r"\b(?:i|we)?\s*(?:have\s+)?(?:never|did not|didn'?t|have not|haven'?t)\s+(?:refused?|reject(?:ed)?|decline[d]?|say no|said no|cancel(?:led|ed)?|(?:say|said) (?:i )?(?:don'?t|do not|didn'?t) want)\b(?!\s+without)|who (?:said|told) (?:you )?(?:that )?i (?:refused|rejected|cancel\w*|don'?t want)"
            rf"|(?:maine|mene|maene|humne)\s+(?:to\s+|toh\s+|kabhi\s+|kab\s+)*(?:mana|refuse|reject|cancel)\s+(?:hi\s+|to\s+|bhi\s+)?(?:{_NO}|kab)\s*(?:kiya|ki|kia)?|(?:maine|mene|humne)\s+(?:{_NO}|kab)\s+(?:mana|refuse|reject)|(?:maine|mene|humne)\s+kab\s+mana|(?:maine|mene|humne)\s+.{0, 20}ink?aa?r\s+(?:nahi|nhi)"
            r"|मैंने\s+(?:कभी\s+|तो\s+)?(?:मना|रद्द|कैंसल)\s+(?:ही\s+)?(?:नहीं|कब)\s*किया|मैंने\s+कब\s+मना"
            r"|நான்\s+(?:மறுக்கவில்லை|வேண்டாம்\s*(?:என்று|னு|ன்னு)\s+சொல்ல(?:வில்லை|ல|லை))|refuse\s+pannala|vendam\s?n?nu\s+sollala"
        ),
    ),
    "did_not_postpone": (
        "They did not ask to come later",
        {"FUTURE_DELIVERY_REQUESTED"},
        _(
            r"\b(?:i|we)\s+(?:never|did not|didn'?t)\s+(?:ask(?:ed)?|request(?:ed)?|tell|told|say|said)\s+(?:\w+\s+){0,4}(?:later|postpone|another day|some other day|reschedule|delay)"
            r"|(?:maine|humne)\s+(?:kab|nahi|nahin|nhi)\s+(?:bola|kaha|bola tha|kaha tha)\s*(?:baad|later)?|मैंने\s+(?:बाद\s+में\s+)?(?:आने\s+को\s+)?(?:नहीं|कब)\s+(?:कहा|बोला)|நான்\s+(?:பிறகு|அப்புறம்)\s+\S+\s+சொல்லவில்லை"
        ),
    ),
    "had_cash": (
        "They had the cash ready",
        {"COD_NOT_READY"},
        _(
            r"\b(?:i|we)\s+(?:had|was having)\s+(?:the\s+|exact\s+|full\s+|my\s+)*(?:cash|money|amount|change)\b(?!\s+(?:problem|issue|but))|(?:cash|money) was (?:ready|with me)|never asked (?:me )?for (?:the )?(?:cash|money)"
            r"|(?:cash|paise|paisa)\s+(?:to\s+|toh\s+)?(?:ready\s+|taiyar\s+|tayyar\s+)?(?:hi\s+)?(?:tha|the|thi)\b(?!\s+(?:nahi|nhi))|(?:नकद|कैश|पैसे)\s+(?:तो\s+)?(?:तैयार\s+)?(?:ही\s+)?(?:थे|था)|பணம்\s+(?:\S+\s+)?(?:இருந்தது|வைத்திருந்தேன்)|ka+su\s+ready\s+(?:ah\s+)?iru\w+"
        ),
    ),
    "address_right": (
        "The address was correct",
        {"ADDRESS_ISSUE"},
        _(
            r"\b(?:my\s+|the\s+|this\s+)?address\s+(?:is|was)\s+(?:given\s+)?(?:absolutely |completely |perfectly |already |totally )?(?:correct(?:ly)?|right|fine|complete|perfect|full|ok|okay)\b|nothing\s+(?:is\s+)?wrong\s+(?:with|in)\s+(?:my\s+|the\s+)?address|address\s+(?:me|mein)\s+(?:koi\s+)?galti\s+(?:nahi|nhi)|gave (?:the |my )?(?:full|correct|complete|right) address|same address\b.*\balways"
            r"|(?:address|pata)\s+(?:to\s+|toh\s+|bilkul\s+|ekdu?a?m\s+)*(?:sahi|theek|thik|poora|pura)\s+(?:hai|h|tha|hi|diya)\b|(?:address|pata|ghar)\s+(?:to\s+|toh\s+)?(?:sahi|theek|thik)\s+(?:hi\s+)?(?:likha|diya|dala)\b|(?:पता|एड्रेस|घर)\s+(?:तो\s+)?(?:सही|ठीक)\s+(?:ही\s+)?(?:लिखा|दिया|डाला)|(?:पता|एड्रेस)\s+(?:तो\s+|बिल्कुल\s+|एकदम\s+)*(?:सही|ठीक|पूरा)\s+(?:है|था|ही)|முகவரி\s+(?:\S+\s+)?(?:சரியா|சரி\s*தான்)|address\s+correct\s+(?:dhan|than)"
        ),
    ),
}
# "Sorry, I missed your call" agrees with the courier. A question, a plan or an "if" is not a claim.
_AGREES = _(
    r"\bi (?:was not|wasn'?t) (?:at )?home|phone (?:was|is) (?:switched )?off|(?:missed|could not take|couldn'?t take|did not pick|didn'?t pick)\s+(?:\w+\s+){0,2}call|ghar (?:pe|par) nahi (?:tha|thi)|collect|pick\s*up|घर पर नहीं (?:था|थी)|வீட்டில் இல்லை"
    r"|^\W*if\b|^\W*(?:did|was|were|is|has)\b.*\?|\?\s*$|\bkya\W*$|(?:right|correct|sahi|theek)\b.*\b(?:but|lekin|par)\b.*(?:missing|wrong|galat|nahi)"
    r"|address\b.*\b(?:except|bas|sirf|ya nahi|missing|add karo)\b|ghar (?:pe|par|pr) (?:tha|thi|the) (?:nahi|nhi)|\bso rah[aei]\b|सो रह|sleeping|asleep|home\s?town|cancel in time|nobody told"
)
_ASKS_BACK = _(r"who (?:said|told)|kab|कब")  # "when did I refuse?" is a claim put as a question
DECISIONS = {
    "customer_supported": "The evidence supports the customer",
    "courier_supported": "The evidence supports the courier's reason",
    "not_established": "Cannot be established from the evidence",
}
NIGHT = (21, 6)


def claims(text: str, reason: str) -> list[str]:
    folded = nlu.fold(text)
    if _AGREES.search(folded) and not _ASKS_BACK.search(folded):
        return []
    return [
        key
        for key, (_label, against, pattern) in CLAIMS.items()
        if (against is None or reason in against) and pattern.search(folded)
    ]


def heard(case: dict, text: str) -> list[str]:
    """The claims in this message. "Yes, the address is right", to an address we just read back, disputes nothing."""
    found = claims(text, case["reason"])
    if "address" in (case.get("pending") or {}) and case["state"] == cases.CONFIRMING:
        found = [c for c in found if c != "address_right"]
    return found


def note(case: dict, text: str, message_id: str | None) -> bool:
    """Record a contradiction. The carrier's reason is copied, so a later NDR cannot overwrite what was disputed."""
    found = heard(case, text)
    if not found:
        return False
    old = case.get("dispute")
    if old and old["ndr_id"] == case["ndr_id"]:
        new = [c for c in found if c not in old["claims"]]
        if not new or old["status"] != "open":
            return False
        old["claims"] += new
        old["messages"] = [*old["messages"], message_id]
    else:
        case["dispute"] = {
            "ndr_id": case["ndr_id"],
            "status": "open",
            "at": iso(),
            "claims": found,
            "messages": [message_id],
            "carrier": {k: case[k] for k in ("reason", "remark", "attempt_no", "attempted_at")},
            "decision": None,
        }
    cases.event(
        case, "customer", "dispute", "Customer disputes the courier's reason",
        detail=", ".join(CLAIMS[c][0].lower() for c in found),
    )  # fmt: skip
    return True


def at_night(value: str | None) -> bool:
    at = parse_iso(value)
    return bool(at) and (at.astimezone(IST).hour >= NIGHT[0] or at.astimezone(IST).hour < NIGHT[1])


def has_house_number(line1: str | None) -> bool:
    return bool(re.match(r"\s*(?:\w+[\s.-]*){0,3}?\d", (line1 or "").split(",")[0]))


# Words that would appear in a field name if the TMS supplied this kind of proof.
PROOF = {
    "Call log or recording": ("call", "recording", "ivr"),
    "Location of the attempt": ("geo", "lat", "lng", "gps", "location"),
    "Photo or doorstep proof": ("photo", "image", "pod", "proof"),
    "One-time code from the customer": ("otp",),
}


def _fields(obj, prefix="") -> set[str]:
    if isinstance(obj, dict):
        return {k.lower() for k in obj}.union(*(_fields(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(_fields(v) for v in obj)) if obj else set()
    return set()


def evidence(case: dict, shipment: dict | None) -> list[dict]:
    """What is on record, what it can and cannot show, and what is missing. `shipment` is the TMS answer, or None."""
    d = case.get("dispute")
    carrier = d["carrier"] if d else {k: case[k] for k in ("reason", "remark", "attempt_no", "attempted_at")}
    out = [
        {
            "item": "Courier's reason and remark", "have": True, "source": "TMS, NDR feed", "at": carrier["attempted_at"],
            "shows": carrier["remark"] or "No remark was sent",
            "limit": "Typed by the courier. It is a statement, not proof.",
        }
    ]  # fmt: skip
    at = parse_iso(carrier["attempted_at"])
    if at:
        clock = at.astimezone(IST).strftime("%-d %b, %-I:%M %p")
        night = at_night(carrier["attempted_at"])
        out.append(
            {
                "item": "Time of the attempt", "have": True, "source": "TMS, NDR feed", "at": carrier["attempted_at"],
                "shows": f"{clock} IST" + (", between 9 pm and 6 am" if night else ""),
                "limit": "Unusual for a doorstep attempt. Ask if this is the visit or the time it was entered."
                if night
                else "We cannot tell if this is the visit or the time it was entered.",
            }
        )  # fmt: skip
    if carrier["reason"] == "ADDRESS_ISSUE":
        address = cases.private(case).get("address") or {}
        if "house number" in (carrier["remark"] or "").lower() and "ADDRESS_UPDATED" not in case["outcomes"]:
            has = has_house_number(address.get("line1"))
            out.append(
                {
                    "item": "Address on file", "have": True, "source": "TMS, NDR feed", "at": None,
                    "shows": "It does contain a house number" if has else "It has no house number",
                    "limit": "This disagrees with the remark." if has else "This agrees with the remark.",
                }
            )  # fmt: skip
    if shipment is None:
        out.append(
            {"item": "Shipment history", "have": False, "source": "TMS, shipment", "at": None, "shows": "Not read yet", "limit": "The TMS did not answer. Try again."}
        )  # fmt: skip
        return out
    events = [e for e in shipment.get("timeline") or [] if isinstance(e, dict)]
    failed = [e for e in events if "FAIL" in str(e.get("event", "")).upper()]
    out.append(
        {
            "item": "Shipment history", "have": bool(events), "source": "TMS, shipment", "at": failed[-1].get("at") if failed else None,
            "shows": f"{len(events)} events, {len(failed)} failed deliver{'y' if len(failed) == 1 else 'ies'}. The NDR counts attempt {carrier['attempt_no']}",
            "limit": "Fewer failures on record than attempts counted." if len(failed) < (carrier["attempt_no"] or 1) else "Counts agree.",
        }
    )  # fmt: skip
    seen = _fields(shipment)
    for item, words in PROOF.items():
        have = any(re.search(rf"(?:^|_){w}", f) for f in seen for w in words)
        out.append(
            {
                "item": item, "have": have, "source": "TMS, shipment", "at": None,
                "shows": "Present in the TMS answer" if have else "The TMS does not send this",
                "limit": "Open it in the TMS." if have else "Ask the courier hub for it.",
            }
        )  # fmt: skip
    return out


def decide(case: dict, operator: str, verdict: str, text: str) -> None:
    d = case["dispute"]
    title = "changed the decision on the dispute" if d["status"] == "decided" else "decided the dispute"
    d["status"] = "decided"
    d["decision"] = {"verdict": verdict, "by": operator, "at": iso(), "note": text}
    cases.event(case, "human", "dispute_decided", f"{operator} {title}", detail=DECISIONS[verdict])
