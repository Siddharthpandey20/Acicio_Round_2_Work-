"""The last look before a change is sent.

The agent reads one message at a time, so a wrong reading can survive until the customer says yes without looking.
Here the finished change is compared with the whole conversation, twice:

1. Rules: is every number the customer gave for the address really in the address? Runs in our process only.
2. Model: does the day, the time and the kind of change fit what they wrote? It sees protected text without any address.

Either one can hold a change back and have the customer asked once more. Neither can release one, and when the model
does not answer, the clear yes counts as before.
"""

import re

from . import cases, llm, nlu
from .clock import now_ist

KEEP = 16  # messages. A longer chat is with a person by then
SURE = 0.8

_N = r"\d{1,7}(?:\s*[/-]\s*\d{1,4})*"  # 21, 14/7, 8-2-31
_NUMBER = re.compile(rf"(?<![\d./-]){_N}(?![\d/])")
_BLOCK = re.compile(r"(?<![a-z])[a-z]{1,2}-(?=\d)")  # "B-14" is number 14 of block B
_NOT_A_HOUSE = re.compile(
    r"\b\d{1,2}\s*(?:st|nd|rd|th)\b|\b\d{1,2}\s*(?:tarikh|dec\w*|jan\w*|तारीख|दिसंबर|தேதி|டிசம்பர்)|\+?\d(?:[\s-]?\d){8,}"
    r"|\bfrom \d{1,2} to \d{1,2}\b|\b\d{1,2} se \d{1,2} (?:tak|ke)\b"
)
_ABOUT_DIGITS = re.compile(r"extra|digit|zyada|chhoot|choot|छूट|ज्यादा|अंक|ஜாஸ்தி|விட்டு")  # "one 2 too many"
_CORRECTS = re.compile(
    r"(?<![a-z])(?:sorry|not|no|nahi|nahin|nhi|galat|wrong|instead|actually|correct|sahi|oops|typo|mistake|illa|illai|thappu)(?![a-z])"
    r"|नहीं|गलत|सॉरी|सही|இல்ல|தப்பு|சாரி|மன்னி|மாத்தி"
)
_DROPPED = re.compile(  # "not B-14", "452001 nahi", "7 की जगह 77"
    rf"(?<![a-z])(?:not|no|instead of)\s+(?:[a-z]{{1,2}}[\s/-]*)?({_N})"
    rf"|(?<![\d/-])({_N})(?:\s*[a-z])?\s*(?:\.{{2,}}\s*)?(?:nahi|nahin|nhi|illa|illai|ki jagah|ke badle|नहीं|नही|की जगह|के बदले|இல்ல|க்கு பதில)"
)


def _numbers(text: str) -> list[str]:
    return [re.sub(r"\s", "", n) for n in _NUMBER.findall(_BLOCK.sub("", text))]


def note(case: dict, text: str, u: nlu.Understanding, asked: str, protected: str) -> None:
    """Remember one message in the form the last look needs. Kept encrypted, like the chat itself."""
    line = {"asked": asked, "said": protected, "wrong": u.has("no", "change_address") and not u.no_landmark}
    if u.has_address:
        folded = _NOT_A_HOUSE.sub(" ", nlu.HOUR.sub(" ", nlu.HOUR_RANGE.sub(" ", nlu.fold(text))))
        folded = _BLOCK.sub("", folded)
        about = _ABOUT_DIGITS.search(folded)
        line["numbers"] = [n for n in _numbers(folded) if not (about and len(n) == 1)]
        line["dropped"] = [re.sub(r"\s", "", a or b) for a, b in _DROPPED.findall(folded)]
        line["fixes"] = bool(_CORRECTS.search(folded))
    chat = cases.unseal(case.get("chat")).get("lines", [])
    case["chat"] = cases.seal({"lines": [*chat, line][-KEEP:]})


def missing_numbers(chat: list[dict], address: dict) -> list[str]:
    """Numbers they gave for the address that are neither in it nor taken back by them."""
    line1, landmark, pincode = (nlu.fold(str(address.get(k) or "")) for k in ("line1", "landmark", "pincode"))
    saved = {*_numbers(line1), *_numbers(landmark), *re.findall(r"\d+", f"{line1} {landmark}")}
    turned_down = max((i for i, x in enumerate(chat) if x["wrong"] and not x.get("numbers")), default=-1)
    lines, out = [x for x in chat[turned_down + 1 :] if x.get("numbers")], []
    dropped = {n for x in lines for n in x["dropped"]}
    pins = [n for x in lines for n in x["numbers"] if len(n) == 6 and n.isdigit() and n not in dropped]
    if pins and pins[-1] != pincode:
        out.append(pins[-1])  # of several pincodes the last one counts
    for i, line in enumerate(lines):
        if any(x["fixes"] or x["dropped"] for x in lines[i + 1 :]):
            continue  # they corrected themselves later, and that message is looked at too
        out += [
            n for n in line["numbers"] if len(n) < 5 and n not in saved and n not in dropped and n not in out
        ]
    return out


_CLOCK = re.compile(r"(?<![\d:.])(1[0-2]|[1-9])(?:[:.][0-5]\d)?\s*([ap])\.?m(?![a-z])")


def clock_objects(chat: list[dict], slot: str) -> bool:
    """They wrote "9 pm" and nothing about a morning, and the change is for the morning. Or any other half of the day."""
    said = " ".join(nlu.fold(x["said"]) for x in chat)
    hours = {(int(h) % 12) + (12 if half == "p" else 0) for h, half in _CLOCK.findall(said)}
    if not hours or nlu.SLOT_WORDS[slot].search(said):
        return False
    if slot == "afternoon":
        return min(hours) >= 17 or max(hours) < 10
    return min(hours) >= 16 if slot == "morning" else slot == "evening" and max(hours) < 12


def ask_model(case: dict, change: list[str]) -> llm.Opinion:
    chat = [
        {"we_asked": x["asked"], "customer": x["said"]}
        for x in cases.unseal(case.get("chat")).get("lines", [])
    ]
    return llm.review(chat, change, now_ist().date(), case["reason"])


def objects(opinion: llm.Opinion) -> bool:
    return (
        bool(opinion.reading)
        and opinion.reading.verdict == "different"
        and opinion.reading.confidence >= SURE
    )
