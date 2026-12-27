"""Deterministic language understanding for English, Hindi, Hinglish and Tamil.

This runs on every message, inside our own process, before any LLM is considered. It is
the only component that ever sees raw address text. The LLM is a second opinion for
messages this module cannot place, and it only receives redacted text.
"""

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from . import schedule

DEV = "\u0900-\u0963\u0966-\u097f"
TAM = "\u0b80-\u0bff"


@dataclass
class Understanding:
    language: str | None = None
    intents: list[str] = field(default_factory=list)
    date: str | None = None
    slot: str | None = None
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    bad_pincode: str | None = None
    swap: tuple[str, str] | None = None  # (new, old) in "it is 21, not 12"
    not_slot: str | None = None  # the one time of day they cannot do, when no day was turned down
    no_landmark: bool = False
    not_then: bool = False  # turned a time down and named no other: "tomorrow evening will be difficult"
    # The questions ("slot", "address", "prepaid") this is a plain yes to. Nothing else may release a change.
    agrees: frozenset[str] = frozenset()
    confirms_number: str | None = None  # "yes, 41 is right": only good for an address that has it
    other_day: bool = False  # another day, and nothing said about the time
    agrees_return: bool = False  # the same for sending the parcel back, which cannot be undone
    old_address: bool = False  # "leave the old address as it is": no new one is coming
    no_first: bool = False  # opens with a bare "no, ...", which answers our question before anything else
    confidence: float = 0.0
    source: str = "rules"  # rules | llm | both
    why: str = ""  # the model's reason, for the desk
    opening: str = ""  # a checked sentence from the model that may open the reply
    note: str = ""  # which reading was followed when two were made

    def has(self, *names: str) -> bool:
        return any(n in self.intents for n in names)

    @property
    def has_address(self) -> bool:
        return any((self.line1, self.landmark, self.pincode, self.bad_pincode, self.swap))

    def public(self) -> dict:
        """What may be shown in the timeline: which fields were found, never the address itself."""
        out = {
            k: v
            for k, v in asdict(self).items()
            if k in ("language", "intents", "date", "slot", "source", "why", "note") and v
        }
        if self.not_then:
            out["intents"] = [*self.intents, "time_off"]
        out["confidence"] = round(self.confidence, 2)
        out["address_fields"] = [
            k for k in ("line1", "landmark", "pincode", "bad_pincode") if getattr(self, k)
        ]
        return out


_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")} | {
    ord(c): str(i) for i, c in enumerate("௦௧௨௩௪௫௬௭௮௯")
}


def tidy(text: str) -> str:
    """Safe normalisation that keeps the text presentable (used for address values)."""
    text = unicodedata.normalize("NFC", text).translate(_DIGITS)
    text = re.sub(r"[\u200b-\u200d\ufeff]", "", text)
    text = re.sub(
        r"(?<=[^\s,.;:!?।-])[ \t]*[\r\n]+\s*(?=\S)", ", ", text.strip()
    )  # a new line ends a thought
    return re.sub(r"\s+", " ", text).strip()


def _plain_width(text: str) -> str:
    """Full-width letters and digits, as some keyboards send them: ＳＴＯＰ."""
    return re.sub(r"[\uff01-\uff5e]", lambda m: chr(ord(m.group()) - 0xFEE0), text)


def _unstretch(m: re.Match) -> str:
    """ "yesss", "pleaseee", "haaan": two of a letter only where the word has two."""
    left, right = re.search(r"[^\W\d_]*$", m.string[: m.start()])[0], re.match(r"[^\W\d_]*", m.string[m.end() :])[0]  # fmt: skip
    known = globals().get("VOCABULARY", ())
    if not right and left + m[1] in known:
        return m[1]
    return m[1] * 2 if left + m[1] * 2 + right in known else m[1]


def fold(text: str, lower: bool = True) -> str:
    """Lossy normalisation for matching: case, nukta and chandrabindu spelling variants."""
    text = (
        unicodedata.normalize("NFD", _plain_width(tidy(text)).lower() if lower else _plain_width(tidy(text)))
        .replace("\u093c", "")
        .replace("सुभह", "सुबह")
        .replace("\u0901", "\u0902")
    )
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")
    text = re.sub(r"([^\W\d_])\1{2,}", _unstretch, text)
    # Kongu and temple Tamil end the polite form in -ngo: பண்ணுங்கோ, pannungo.
    return re.sub(r"ங்கோ(?![\u0b80-\u0bff])", "ங்க", re.sub(r"(?<=[a-z][ua]n)go(?![a-z])", "ga", text))


def rx(*terms: str) -> re.Pattern:
    """Whole-word match for Latin and Devanagari, word-prefix match for Tamil (suffixes inflect)."""
    parts = []
    for term in terms:
        term = term if term.isascii() else fold(term, lower=False)  # keep \\S from becoming \\s
        if re.search(f"[{TAM}]", term):
            # Dropping a final pulli lets the stem match its case endings: ஆன்லைன் -> ஆன்லைனில்.
            parts.append(rf"(?<![{TAM}]){term.removesuffix(chr(0x0BCD))}")
        elif re.search(f"[{DEV}]", term):
            parts.append(rf"(?<![{DEV}]){term}(?![{DEV}])")
        else:
            parts.append(rf"(?<![a-z0-9]){term}(?![a-z0-9])")
    return re.compile("|".join(parts))


# Language --------------------------------------------------------------------------------

HINGLISH = rx(
    "hai", "hain", "nahi", "nahin", "nhi", "haan", "han", "kal", "parso", "parson", "aaj", "subah", "dopahar",
    "dopehar", "shaam", "sham", "bhaiya", "bhai", "karo", "kar", "karna", "karta", "karti", "kardo", "do", "dena", "dedo",
    "bhej", "bhejo", "bhejna", "bhejdo", "mein", "mai", "main", "mera", "meri", "mujhe", "maine", "ghar", "tha", "thi",
    "tum", "aap", "log", "kya", "kyun", "kyu", "kaun", "kaise", "kab", "ke", "ki", "ka", "ko", "se", "paas", "galat",
    "sahi", "theek", "thik", "chahiye", "wapas", "wapis", "lelo", "lunga", "lungi", "abhi", "baad", "mat", "band",
    "paisa", "paise", "nakad", "aa", "jao", "jana", "aana", "aao", "batao", "accha", "acha", "toh", "raha", "rahe", "hoon",
    "hu", "ek", "baje", "wala", "pehle", "phir", "bilkul", "bekaar", "pagal", "ji", "somvar", "mangalvar", "budhvar",
    "guruvar", "shukravar", "shanivar", "ravivar", "makan", "gali",
)  # fmt: skip
ENGLISH = rx(
    "the", "is", "are", "was", "i", "my", "you", "please", "yes", "not", "tomorrow", "today", "want", "can", "will",
    "deliver", "address", "correct", "it", "this", "what", "how", "when", "where", "have", "send", "and", "in", "at",
    "sorry", "come", "after", "day", "order", "ordered", "never", "wrong", "near", "me", "no", "don't", "dont",
)  # fmt: skip
TANGLISH = rx(
    "naalai", "nalai", "naalaikku", "nalaikku", "kaalai", "kaalaila", "maalai", "mathiyam", "vendum", "venum", "vendam",
    "venam", "illai", "illa", "aama", "aamaa", "seri", "sari", "enna", "epdi", "inniku", "innaikku", "pannunga", "anuppunga",
    "vaanga", "mugavari", "panam", "naan", "enakku",
)  # fmt: skip


ANY_LANGUAGE = {
    "yes",
    "yes please",
    "yes correct",
    "correct",
    "confirm",
    "confirmed",
    "sure",
    "done",
    "fine",
    "thanks",
    "thank you",
    "no",
    "it",
}


def detect_language(text: str) -> str | None:
    """None means "no evidence" (e.g. 'STOP', '400021', 'ok'): keep the current language."""
    folded = fold(text)
    if re.search(f"[{TAM}]", folded):
        return "ta"
    if re.search(f"[{DEV}]", folded):
        return "hi"
    if re.sub(r"[^\w ]", "", folded).strip() in ANY_LANGUAGE:
        return None
    folded = folded.replace("'ll do", "'ll")  # "that'll do" is English
    ta, hing, en = (len(p.findall(folded)) for p in (TANGLISH, HINGLISH, ENGLISH))
    if ta and ta >= hing and ta >= en:
        return "ta"
    if hing and hing >= en:
        return "hinglish"
    if en >= 2 or (en and not hing and len(folded.split()) <= 3 and folded not in {"no", "it"}):
        return "en"
    return None


# Dates and slots ---------------------------------------------------------------------------

DAY_WORDS = [
    (2, rx("day after tomorrow", "day after tmrw", "overmorrow", "parso", "parson", "parsoo", "परसों", "परसो",
           "நாளை மறுநாள்", "நாளைமறுநாள்", "நாளை மறுநாளை", "நாளன்னை", "நாளான்னை", "நாளன்னிக்", "நாளான்னிக்", "naala?i\\w* maru\\s?na+l\\w*", "naalaniku", "na+la+n+i+k+u", "na+la+n+a+i?k+u", "prso", "parsu")),
    (0, rx("today", "tonight", "this evening", "is sha+m", "इस शाम", "aaj", "aj", "आज", "இன்று", "இன்னைக்", "இன்னிக்", "innai?k+u", "inniku", "innaikku", "indru")),
    (1, rx("बिहान", "bihaan", "tomorrow", "tommorow", "tomorow", "tommorrow", "tmrw", "tmr", "2moro", "2morrow", "काल्ह", "kaalh", "tomo", "tom(?= (?:morning|evening|eve|afternoon|noon))", "kl(?= (?:dophr|dopeher|dopehar|morning|evening|afternoon|bhej|aa|aana|aao|to|tk|tak|subh|de|shm|sbh|sbha|dphr|ko|subah|subha|shaam|sham|shyam|dopahar))", "kal", "कल", "टुमारो", "टुमॉरो", "டுமாரோ", "நாளை", "நாளைக்", "naalai",
           "nalai", "naalaikku", "nalaikku", "nalaiku", "nalaki", "naalaiku")),
]  # fmt: skip
WEEKDAYS = [
    rx(
        "monday",
        "mon",
        "thingal",
        "thingakizhamai",
        "somvar",
        "somwar",
        "somvaar",
        "सोमवार",
        "मंडे",
        "மண்டே",
        "திங்கள்",
        "திங்கட்",
        "திங்கக்",
    ),
    rx(
        "tuesday",
        "tue",
        "tues",
        "sevvai",
        "mangalvar",
        "mangalwar",
        "mangal",
        "मंगलवार",
        "मंगल",
        "ट्यूसडे",
        "செவ்வாய்",
        "டியூஸ்டே",
    ),
    rx(
        "wednesday",
        "weds",
        "wed",
        "budhan",
        "pudhan",
        "puthan",
        "budhvar",
        "budhwar",
        "budh",
        "बुधवार",
        "बुध",
        "वेडनेसडे",
        "வெட்னஸ்டே",
        "புதன்",
    ),
    rx(
        "thursday",
        "thu",
        "thurs",
        "viyazhan",
        "viya[lz]h?an",
        "vyazhan",
        "guruvar",
        "guruwar",
        "guru[vw]a+r",
        "b(?:i|ri)h?asp[ai]th?i?",
        "birasp[ai]th?i?",
        "b(?:r|ri)haspat(?:i|iwar|ivaar)?",
        "biph[ae]y?",
        "बिरस्पत",
        "बिरस्पति",
        "बिहस्पत",
        "बिफे",
        "brihaspativar",
        "गुरुवार",
        "गुरवार",
        "गुरूवार",
        "गुरु(?=\\s+(?:को|ही|या|में|नहीं|रखो|तक|के))",
        "बृहस्पतिवार",
        "बृहस्पत",
        "बृहस्पति",
        "बीफे",
        "वीरवार",
        "veervar",
        "थर्सडे",
        "जुमेरात",
        "jumm?e?raat",
        "jumm?erat",
        "தர்ஸ்டே",
        "வியாழ",
    ),
    rx(
        "friday",
        "fri",
        "velli",
        "shukravar",
        "shukrawar",
        "शुक्रवार",
        "शुक्र(?=\\s+(?:को|ही|या|में|नहीं|रखो|तक|के))",
        "फ्राइडे",
        "जुमा",
        "जुमे",
        "जुम्मे",
        "जुम्मा",
        "jumm?[ae]h?",
        "வெள்ளி",
    ),
    rx(
        "saturday",
        "(?<!i )(?<!we )sat",
        "sani",
        "shanivar",
        "shaniwar",
        "शनिवार",
        "शनि(?=\\s+(?:को|ही|या|में|नहीं|रखो|तक|के))",
        "சனி",
    ),
    rx(
        "sunday",
        "(?<!the )sun",
        "nyayiru",
        "ravivar",
        "raviwar",
        "itvar",
        "itwar",
        "रविवार",
        "इतवार",
        "संडे",
        "ஞாயிறு",
        "ஞாயிற்று",
    ),
]
MONTHS = [
    rx("jan", "january", "जनवरी", "ஜனவரி"), rx("feb", "february", "फरवरी", "பிப்ரவரி"),
    rx("mar", "march", "मार्च", "மார்ச்"), rx("apr", "april", "अप्रैल", "ஏப்ரல்"), rx("may", "मई", r"மே(?![\u0b80-\u0bff])"),
    rx("jun", "june", "जून", "ஜூன்"), rx("jul", "july", "जुलाई", "ஜூலை"), rx("aug", "august", "अगस्त", "ஆகஸ்ட்"),
    rx("sep", "sept", "september", "सितंबर", "செப்டம்பர்"), rx("oct", "october", "अक्टूबर", "அக்டோபர்"),
    rx("nov", "november", "नवंबर", "நவம்பர்"), rx("dec", "december", "दिसंबर", "டிசம்பர்"),
]  # fmt: skip
SLOT_WORDS = {
    "morning": rx("early hours", "(?<=tomorrow )mourning", "(?<=today )mourning", "(?<=day )mourning", "tadke", "तड़के", "विहान", "भोरे", "भोर", "bhore", "வெள்ளன", "வெள்ளென", "vellana", "விடிஞ்ச", "விடிய", "அதிகாலை","morning", "mornings", "mrng", "mng", "morng", "mrg", "subah", "subha", "savere", "forenoon", "before noon", "before lunch", "first half", "kalaila", "savera", "subeh", "सुबह", "सवेरे", "सवेरा", "सबेरे", "सुबे", "मॉर्निंग", "மார்னிங்", "காலை", "kaalai", "kaalaila", "kalaila"),
    "afternoon": rx("ma+dh?h?ya+na+m","afternoon", "(?<!before )noon", "second half", "aftn", "aft?rnoon", "aftnoon", "dopahr", "dopahar", "dopeher", "dophr", "dupeher", "dopehar", "dophar", "dupahar", "(?<!before )lunch", "लंच(?!\\s+(?:से|के)\\s+(?:पहले|बाद))", "दोपहर", "दुपहर", "दोपहरी", "दुपहरी", "दुपहरिया", "आफ्टरनून", "ஆஃப்டர்நூன்", "மதியான", "மதியம்", "மதிய", "மத்தியான", "மத்யான", "பிற்பகல்", "mathiyam", "madhiyam", "mad?h?th?[iy]+ya*nam\\w*", "math?iyanam\\w*", "madhiy?anam\\w*"),
    "evening": rx("(?<=war |aaj |kal |rso )shyam", "sa+y+a*n+dh?ra+m","(?:last|aa?khri|aakhiri)\\s+slot", "(?:आखिरी|लास्ट)\\s+स्लॉट", "(?<!before )(?<!last )evening", "(?<!before )eve", "evng", "evening's", "shaam", "sham", "night", "tonight", "raat", "sanjh", "evn", "शाम", "साम", "सांझ", "संझा", "sanjha", "sanjhya", "संध्या", "रात", "इवनिंग", "ईवनिंग", "நைட்", "ஈவினிங்", "ஈவ்னிங்", "ராத்திரி", "சாய்ந்தர", "மாலை", "இரவு", "சாயங்கால", "சாயந்திர", "சாயந்தர", "maalai", "malai", "saa?ya+n?g{0,2}a+l\\w*"),
}  # fmt: skip
ANYTIME = rx("any time", "anytime", "kabhi bhi", "kisi bhi time", "whenever", "कभी भी", "किसी भी समय", "எப்போது வேண்டுமானாலும்", "எப்ப வேணா")  # fmt: skip
# Words that push the date or slot before them out of consideration.
PAST = rx("nahi tha", "nahin tha", "nahi thi", "nhi tha", "nhi thi", "tha", "thi", "नहीं था", "नहीं थी", "था", "थी", "இல்லை", "was", "wasn't", "yesterday")  # fmt: skip
UNAVAILABLE = rx(
    "mat", "मत", "not available", "not at home", "not home", "won't be", "wont be", "will not be", "can't", "cannot", "cant", "busy", "not possible",
    "nahi hoon", "nahi hu", "nahi hun", "nahi rahunga", "nahi rahungi", "nahi rahenge", "nahi milunga", "nahi ho payega", "nahi", "nhi", "nahin",
    "closed?", r"band\s+(?:rah\w*|reh\w*|hai|h|hota)", r"बंद\s+(?:रहत\S*|रहेग\S*|है|होत\S*)", "नही", "नहीं हूं", "नहीं रहूंगा", "नहीं रहूंगी", "नहीं", "இருக்க மாட்டேன்", "முடியாது", "வேண்டாம்", "வேணாம்", "வராதீ", "வரவேண்டாம்",
    "varaatheenga", "varatheenga", "varadheenga", "vara vendam", "vendam", "venda", "venam", "mudiyathu", "mudiyadhu",
    r"(?:i'm|im|i am|we're|we are) out(?! of)", "won't work", "wont work", "not good", "not free", "not there", "not around", "be out", "out of (?:town|station)", "illa", "illai", "இல்ல", r"no(?=\s*$)",
)  # fmt: skip
CLAUSE = re.compile(
    r"[,.;!?।\n]+|(?<![a-z])(?:because|coz|kyu?n?ki|kyonki|yenna)(?![a-z])|क्योंकि|क्यूंकि|ஏன்னா|ஏனென்றால்|(?:(?<=bhej do)|(?<=bhej dena)|(?<=भेज दो)|(?<=भेज देना)|(?<=कर दो))\s+(?=\S)|(?<![a-z])(?:but|lekin|par|magar|instead|so|then|toh)(?![a-z])|लेकिन|मगर|ஆனால்|அதனால(?![\u0b80-\u0bff])|इसलिए|(?<![a-z])(?:isliye|adhanala|athanala|that's why)(?![a-z])|(?:(?<=है)|(?<=हैं)|(?<=में)|(?<=हूं)|(?<=hai)|(?<=hain))\s+(?:तो|to)(?=\s)"
)
HOUR_RANGE = re.compile(
    r"(?<!\d)(\d{1,2})(?:[:.]\d{2})?\s*(am|pm)?\s*(?:லேர்ந்து|லேந்து|லிருந்து|ல\s+இருந்து|la\s+irundh?u|lerndhu|to|-|–|and|se|से)\s*(\d{1,2})(?:[:.]\d{2})?\s*(am|pm|baje|bje|o'?clock|बजे|மணி|க்குள்ள?|kulla)"
)
HOUR = re.compile(
    r"(?<!\d)(\d{1,2})(?:[:.]\d{2})?\s*(am|pm|a\.m|p\.m|ish(?![a-z])|baje|bje|baj(?![a-z])|बज(?!े)|o'? ?clock|बजे|மணி)|(?:after|before|by|around)\s+(\d{1,2})(?!\d|\s*(?:(?:st|nd|rd|th)(?![a-z])|day|din|dec|jan))(?:[:.][0-5]\d(?!\d))?(?:\s*([ap])\.?m(?![a-z]))?"
    r"|(?<![a-z])at\s+(\d{1,2})(?:[:.][0-5]\d)?(?=\s*(?:$|[.!]|please|pls|sharp|ok))"
    r"|(?<![\d/:.-])(1[0-2]|[1-9])(?:(?:[:.][0-5]\d)?\s+(?:ke\s+baad|के\s+बाद)|[:.][0-5]\d\s*(?:ku|க்கு)\s*(?:mela|apra?m|மேல|அப்புறம்))(?![a-z\u0900-\u0963])"
)
ASKS_THE_DATE = re.compile(
    r"(?<![a-z])(?:today|aaj)\s+(?:is\s+|to\s+)?(?:the\s+)?\d{1,2}(?:st|nd|rd|th|\s+tarikh)?\s*(?:right|hai\s+na|na|no|isn't\s+it|correct)?\s*\?"
    r"|आज\s+(?:तो\s+)?\d{1,2}(?:\s+तारीख)?\s*(?:है)?\s*(?:ना|न)?\s*\?|(?:இன்னைக்கு|இன்னிக்கு|இன்று)\s+\d{1,2}(?:ம்)?(?:\s*தேதி)?\s*(?:தானே|தான)?\s*\?"
)
# "Good evening, send it in the morning" and "I work nights" name a time nobody asked for.
NOT_A_TIME = re.compile(
    r"(?<![a-z])(?:good|gud|very good|shubh)\s+(?:morning|mrng|evening|eve|afternoon|noon|night)(?![a-z])"
    r"|(?<![a-z])(?:work|working|duty|shift|office)\s+(?:is\s+)?(?:at|in|till|until|on|during)?\s*(?:the\s+)?(?:night|morning|evening|afternoon)s?(?![a-z])"
    r"|(?<![a-z])(?:night|morning|evening|afternoon)\s+(?:shift|duty)(?![a-z])"
    r"|(?:நைட்|டே)\s+(?:ஷிப்ட்|ஷிஃப்ட்|டியூட்டி)|(?:नाइट|डे|रात\s+की|दिन\s+की)\s+(?:शिफ्ट|ड्यूटी)"
    r"|(?<![a-z])not\s+(?:after|before)\s+\d{1,2}(?:\s*(?:am|pm))?(?![\d:])"
)


def _slot_from_hour(m: re.Match) -> str:
    hour, unit = int(next(g for g in m.groups() if g and g.isdigit())), m.group(2) or m.group(4) or ""
    if re.search(r"before\s*$", m.string[: m.start()]) or m.group().startswith("before"):
        hour = hour - 1 or 12  # "before 12" is the morning
        if unit.startswith("p") and hour == 11:
            unit = "am"
    if unit.startswith("p") and hour < 12:
        hour += 12
    elif not unit.startswith("a") and 1 <= hour <= 7:
        hour += 12
    return "morning" if hour < 12 else "afternoon" if hour < 16 else "evening"


BARE_RANGE = re.compile(
    r"(?<![\d/-])(\d{1,2})\s*(?:-|to|and|se|से)\s*\d{1,2}(?![\d/-])(?!\s*(?:din|days?|दिन|ghant|hour|hafte|log))"
)  # "tomorrow 10-12"


def _hour_slot(hour: int) -> str:
    hour += 12 if 1 <= hour <= 7 else 0
    return "morning" if hour < 12 else "afternoon" if hour < 16 else "evening"


def _start_of_range(m: re.Match) -> str:
    """ "between 2 and 4 pm" is an afternoon request: keep the hour it starts at."""
    start, own, end, unit = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)
    if not own and unit in ("am", "pm") and start % 12 > end % 12:
        own = "am" if unit == "pm" else "pm"
    if unit not in ("am", "pm", "மணி"):
        unit = "baje"  # "12 லேர்ந்து 4 க்குள்ள"
    return f"{start} {own or unit}".ljust(m.end() - m.start())


def _blank(text: str, m: re.Match) -> str:
    return text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]


def _dates_in(clause: str, today: date) -> list[tuple[int, date]]:
    found: list[tuple[int, date]] = []
    for pattern in (
        r"(?:after|in)\s+(?:exactly\s+|about\s+)?(\d{1,2}|two|three|four|five)\s+(?:exact\s+)?days?(?:\s+(?:from\s+)?(?:today|now))?",
        r"(\d{1,2}|two|three|four|five)\s+days?\s+(?:later|after|from (?:now|today))",
        r"(?:(?:aaj|aj|आज)\s+(?:se|से)\s+)?(?:(?:thik|theek|ठीक)\s+)?(\d{1,2}|do|teen|char|दो|तीन|चार)\s*(?:din|दिन)\s*(?:baad|bad|ke baad|के बाद|बाद)",
        r"(\d{1,2}|இரண்டு|ரெண்டு|மூன்று|மூணு|நான்கு|நாலு)\s*நாள்?\S*\s*(?:கழித்து|கழிச்சு|பிறகு|அப்புறம்)",
        r"(\d{1,2}|rendu|moonu|munu|naalu)\s*na+l\w*\s*(?:kazhi\w*|kalichu|apra?m|appuram)",
    ):
        for m in list(re.finditer(pattern, clause)):
            words = {"two": 2, "three": 3, "four": 4, "five": 5, "do": 2, "teen": 3, "char": 4, "दो": 2, "तीन": 3,
                     "चार": 4, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ரெண்டு": 2, "மூணு": 3, "நாலு": 4, "rendu": 2, "moonu": 3, "munu": 3, "naalu": 4}  # fmt: skip
            n = words.get(m.group(1)) or int(m.group(1)) if m.group(1).isdigit() or m.group(1) in words else 0
            found.append((m.start(), today + timedelta(days=n)))
            clause = _blank(clause, m)
    if m := re.search(
        r"in\s+(?:a|an|the\s+next|one|two|three|\d)\s*(?:couple\s+of\s+|few\s+|or\s+two\s+)?(?:hours?|hrs?)(?![a-z])",
        clause,
    ):
        found.append((m.start(), today))
    for m in rx("next week", "agle hafte", "agle week", "अगले हफ्ते", "அடுத்த வாரம்").finditer(clause):
        found.append((m.start(), today + timedelta(days=7)))
    for m in rx("next month", "agle mahine", "अगले महीने", "அடுத்த மாதம்").finditer(clause):
        found.append((m.start(), today + timedelta(days=30)))
    for offset, pattern in DAY_WORDS:
        while m := pattern.search(clause):
            found.append((m.start(), today + timedelta(days=offset)))
            clause = _blank(clause, m)
    for weekday, pattern in enumerate(WEEKDAYS):
        for m in pattern.finditer(clause):
            ahead = (weekday - today.weekday()) % 7
            ahead += _next_to(clause, m)  # "the day after Wednesday", "budhwar ke agle din"
            if not ahead and re.search(r"(?:next|agle|अगले|அடுத்த)\s*$", clause[: m.start()]):
                ahead = 7
            found.append((m.start(), today + timedelta(days=ahead)))
    for month, pattern in enumerate(MONTHS, 1):
        for m in pattern.finditer(clause):
            before = re.search(r"(\d{1,2})(?:st|nd|rd|th)?(?:\s+of)?\s*$", clause[: m.start()])
            after = re.match(r"\S*\s*(\d{1,2})(?!\d)", clause[m.end() :])
            if day := (before or after):
                found += _calendar(m.start(), int(day.group(1)), month, today)
    for m in re.finditer(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?(?![\d/-])", clause):
        found += _calendar(m.start(), int(m.group(1)), int(m.group(2)), today)
    for m in re.finditer(
        r"(?<!\d)(\d{1,2})\s*(?:tarikh|tareekh|(?:am|aam|um)?\s*(?:the+d?th?i|thethi|thedhi)(?![a-z])|तारीख|தேதி|ஆம் தேதி|ம் தேதி|-ம் தேதி)|(?<![\w/-])(\d{1,2})\s+(?:ko|को)(?![a-z])|(?<!\d)(\d{1,2})(?:st|nd|rd|th)(?![a-z])(?!\s*(?:cross|main|floor|street|lane|road|block|phase|stage))"
        r"|(?<![\w/-])(1[3-9]|2\d|3[01])\s+(?:ராத்திரி|இரவு|காலை|மதிய|சாயங்கால|மாலை|தான்\s+வ|रात|सुबह|दोपहर|शाम)"
        r"|(?<![\w/-])(1[3-9]|2\d|3[01])\s+(?:tak(?![a-z])|तक|varai|வரை)"
        r"|(?<![\w/-])(1[3-9]|2\d|3[01])\s+(?:ki\s+|की\s+)?(?:raat|rat|subah|dopahar|dopehar|shaam|sham|night|morning|afternoon|evening|रात|सुबह|दोपहर|शाम)(?![a-z])",
        clause,
    ):
        day = int(next(g for g in m.groups() if g))
        if not any(d.day == day for _, d in found):
            month = today.month if day >= today.day else today.month % 12 + 1
            found += _calendar(m.start(), day, month, today)
    return sorted(found)


_AFTER_IT = re.compile(
    r"\S*\s+(?:ke|के)\s+(?:agle\s+din|(?:theek\s+)?baad(?:\s+wale\s+din)?|अगले\s+दिन|बाद(?:\s+वाले\s+दिन)?)(?![a-z\u0900-\u0963])|\S*\s+(?:அடுத்த\s+நாள்|மறுநாள்|அப்புறம்|பிறகு)"
)
_BEFORE_IT = re.compile(
    r"\S*\s+(?:se|से)\s+(?:ek|एक)\s+(?:din|दिन)\s+(?:pehle|pahle|पहले)|\S*\s+(?:முந்தின|முந்தைய)\s+நா(?:ள்|ளே\S*)"
)


def _next_to(clause: str, m: re.Match) -> int:
    """+1 for "the day after Wednesday", -1 for "the day before", else 0."""
    head, tail = clause[: m.start()], clause[m.end() :]
    if re.search(r"(?<![a-z])day\s+after\s+(?:on\s+)?$", head) or _AFTER_IT.match(tail):
        return 1
    return -1 if re.search(r"(?<![a-z])day\s+before\s+$", head) or _BEFORE_IT.match(tail) else 0


def _calendar(pos: int, day: int, month: int, today: date) -> list[tuple[int, date]]:
    for year in (today.year, today.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            return []
        if (today - d).days < 60:
            return [(pos, d)]
    return []


EXCEPT_BEFORE = rx("except", "other than", "apart from", "but not", "anything but")
EXCEPT_AFTER = rx("ke alawa", "ke siwa", "ke badle", "ke bajaye?", "ki jagah", "se pehle", "se pahle", "के बजाय", "के बदले", "की जगह", "से पहले", "chhod ke", "chod ke", "छोड के", "chhod kar", "chhodkar", "chod kar", "chodkar", "के अलावा", "के सिवा", "छोड़कर", "தவிர")  # fmt: skip
# English puts the day on either side: "tomorrow is not possible", "not possible tomorrow".
EITHER_SIDE = re.compile(r"not (?!possible|good|there|around)|won|will|can|busy|be out|out of|closed")
WAS_AWAY = re.compile(
    r"(?<![a-z])(?:wasn't|wasnt|was not|weren't|were not|couldn't|could not|was)(?![a-z])|(?:nahi|nahin|nhi) (?:tha|thi)(?![a-z])|नहीं (?:था|थी)"
)
ENGLISH_NOT = re.compile(r"(?<![a-z])(?:don't|dont|do not) (?:deliver|come|send|bring)")
NOT_JUST_BEFORE = re.compile(r"(?<![a-z])(?:not|(?<!day )before)\s+(?:(?:on|for|this|in\s+the|the)\s+)?$")
NO_JUST_BEFORE = re.compile(r"(?<![a-z])no\s+(?:to\s+|on\s+)?$")  # "no sunday? ok thursday"
REACH = 34  # characters a negation can stand away from the day it rules out


# "Wednesday bolna tha" corrects the last message. It is not about the past.
I_MEANT = re.compile(
    r"(?<![a-z])(?:bolna|bolne|kehna|kahna|likhna|bol\s+raha|keh\s+raha|matlab)\s+(?:chah\w+\s+)?(?:tha|thi)(?![a-z])"
    r"|(?:बोलना|कहना|लिखना|मतलब)\s+(?:चाह\S+\s+)?(?:था|थी)"
)
# Getting the cash ready has its own day. It is only the delivery day if they name no other.
ERRAND = re.compile(
    r"(?<![a-z])(?:atm|salary|pay\s?day|tankhwa?h?|pagaa?r|withdraw\w*|sambalam)(?![a-z])|एटीएम|सैलरी|वेतन|तनख्वाह|पगार|ஏடிஎம்|சம்பள"
    r"|(?<![a-z])(?:get|arrange|draw|collect|have|take\s+out|keep|bring)\s+(?:(?:the|some|my|out)\s+)*(?:cash|money)(?![a-z])"
    r"|(?<![a-z])(?:cash|money|paisa|paise|paisey|payment)\s+(?:\w+\s+){0,2}?(?:nika\w*|aa\w*|aye\w*|mil\w*|ready|arrange\w*|come\w*)(?![a-z])"
    r"|(?:पैसा|पैसे|कैश|नकद|नगद)\s+(?:\S+\s+){0,2}?(?:निकाल|आ|मिल|तैयार)|(?:பணம்|பணத்த|காசு|காச|கேஷ்)\S*\s+(?:\S+\s+){0,1}?(?:எடு|வந்|வரு|கிடை|ரெடி)"
)
_LINK = r"(?:us|uss|is|iss)ke\s+(?:bhi\s+)?"
DAY_LATER = re.compile(
    rf"(?<![a-z])(?:{_LINK}(?:agle|dusre|doosre|baad\s+(?:wale|ke|vale))\s+din|(?:the\s+)?(?:next|following)\s+day|(?:the\s+)?day\s+after\s+that|agle\s+din)(?![a-z])"
    r"|(?:उसके|इसके)\s+(?:अगले|दूसरे|बाद\s+वाले|बाद\s+के)\s+दिन|अगले\s+दिन|(?:அதுக்கு|அதற்கு)\s+(?:அடுத்த|மறு)\s*நாள்\S*|அடுத்த\s+நாள்\S*|(?<![a-z])(?:adhu?ku|athu?ku|adhukku|athukku)\s+(?:adutha|aduththa|maru)\s*na+l\w*|(?<![a-z])adutha\s+na+l\w*|(?<!நாளை )(?<!நாளைக்கு )மறுநாள்\S*"
)
DAY_AFTER = re.compile(
    r"(?<![a-z])(?<!same )(?<!that )(?<!every )day\s+after(?![a-z])(?!\s+(?:that|\w*day|tomorrow|tmrw|\d))"
)
DAY_EARLIER = re.compile(
    r"(?<![a-z])(?:(?:us|uss|is)se\s+)?ek\s+din\s+(?:pehle|pahle)(?![a-z])|(?<![a-z])(?:(?:one|a|1)\s+day\s+(?:before|earlier|prior)(?:\s+(?:that|it))?|(?:the\s+)?day\s+before(?:\s+that)?)(?![a-z])(?!\s+\w*day)"
    r"|(?:(?:उससे|इससे)\s+)?एक\s+दिन\s+पहले|(?:(?:அதுக்கு|அதற்கு)\s+)?(?:ஒரு\s+நாள்|முந்தின\s+நா(?:ள்|ளே\S*)|முந்தைய\s+நா(?:ள்|ளே\S*))\s*(?:முன்\S*|முன்னாடி)?"
)
SAME_TIME = rx(
    r"same\s+(?:time|slot|timing|timings)",
    r"(?:usi|wahi|vahi|same)\s+(?:time|samay|waqt|slot)",
    r"(?:उसी|वही)\s+(?:समय|टाइम|वक्त)",
    r"அதே\s+(?:நேர|டைம்|ஸ்லாட்)",
)
# Leaving and coming back have days of their own: "we reach back on the 17th early morning, so give it after lunch".
TRAVEL = re.compile(
    r"(?<![a-z])(?:reach(?:ing)?\s+(?:back|home)|back\s+home|(?:be\s+)?back\s+(?:on|by)|com(?:e|ing)\s+back|return(?:ing)?\s+(?:on|by|home)|(?:have\s+to|going)\s+(?:to\s+)?(?:go|travel)"
    r"|(?:i|we|i'll|we'll|will)\s+(?:only\s+)?(?:reach|arrive|land)|arriving|reaching|discharged?|chh?utti\s+mil\w*|pahu+n?ch\s?(?:unga|ungi|enge|engi|oonga|rah\w*)|varuv(?:en|om)|vanthuruv\w*|vandhuduv\w*"
    r"|laut\w*|wapas\s+aa\w*|se\s+aa\s+rah\w*|jana\s+(?:hai|h)|ja\s+rah\w*)(?![a-z])|लौट\S*|वापस\s+आ\S*|जाना\s+है|जा\s+रह\S*|से\s+आ\s+रह\S*|पहुंच(?:ूं\S*|ेंगे|ेंगी|\s+रह\S*)|छुट्टी\s+मिल\S*|डिस्चार्ज|சேருவ(?:ேன்|ோம்)|வந்து(?:டு|ரு|விடு)வ(?:ேன்|ோம்)|வருவ(?:ேன்|ோம்)|டிஸ்சார்ஜ்|திரும்பு\S*|திரும்பி\s+வ\S*|போறோம்|போறேன்|போகணும்|போகிறோம்"
)
BRING = re.compile(
    r"(?<![a-z])(?:bhej\w*|send|deliver\w*|give|bring|aana|aa\s+jao|lana|anupp?u\w*|vaanga)(?![a-z])|भेज|दे\s+(?:दो|जाना|देना)|आ\s+जा|आना|அனுப்ப|வாங்க|குடுங்க"
)
# The day somebody settles on: "Thursday only", "budh hi", "வியாழனே".
STRESSED = re.compile(r"\S*?(?:னே|யே|க்கே)(?=\W|$)|\S+\s+(?:only|hi|ही|dhan|thaan|தான்)(?=\W|$)")
# "Today evening... no, tomorrow... okay leave it, day after in the afternoon": the last one counts.
TAKEN_BACK = re.compile(
    r"(?:\.{2,}|…)\s*(?:(?:no+|nahi|nahin|nhi|नहीं|illa|illai|இல்ல|இல்லை|achha|acha|अच्छा|seri|sari|சரி|ok|okay|actually|sorry|wait|arre|are|अरे)\W+)+"
    r"|(?<![a-z])(?:arre|are|oh|aiyo)\s+(?:no+|nahi|nahin|nhi|illa|illai)(?![a-z])\W*|अरे\s+नहीं\W*|(?:ஐயோ|அய்யோ)\s+இல்ல\S*\W*|(?:sorry|actually|matlab|मतलब|no no|nahi nahi|नहीं नहीं|இல்ல இல்ல|illa illa|chhodo|chodo|छोड़ो|छोडो|vidunga|விடுங்க|i mean|scratch that|make (?:it|that))\W+(?:(?:i\s+meant|i\s+mean|no|nahi)\W+)?"
)
# The last day we offered, and the day between two they turned down.
LAST_DAY = rx(
    r"last\s+(?:possible\s+|available\s+)?(?:day|date|slot)(?!\s+(?:of|for|was|tha))", r"(?:last|a+khri|aakhiri)\s+(?:date|din|tarikh|tareekh)(?!\s+tha)", r"last\s+ah\s+(?:enna\s+)?(?:date|naal|naalu)",
    r"(?:आखिरी|आख़िरी|अंतिम|लास्ट)\s+(?:दिन|तारीख|डेट)", r"(?:கடைசி|லாஸ்ட்)\s+(?:நாள்|தேதி|டேட்)\S*", r"kadaisi\s+(?:naal|thethi|date)",
)  # fmt: skip
IN_BETWEEN = re.compile(
    r"(?<![a-z])(?:(?:the\s+)?(?:day|one)\s+in[\s-]*between|beech\s+(?:wal[aei]|ka|ke|vale)(?:\s+din)?|naduvu?la)(?![a-z])|बीच\s+(?:वाले|वाला|का|के)(?:\s+दिन)?|நடுவுல\S*|நடுவில்|இடையில்"
)
SAME_DAY = rx(
    r"same\s+day",
    r"that\s+(?:very\s+)?day(?!\s+(?:after|before))",
    r"usi\s+din",
    r"उसी\s+दिन",
    r"அதே\s+நாள்",
    r"அன்னைக்கு",
    r"anna?i?kk?u",
)

ELSEWHERE = re.compile(
    r"(?<![a-z])(?:order(?:ed)?\s+(?:it\s+|this\s+)?on|leaving|travell?ing|flying|last\s+(?:evening|night|week|time)|yesterday|(?:bahar|baahar)\s+(?:hoon|hu|hun|hai|hain|rah\w*|reh\w*|ja\w*))(?![a-z])|बाहर\s+(?:हूं|हैं|रह|जा)"
)
BUSY = re.compile(
    r"(?<![a-z])(?<!delivery )(?<!courier )(?<!parcel )(?:wala|wale|guy|man|plumber|electrician|carpenter)\s+(?:\w+\s+)?(?:aa?yega|aa?yenge|aa\s+rah\w*|is\s+coming|will\s+(?:come|be\s+here))(?![a-z])"
    r"|(?<!डिलीवरी )(?<!कूरियर )(?<!पार्सल )(?:वाला|वाले|मिस्त्री|प्लंबर)\s+(?:\S+\s+)?(?:आएगा|आयेगा|आएंगे|आ\s+रह\S*)"
    r"|(?<![a-z])(?:meeting|exam|interview|function|wedding|engagement|marriage|shaadi|shadi|appointment|kaam\s+hai|(?:mornings?|evenings?|afternoons?|today|tomorrow|that|it|'s|day)\s+(?:(?:is|are|will\s+be|would\s+be|is\s+going\s+to\s+be|might\s+be|may\s+be|gets?)\s+)?(?:(?:a\s+(?:bit|little)|very|really|quite|too|so|kind\s+of)\s+)?(?:bad|not\s+good|busy|tough|difficult|hard|tricky|impossible|a\s+problem|packed|hectic)(?!\s+to\s+find)"
    r"|(?:pooja|puja|namaz|prayers?|class(?:es)?|coaching|tuition|school|office|duty)\s+(?:hoti|hota|hote|rehti|rehta|rahti|rahta|chalti|chalta|irukk?um?)"
    r"|(?:sleep|nap|sote|soti|sota)|\w+ne\s+ka\s+(?:time|samay|waqt)|mushkil|muskil|mushqil|dikkat\s+(?:hai|hogi|ho))(?![a-z])|\S+ने\s+का\s+(?:टाइम|समय|वक्त)|(?:पूजा|नमाज|क्लास|कोचिंग|ट्यूशन|स्कूल|ऑफिस|ड्यूटी|आरती|कथा)\s+(?:होती|होता|होते|रहती|रहता|चलती|चलता)|(?:பூஜை|அபிஷேகம்|கிளாஸ்|டியூட்டி)\s+இருக்|(?<!ghar )(?<!ghr )(?<!home )(?<![a-z])(?:pe|par|pr|mein|me)\s+(?:rehte|rehta|rehti|rahte|rahta|rahti|hote|hota|hoti)\s+(?:hain?|h|hu|hun|hoon)(?![a-z])|(?<!घर )(?<!\S)(?:पे|पर|में)\s+(?:रहते|रहता|रहती|होते|होता|होती)\s+(?:हैं|है|हूं|हूँ)|मीटिंग|परीक्षा|काम\s+है|मुश्किल|दिक्कत|வேலை\s+இருக்க|தூங்கு|தூக்கம்|(?<!\S)(?:सोते|सोता|सोती)(?!\S)|மீட்டிங்|கஷ்டம்|சிரமம்"
)
SPOKEN_HOUR = {w: str(n) for n, ws in {1: "ek एक", 2: "do दो", 3: "teen तीन", 4: "char chaar चार", 5: "paanch panch पांच", 6: "chhe che छह छः", 7: "saat सात", 8: "aath आठ", 9: "nau नौ", 10: "das दस", 11: "gyarah ग्यारह", 12: "barah बारह"}.items() for w in ws.split()}  # fmt: skip
SPOKEN_HOUR |= {fold(w): str(n) for n, ws in {1: "ஒரு", 2: "ரெண்டு இரண்டு", 3: "மூணு மூன்று", 4: "நாலு நான்கு", 5: "அஞ்சு ஐந்து", 6: "ஆறு", 7: "ஏழு", 8: "எட்டு", 9: "ஒன்பது ஒம்போது ஒம்பது", 10: "பத்து", 11: "பதினொரு", 12: "பன்னிரண்டு"}.items() for w in ws.split()}  # fmt: skip
# Halves have words of their own: "dhai baje", "ரெண்டரை மணி"
SPOKEN_HOUR |= {fold(w): h for h, ws in {"1:30": "dedh dedhh डेढ ஒன்றரை ஒண்ணரை ஒன்னரை", "2:30": "dhai adhai ढाई अढाई ரெண்டரை இரண்டரை", "3:30": "மூணரை மூன்றரை", "4:30": "நாலரை நான்கரை", "5:30": "அஞ்சரை ஐந்தரை", "6:30": "ஆறரை"}.items() for w in ws.split()}  # fmt: skip


_HOUR_WORD = "|".join(sorted(map(re.escape, SPOKEN_HOUR), key=len, reverse=True))
_HOUR_UNIT = r"(?:baje|bje|baj|बजे|बज|மணி)"
_TWO_HOURS = re.compile(  # "नौ-दस बजे", "எட்டு ஒம்போது மணிக்கு": they mean the first
    rf"(?<![\w\u0900-\u0bff])(?!(?:ek|एक|ஒரு)\s)({_HOUR_WORD}|\d{{1,2}})(?:\s*-\s*|\s+)(?:(?:साढे|saadhe|sadhe)\s+)?(?:{_HOUR_WORD}|\d{{1,2}})(?=\s+(?:{_HOUR_UNIT}|तक|tak))"
)
_BEFORE_HOUR = re.compile(  # "12 baje se pehle", "12 ku munnadi", "4 மணிக்கு மேல"
    rf"(?<![\w\u0900-\u0bff:.])({_HOUR_WORD}|\d{{1,2}})\s*(?:(?:baje|bje|बजे)\s+(?:se|ke|से|के)\s+(?:pehle|pahle|phle|पहले)"
    r"|(?:mani\w*\s+|ku\s+|மணிக்கு\s*|க்கு\s*)(?:munnadi|munnaadi|munadi|munbu|முன்\S*)"
    r"|(?:mani\w*\s+|ku\s+|மணிக்கு\s*|க்கு\s*)(mela|melae|apra?m|appuram|appram|மேல\S*|அப்புறம்|அப்பறம்|பிறகு))(?![a-z\u0900-\u0963])"
)
_BARE_BEFORE = re.compile(  # "बारह से पहले", "11 se pehle". Not "ek se pehle", nor a date like the 16th
    rf"(?<![\w\u0900-\u0bff:.])(?!(?:ek|do|एक|दो|ஒரு)\s)({_HOUR_WORD}|1[0-2]|[1-9])\s+(?:se|से)\s+(?:pehle|pahle|phle|पहले)(?![a-z\u0900-\u0963])"
)
# "My wife is home till 12": the time ends there. "I am in the office till 3" ends the wrong time, so it stays.
_UNTIL = re.compile(
    rf"(?<![\w\u0900-\u0bff:.])({_HOUR_WORD}|1[0-2]|0?[1-9])\s*((?:am|pm)\s*)?(?:(?:baje|bje|बजे)\s*)?(?:tak|तक)(?![a-z\u0900-\u0963])"
    r"|(?<![\w\u0900-\u0bff:.])(\d{1,2})\s*மணி\s*வரை\S*|(?<![a-z])(?:till|until|upto|up\s+to)\s+(\d{1,2})(?!\d)\s*(am|pm)?(?!\s*(?:dec|jan|th|st|nd|rd))"
)
_AT_HOME = re.compile(
    r"(?<![a-z])(?:home|available|free|there|in|around|ghar|veet?l\w*|veetla|veettula)(?![a-z])|घर|வீட்"
)
_FROM_THEN = re.compile(
    r"(?<![a-z])(?:after\s+(?:that|it)|(?:and\s+)?then|(?:us|uss)ke\s+ba+d|phir|fir|(?:adhu|athu)k*u?\s*(?:ap+u?ram|mela))(?![a-z])|उसके\s+बाद|फिर|(?:அதுக்கு|அதற்கு)\s*(?:அப்புற\S*|மேல\S*|பிறகு)|அப்புறம்"
)
_AWAY = re.compile(
    r"(?<![a-z])(?:office|work|class\w*|college|school|busy|duty|shift|meeting|court|hospital|clinic|exam|shop|not|nahi|nahin|nhi|out|away|sleep\w*)(?![a-z])"
    r"|ऑफिस|दफ्तर|क्लास|कॉलेज|स्कूल|ड्यूटी|मीटिंग|नहीं|दुकान|ஆபீஸ்|ஆஃபீஸ்|வேலை|காலேஜ்|ஸ்கூல்|டூட்டி|இல்ல|மாட்ட"
)


# Out of town that day, so it is not the day to come: "புதன்கிழமை ஊருக்கு போறேன்", "Wednesday I am going to my village".
_OUT_OF_TOWN = re.compile(
    r"(?<![a-z])(?:going|go|leaving|travell?ing|off|ja|jana|jaa|jaunga|jaungi|jayenge|nikal\w*)\s+(?:\w+\s+){0,2}?(?:village|native|hometown|home\s+town|outstation|out\s+of\s+(?:town|station))(?![a-z])"
    r"|(?<![a-z])(?:gaon|gaav|gao|native|village|bahar|baahar|shaadi\s+me|shadi\s+me)\s+(?:ja|jana|jaa|jaunga|jaungi|jayenge|nikal\w*)(?![a-z])"
    r"|(?<![a-z])(?:oo?ru+k*u|veli\s?(?:y?oo?r|yur)(?:uk*u)?)\s+(?:po\w*|kelam\w*)|(?:गांव|बाहर|शहर\s+से\s+बाहर)\s+(?:जा|निकल)|(?:ஊருக்கு|வெளியூர்|வெளியூருக்கு)\s*(?:போ|கிளம்)"
)
_BESIDE_AWAY = re.compile(
    r"(?<![a-z])(?:i|i'm|am|is|are|and|or|in|at|the|my|have|has|both|time|main|mai|me|mein|hu|hun|hoon|hai|h|hota|hoti|rahta|rahti|aur|ya|ko|to|naan|la|le|iruppen|irukku|um|layum|lauim|full|all|day)(?![a-z])"
    r"|(?<!\S)(?:मैं|और|को|में|है|हूं|हूँ|तो|भी|நான்|இருப்பேன்|இருக்கு)(?!\S)|(?<!\S)(?:லயும்|லயே|லேயே|ல|யும்|மும்|உம்|ம்)(?!\S)"
)


_NOT_THERE = re.compile(r"(?<![a-z])(?:not|nahi|nahin|nhi|out)(?![a-z])|नहीं|இல்ல|மாட்ட")


def _only_away(clause: str) -> bool:
    """ "Morning and afternoon office": times of day and the place they are at, nothing else."""
    rest = clause
    for pattern in SLOT_WORDS.values():
        rest = pattern.sub(" ", rest)
    if rest == clause or not _AWAY.search(rest) or _NOT_THERE.search(rest):
        return False
    for _, pattern in DAY_WORDS:
        rest = pattern.sub(" ", rest)
    rest = _BESIDE_AWAY.sub(" ", _AWAY.sub(" ", rest))
    return not re.search(r"\d|[^\W\d]{2,}", rest)


def _ends_there(m: re.Match) -> str:
    head = re.split(r"[.!?।\n,]", m.string[: m.start()])[-1]
    tail = re.split(r"[.!?।\n,]", m.string[m.end() :])[0]
    now, *then = _FROM_THEN.split(tail, maxsplit=1)  # "till 4 I am here, after that on duty"
    part = head + " " + now
    if then and _AT_HOME.search(then[0]) and not _AWAY.search(then[0]):
        return m[0]
    english = bool(m[4])
    if _AWAY.search(part) or (english and not _AT_HOME.search(part)):
        return m[0]
    hour = m[1] or m[3] or m[4]
    return f"before {SPOKEN_HOUR.get(hour, hour)} {m[2] or m[5] or ''}".rstrip()


_HOUR_THEN = re.compile(  # "चार के बाद वाला". "Do ke baad" and "ek ke baad ek" are something else
    rf"(?<![\w\u0900-\u0bff])(?!(?:ek|do|एक|दो|ஒரு)\s)({_HOUR_WORD})(?=\s+(?:ke\s+baad|के\s+बाद|tak|तक)(?![a-z\u0900-\u0963]))"
)


# Spelling -----------------------------------------------------------------------------------

# Words worth repairing when a message is typed in a hurry, and real words that only look like a typo of them.
_SPELLED = "tomorrow morning afternoon evening monday tuesday wednesday thursday friday saturday sunday dopahar subah parso mangalwar budhwar guruwar shukrawar shaniwar ravivar before after today tonight".split()
# Said wrongly they lose a "no", a return or the way to pay.
_KEY_WORDS = "cancel return refund address landmark pincode online payment chahiye cash nahi please correct right confirm exactly ahead works switch sounds messages".split()
_NOT_TYPOS = set(
    "moving mooring mourning sundry sunder sundar mondal evenly eventing tuesdays fridays budhiraja subha subhash suman subhan altar".split()
)


def _distance(a: str, b: str) -> int:
    """Edits between two words, a swap of neighbours counting as one."""
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


def _nearest(word: str, words: list[str]) -> str:
    """The one word it was meant to be. "Tursday" may be two days, so it stays as it is and is asked again."""
    near = {}
    for right in words:
        allowed = 2 if len(right) >= 8 and len(word) >= 6 else 1
        if word[0] == right[0] and abs(len(word) - len(right)) <= allowed:
            if (d := _distance(word, right)) <= allowed:
                near.setdefault(d, []).append(right)
    best = near[min(near)] if near else []
    return best[0] if len(best) == 1 else word


@lru_cache(maxsize=4096)
def _respell(word: str) -> str:
    return word if word in _NOT_TYPOS or word in _SPELLED else _nearest(word, _SPELLED)


@lru_cache(maxsize=4096)
def _key_word(word: str) -> str:
    if word in VOCABULARY or word in _KEY_WORDS or word in _NOT_TYPOS:
        return word
    return _nearest(word, [w for w in _KEY_WORDS if len(w) > 4 or sorted(w) == sorted(word)])


_SHORT_SWAPS = {"yse": "yes", "nto": "not", "hte": "the", "cna": "can", "acn": "can", "nad": "and", "smae": "same", "tiem": "time", "tht": "that", "tat": "that"}  # fmt: skip


@lru_cache(maxsize=8192)
def _swapped_back(word: str) -> str:
    if word in VOCABULARY or word in _NOT_TYPOS or word in _SHORT_SWAPS or len(word) < 4:
        return _SHORT_SWAPS.get(word, word)
    near = {word[:i] + word[i + 1] + word[i] + word[i + 2 :] for i in range(len(word) - 1)} & VOCABULARY
    return near.pop() if len(near) == 1 else word


def unswap(folded: str) -> str:
    """ "taht", "nto", "plesae": two letters in the wrong order, where one everyday word fits. For matching only, the
    address keeps the customer's own spelling."""
    return re.sub(r"(?<![a-z0-9'])[a-z]{3,12}(?![a-z0-9])", lambda m: _swapped_back(m.group()), folded)


def key_words(folded: str) -> str:
    """ "cnacel", "csah", "nhai": the words that change what a message asks for."""
    return re.sub(r"(?<![a-z0-9'])[a-z]{4,10}(?![a-z0-9'])", lambda m: _key_word(m.group()), folded)


# Hindi and Tamil typed by ear mix up long and short vowels, double letters and look-alike consonants.
_ALIKE = str.maketrans(dict(zip("ीूैौशषणறணழளந", "िुेोससनரனலலன", strict=True)))
_BY_EAR = """सुबह सवेरे दोपहर परसों सोमवार मंगलवार बुधवार गुरुवार गुरवार शुक्रवार शनिवार रविवार ग्यारह बारह
காலைல காலையில மத்தியானம் மதியம் சாயங்காலம் சாயந்தரம் மாலையில நாளைக்கு இன்னைக்கு மணிக்கு திங்கள் செவ்வாய் புதன்கிழமை வியாழன் பதினொரு"""


def _sound(word: str) -> str:
    word = re.sub(r"(.)்\1", r"\1", word.translate(_ALIKE))
    return re.sub("[ाா]", "", word)


_SOUNDS = {_sound(fold(w)): fold(w) for w in _BY_EAR.split()}


@lru_cache(maxsize=4096)
def _by_ear(word: str) -> str:
    if len(word) < 4 or word in VOCABULARY:
        return word
    sound = _sound(word)
    return _SOUNDS.get(sound, word) if len(sound) >= 4 else word


_VOWELS = {"shm": "shaam", "subh": "subah", "sbh": "subah", "sbha": "subah", "sbah": "subah", "dphr": "dopahar", "dphar": "dopahar", "dopr": "dopahar", "dopher": "dopahar", "prso": "parso"}  # fmt: skip
_NO_VOWELS = re.compile(rf"(?<![a-z0-9'])(?:{'|'.join(_VOWELS)})(?![a-z0-9'])")


_ENGLISH_HOUR = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}  # fmt: skip
_CLOCK_WORDS = re.compile(
    rf"(?<![a-z])(?:(half\s+past|quarter\s+past|quarter\s+to)\s+({'|'.join(_ENGLISH_HOUR)}|1[0-2]|[1-9])|({'|'.join(_ENGLISH_HOUR)})(?=\s+(?:o'?\s?clock|am|pm|thirty|ish)(?![a-z])))(?![a-z\d:])"
)
_BETWEEN_WORDS = re.compile(  # "between one and three", "from two to five"
    rf"(?<![a-z])(between|from)\s+({'|'.join(_ENGLISH_HOUR)})\s+(and|to|till|until)\s+({'|'.join(_ENGLISH_HOUR)})(?![a-z])(?!\s+(?:days?|weeks?|months?|minutes?|hours?|people|times))"
)


# "It finishes at quarter to four and I need half an hour to get home": that hour is not when they are free.
_THEN_THE_WAY_HOME = re.compile(
    r"(?<![a-z])(?:needs?|takes?|lag\w*|chahiye)\s+(?:\S+\s+){0,4}(?:minutes?|mins?|hours?|hrs?|ghant\w*)\s+(?:\S+\s+){0,3}(?:get|reach|come|travel|home|ghar|pahu\w*)(?![a-z])"
    r"|(?:minutes?|mins?|hours?|hrs?|ghant\w*)\s+(?:lag\w*)\s+(?:\S+\s+){0,2}(?:ghar|pahu\w*)|(?:मिनट|घंट\S*)\s+(?:लग\S*)\s+(?:\S+\s+){0,2}(?:घर|पहु\S*)"
)


def _clock(m: re.Match) -> str:
    word = m[2] or m[3]
    hour = _ENGLISH_HOUR.get(word) or int(word)
    if not m[1]:
        return str(hour)
    if m[1].endswith("to"):
        return f"{hour - 1 or 12}:45 baje"
    return f"{hour}:{'30' if m[1].startswith('half') else '15'} baje"


_A_DAY = r"(?:(?:the\s+)?\d{1,2}(?:st|nd|rd|th)|(?:next\s+)?(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|tomorrow|day\s+after(?:\s+tomorrow)?|som\w*|mangal\w*|budh\w*|guru\w*|shukra\w*|kal|parso|thingal|sevvaa?i|vyaa?zhan|velli|naalaiku|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|कल|परसों|திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|நாளைக்கு)"
_NEXT_DAY_NAMED = re.compile(
    r"(?:(?<![a-z])(?:(?:adhuku|athuku)\s+)?(?:adutha|aduththa)\s+na+l|(?<![a-z])(?:uske\s+)?agle\s+din|(?:அதுக்கு\s+)?அடுத்த\s+நாள்|(?:उसके\s+)?अगले\s+दिन)\s+(?=(?:som|mangal|budh|guru|shukra|thing|sevva|vyaa?zh|velli|mon|tue|wed|thu|fri|सोम|मंगल|बुध|गुरु|शुक्र|திங்|செவ்|புத|வியா|வெள்))"
)
_NOT_BEFORE = re.compile(  # "not before Thursday" asks for Thursday, it does not turn it down
    rf"(?<![a-z])(?:not|nothing|never|no\s+delivery|(?:don't|dont|do\s+not)\s+(?:come|deliver|send|bring)(?:\s+it)?)\s+before\s+(?P<en>{_A_DAY})(?![a-z\d])"
    rf"|(?P<hi>{_A_DAY})\s+(?:se\s+pe?hle|से\s+पहले)\s+(?:nahi|nahin|nhi|mat|na|नहीं|मत)(?![a-z])(?:\s+(?:aana|aao|bhejna|bhejo|आना|भेजना))?"
    rf"|(?P<ta>{_A_DAY})\S*\s+(?:munnadi|munnaadi|முன்னாடி|முன்)\s+(?:venam|vendam|vara\s+vendam|வேண்டாம்|வேணாம்|வர\s+வேண்டாம்)"
)


def respell(folded: str) -> str:
    """ "tmorow aftrnoon" -> "tomorrow afternoon". Only the names of days and times are touched."""
    folded = _BETWEEN_WORDS.sub(
        lambda m: f"between {_ENGLISH_HOUR[m[2]]} and {_ENGLISH_HOUR[m[4]]} baje", folded
    )
    folded = _CLOCK_WORDS.sub(_clock, folded)
    folded = re.sub(
        r"(?<=\d)(\s?)([ap])\.\s?m(?![a-z])\.?", r"\1\2m", folded
    )  # "10 p.m." is no end of a sentence
    folded = re.sub(r"(?<![\d/:.-])((?:1[0-2]|[1-9])(?:[.:][0-5]\d)?)\s+or\s+so(?![a-z])", r"\1 ish", folded)
    folded = _NO_VOWELS.sub(lambda m: _VOWELS[m[0]], folded)
    folded = re.sub(r"[\u0900-\u0963]+|[\u0b80-\u0be5]+", lambda m: _by_ear(m.group()), folded)
    folded = re.sub(
        r"(?<![a-z])(kl|kal|aaj|aj)ko(?![a-z])", lambda m: "aaj ko" if m[1][0] == "a" else "kal ko", folded
    )
    folded = re.sub(r"(?<![a-z0-9'])[a-z]{5,11}(?![a-z0-9'])", lambda m: _respell(m.group()), folded)
    folded = re.sub(  # "budhvaar", "veervar"
        r"(?<![a-z])(mangal|budh|guru|shukra?|som|veer|vir)[vw]+a+r(?![a-z])",
        lambda m: ("guru" if m[1][0] == "v" else m[1]) + "war",
        folded,
    )
    folded = _NEXT_DAY_NAMED.sub("", folded)  # "adutha naal budhan": the next day, which is a Wednesday
    return _NOT_BEFORE.sub(lambda m: m["en"] or m["hi"] or m["ta"], folded)


# Dates in words: "satrah tarikh", "seventeenth", "பதினேழாம் தேதி".
_DAY_NAMES = {
    14: "chaudah chauda चौदह பதினாலாம் பதினான்காம் பதினாலு", 15: "pandrah pandra पंद्रह पन्द्रह பதினஞ்சாம் பதினைந்தாம் பதினஞ்சு", 16: "solah sola सोलह பதினாறாம் பதினாறு",
    17: "satrah satra सत्रह பதினேழாம் பதினேழு", 18: "atharah athara अठारह பதினெட்டாம் பதினெட்டு", 19: "unnis उन्नीस பத்தொன்பதாம்", 20: "bees बीस இருபதாம்",
}  # fmt: skip
_DAY_NAMES = {fold(w): n for n, ws in _DAY_NAMES.items() for w in ws.split()}
_ORDINALS = {w: n for n, w in enumerate("eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 11)}  # fmt: skip


# What people type for the words that dates are built from.
_SHORTHAND = {
    re.compile(rf"(?<![a-z0-9])(?:{short})(?![a-z0-9])"): full
    for short, full in {
        "2day|tday|tdy": "today", "2mrw|2moro|2morrow|2mro": "tomorrow", "aftr|aftr\\.|aftre": "after", "bfr|befor|b4": "before",
        "tats|thats|thts|dats": "that's", "btwn|btw|betwn|bw|b/w": "between", "nai|nahii|nahe": "nahi",
    }.items()
}  # fmt: skip


_PART = r"(?:subah|morning|dopahar|dopehar|afternoon|shaam|sham|evening|सुबह|दोपहर|शाम|காலை\S*|மதியம்|மாலை\S*|சாயங்கால\S*)"
_HOURS_ALONE = re.compile(  # "subah 9-10", "home from 12 to 3", "1 to 3 will be good"
    rf"(?P<a>{_PART})\s+(?P<h>1[0-2]|[1-9])\s*(?:-|–|to|se)\s*(?:1[0-2]|[1-9])(?!\s*(?:baj|bje|बज|am|pm|\d|/|-|tarikh|ko))(?![\w/-])"
    r"|(?P<b>(?<![a-z])from|(?<=[,;])|(?<=today)|(?<=tomorrow))\s*(?P<i>1[0-2]|[1-9])\s+to\s+(?:1[0-2]|[1-9])(?=\s*(?:$|[,.!]))"
    r"|^\W*(?P<j>1[0-2]|[1-9])\s*(?:-|–|to)\s*(?:1[0-2]|[1-9])(?=\s+(?:will|is|works?|would|should|please|pls|ok|chalega|theek|thik|sahi|चलेगा|ठीक))"
)
_DATE_ALONE = re.compile(  # "16 chalega", "17 hi bacha", "17 அன்னைக்கு", "ஆமா 16 தான்"
    r"(?<![\w/-])(1[3-9]|2\d|3[01])\s+(?:itself|chalega|chlega|chalegi|theek|thik|hi|works|is\s+(?:fine|ok|good)|चलेगा|चलेगी|ठीक|ही|அன்னைக்கு|அன்னிக்கு|அன்று|தான்)(?![a-z\u0900-\u0963\u0b80-\u0bff])"
)
_ANY_BUT = re.compile(r"(?<![a-z])any\s?(?:day|time|thing)?\s+but(?![a-z])")


def _in_figures(folded: str) -> str:
    folded = _ANY_BUT.sub("except", folded)
    for short, full in _SHORTHAND.items():
        folded = short.sub(full, folded)
    folded = re.sub(
        r"(\S+)(?=\s+(?:tarikh|tareekh|तारीख|தேதி))",
        lambda m: str(_DAY_NAMES.get(m.group(1), m.group(1))),
        folded,
    )
    folded = re.sub(  # "ஆமா பதினேழு தான்", "haan satrah hi": the date once more
        r"(\S+)\s+(?:தான்|ही|hi)(?![a-z\u0900-\u0963])",
        lambda m: f"{_DAY_NAMES[m[1]]} tarikh" if m[1] in _DAY_NAMES else m[0],
        folded,
    )
    folded = re.sub(
        r"(?<![a-z])(" + "|".join(_ORDINALS) + r")(?![a-z])", lambda m: f"{_ORDINALS[m.group(1)]}th", folded
    )
    folded = _BEFORE_HOUR.sub(
        lambda m: (
            f"{'after' if m[2] else 'before'} {SPOKEN_HOUR.get(m[1], m[1])}{m[0][-1] if m[0][-1] in ',.' else ''}"
        ),
        folded,
    )
    folded = _BARE_BEFORE.sub(lambda m: f"before {SPOKEN_HOUR.get(m[1], m[1])}", folded)
    folded = _UNTIL.sub(_ends_there, folded)
    folded = _TWO_HOURS.sub(lambda m: f"{SPOKEN_HOUR.get(m[1], m[1])} baje", folded)
    folded = _HOUR_THEN.sub(lambda m: f"{SPOKEN_HOUR[m[1]]} baje", folded)
    folded = _HOURS_ALONE.sub(
        lambda m: f"{m['a'] or m['b'] or ''} {m['h'] or m['i'] or m['j']} baje ", folded
    )
    folded = _DATE_ALONE.sub(r"\1 tarikh ", folded)
    return re.sub(
        r"(\S+)(?=\s+(?:baje|bje|baj|बजे|बज|மணி))", lambda m: SPOKEN_HOUR.get(m.group(1), m.group(1)), folded
    )


def _names_a_time(folded: str) -> bool:
    return bool(HOUR.search(folded) or any(p.search(folded) for p in SLOT_WORDS.values()))


When = tuple[date | None, str | None]


_BEFORE_THAT = re.compile(  # "the wedding is on the 17th, send it before that": the 17th itself is out
    r"[,.;।]?\s*(?<![a-z])(?:(?:us|uss|is)\s?se\s+(?:pehle|pahle)|(?<!day )before\s+(?:that|it)(?!\s+day)|(?:adhu?kk?u|athu?kk?u)\s+mu\w+)(?![a-z])|(?:उससे|इससे)\s+पहले|(?:அதுக்கு|அதற்கு)\s*முன்\S*"
)


_NOBODY = re.compile(r"(?<![a-z])(?:nobody|no\s?one|koi\s+(?:nahi|nhi|nahin))(?![a-z])|कोई\s+नहीं|யாரும்")


def _before_that(folded: str, today: date) -> tuple[str, list[date]]:
    """What is left of the message, and the days it only counts back from."""
    m = _BEFORE_THAT.search(folded)
    around = re.split(r"[,.;।]", folded[: m.start()])[-1] + folded[m.end() :] if m else ""
    if UNAVAILABLE.search(around) or _NOBODY.search(around):
        return folded, []  # "Thursday afternoon, nobody is home before that"
    if (
        not m
        or not (days := [d for _, d in _dates_in(folded[: m.start()], today)])
        or _dates_in(folded[m.end() :], today)
    ):
        return folded, []
    return folded[m.end() :], days


# "The priest comes in the evening, so finish it in the morning": the first time belongs to somebody else.
_SOMEONE_COMES = re.compile(
    r"(?<![a-z])(?:subah|dopahar|shaam|sham|raat)\s+(?:ko|me|mein)\s+(?:\w+\s+){1,4}?(?:aayenge|ayenge|aayega|aayegi|aa\s+rahe?\s+h\w*)\s+(?:to|toh|isliye)(?![a-z])"
    r"|(?:सुबह|दोपहर|शाम|रात)\s+(?:को|में)\s+(?:\S+\s+){1,4}?(?:आएंगे|आयेंगे|आएगा|आएगी|आ\s+रह\S+\s+है\S*)\s+(?:तो|इसलिए)"
)
_SO_BRING = re.compile(r"(?<=[a-z\u0900-\u0bff])\s+(?:to|toh|so|तो)\s+(?=\S)")
_SEND_IT = re.compile(
    r"(?<![a-z])(?:bhej\w*|aana|aao|aaiye|aa\s+ja\w*|laana|le\s+aa\w*|de\s+(?:do|dena|jana)|send|come|bring|deliver)(?![a-z])|भेज|आना|आओ|आइए|लाना|दे\s+(?:दो|देना|जाना)"
)
_THEREFORE = re.compile(r"इसलिए|(?<![a-z])(?:isliye|therefore|that's why)(?![a-z])|அதனால(?![\u0b80-\u0bff])")


def _times_at(clause: str) -> list[int]:
    return sorted(m.start() for p in (*SLOT_WORDS.values(), HOUR) for m in p.finditer(clause))


_JOINED = re.compile(  # "Tuesday or Wednesday", "till Thursday", "not tomorrow": the day belongs to what is before it
    r"(?:(?<![a-z])(?:or|and|n|to|till|until|by|before|after|not|no|except|than|the|of|this|next|last|aur|ya|se|na|day|every|either|&|-)|और|या|से|மற்றும்|இல்ல|இல்லன்னா|அல்லது)\s*$"
)
_VERB_BEFORE = re.compile(  # "we reach back 17th": the day belongs to that verb
    r"(?<![a-z])(?:reach\w*|back|arriv\w*|return\w*|give|send|bring|deliver|leav\w*|going|free|home|available|it)\s+(?:on\s+|by\s+)?$"
)
_ON = re.compile(r"(?<![a-z])(?:on|for|come|please|pls|so|aap|आप|then)\s+$")


def _breathe(folded: str, today: date) -> str:
    """People often type without commas, and speech has none: "kal bank jana hai parso subah bhejna". What is asked
    for comes last in such a run, with its own time. So the last day starts a new thought."""
    folded = _NO_THEN_TIME.sub(r"\1, ", folded)
    folded = _NOT_DAY_THEN.sub(r"\1, ", _TIME_NOT_TIME.sub(r"\1, \2", folded))
    out, at = "", 0
    for m in (*CLAUSE.finditer(folded), None):
        out += _last_day_apart(folded[at : m.start() if m else None], today) + (m[0] if m else "")
        at = m.end() if m else at
    return out


def _last_day_apart(run: str, today: date) -> str:
    days = [p for p, _ in _dates_in(run, today)]
    days += [m.start() for p in (DAY_LATER, DAY_AFTER, DAY_EARLIER, SAME_DAY) for m in p.finditer(run)]
    if not days:
        return run
    at, times = max(days), _times_at(run)
    earlier = [p for p in (*days, *times) if p < at]
    if (
        not earlier
        or not any(p > at for p in times)
        or _JOINED.search(run[:at])
        or _VERB_BEFORE.search(run[:at])
    ):
        return run
    if len(run[max(earlier) : at].split()) < 3:
        return run
    if on := _ON.search(run[:at]):
        at = on.start()
    return f"{run[:at]}, {run[at:]}"


_TIME_WORD = "|".join(p.pattern for p in (*(p for _, p in DAY_WORDS), *WEEKDAYS, *SLOT_WORDS.values()))
_NO_THEN_TIME = re.compile(  # "kal nahi parso", "subah nahi shaam": the no belongs to the first
    rf"((?:{_TIME_WORD})\S*\s+(?:nahi|nahin|nhi|नहीं|नही|illa|illai|venam|vendam|வேண்டாம்|வேணாம்|இல்ல|இல்லை))\s+(?=(?:{_TIME_WORD}))"
)
_NOT_DAY_THEN = re.compile(  # "not tomorrow day after is fine", "not 16th 17th"
    rf"(?<![a-z])(not\s+(?:{_TIME_WORD}|\d{{1,2}}(?:st|nd|rd|th)))\s+(?=not\s|{_TIME_WORD}|{DAY_AFTER.pattern}|\d{{1,2}}(?:st|nd|rd|th))"
)
_TIME_NOT_TIME = re.compile(  # "morning not evening": the no belongs to the second
    rf"((?:{_TIME_WORD}))\s+(not\s+(?:{_TIME_WORD}))"
)


def extract_when(folded: str, today: date, last: When = (None, None)) -> When:
    """The day and time the customer is asking for.

    A message often names other days too, so each one is given a role: ruled out ("not tomorrow"), about
    something else ("cash from the ATM tomorrow", "we are away Tuesday"), or only there to count from
    ("the day after that"). What is left is the request. `last` is what they asked for in an earlier message,
    for "one day before that, same time". A third item is the last day they named for any reason, to count from.
    """
    folded = _in_figures(respell(NOT_A_TIME.sub(" ", ASKS_THE_DATE.sub(" ", I_MEANT.sub(" ", folded)))))
    folded = re.sub(r"(?<![\d.])(\d{1,2})\.([0-5][05])(?![\d.])", r"\1:\2", folded)  # "4.30 ke baad"
    folded = _NOT_X_BUT_Y.sub(r" \2 tarikh ", folded)
    folded = _breathe(folded, today)
    folded, _ = _before_that(folded, today)
    folded = _SOMEONE_COMES.sub(" ", folded)
    for m in reversed(
        list(_SO_BRING.finditer(folded))
    ):  # "cash comes tomorrow noon, so send it in the evening"
        if _dates_in(folded[m.end() :], today) and _times_at(folded[m.end() :]) and _dates_in(folded[: m.start()], today) and _SEND_IT.search(folded[m.end() :]):  # fmt: skip
            folded = folded[m.end() :]
            break
    if (m := _THEREFORE.search(folded)) and _dates_in(folded[m.end() :], today):
        folded = folded[m.end() :]  # "today I am at the shop till night, therefore tomorrow morning"
    for m in reversed(list(TAKEN_BACK.finditer(folded))):
        if m.start() and _dates_in(folded[m.end() :], today) and _dates_in(folded[: m.start()], today):
            folded = folded[m.end() :]
            break
        head, tail = folded[: m.start()], folded[m.end() :]
        if m.start() and _names_a_time(head) and not _dates_in(tail, today):
            if extract_when(tail, today)[1]:  # "evening. no no, morning, in the evening I have a function"
                for pattern in SLOT_WORDS.values():
                    head = pattern.sub(" ", head)
                folded = f"{HOUR.sub(' ', head)}. {tail}"
                break
    if _THEN_THE_WAY_HOME.search(folded):
        folded = HOUR.sub(" ", HOUR_RANGE.sub(" ", folded))
    wanted, errand = ([], []), ([], [])  # days, slots
    never, settled, reckoned, pairs = (
        set(),
        set(),
        [],
        [],
    )  # days turned down, and days given by counting from another one
    half_ruled_out, named = None, None
    clauses = [c for c in CLAUSE.split(HOUR_RANGE.sub(_start_of_range, folded)) if c]
    for i, clause in enumerate(clauses):
        dates = _dates_in(clause, today)
        clause, counted = _counted_from(
            clause, max((d for _, d in dates), default=named or (last[2:] or last)[0] or last[0]), today
        )
        if SAME_DAY.search(clause) and named and not dates:
            counted = [(SAME_DAY.search(clause).start(), named)]  # "he comes on the 17th, same day afternoon"
        dates = sorted(dates + counted)
        slots = sorted((m.start(), name) for name, pat in SLOT_WORDS.items() for m in pat.finditer(clause))
        if not slots:
            slots = [(m.start(), _slot_from_hour(m)) for m in HOUR.finditer(clause)]
        if not slots and (dates or "between" in clause) and (m := BARE_RANGE.search(clause)):
            slots = [(m.start(), _hour_slot(int(m.group(1))))]
        named = max((d for _, d in dates), default=named)
        if _away_until(clause, dates) or (_OUT_OF_TOWN.search(clause) and not BRING.search(clause)):
            never |= {d for _, d in dates}
            continue
        out, lost = _ruled_out(clause, dates, slots, later=" ".join(clauses[i + 1 :]), today=today)
        half_ruled_out = half_ruled_out or lost
        if not lost:
            never |= {d for p, d in dates if p in out}
        days = [d for p, d in dates if p not in out]
        if counted and days and (step := [d for p, d in counted if d in days]):
            reckoned = [(step[-1], [name for p, name in slots if p not in out])]
        times = [name for p, name in slots if p not in out]
        if times and _only_away(clause) and extract_when(" ".join(clauses[i + 1 :]), today)[1]:
            half_ruled_out = half_ruled_out or (days or [None])[0]
            continue  # "morning and afternoon office, come after 5"
        if ELSEWHERE.search(clause):
            continue  # "I ordered on Monday", "leaving tonight": not when they want it
        if BUSY.search(clause):
            if days and times:
                half_ruled_out = half_ruled_out or days[0]  # "exam tomorrow morning, come in the afternoon"
            continue
        if ENGLISH_NOT.search(clause):
            days, times = days[1:], []
        if ERRAND.search(clause) or (TRAVEL.search(clause) and not BRING.search(clause)):
            if len(set(days)) > 1 and not TRAVEL.search(clause):  # "kal paise nikalunga parso subah bhejna"
                wanted[0].append(days[-1])
                wanted[1].extend(times[-1:])
            else:
                errand[0].extend(days)
                errand[1].extend(times)
            continue
        settled |= {d for p, d in dates if d in days and STRESSED.match(clause, p)}
        wanted[0].extend(days)
        wanted[1].extend(times)
        if days and times:
            pairs.append((days[0], times[0]))
        if not wanted[1] and ANYTIME.search(clause):
            wanted[1].append((last[1] if _AFTER_IT.search(clause) else None) or "afternoon")
    if len(set(wanted[0])) > 1 and len({d for d, _ in pairs}) == 1 and wanted[0][0] != pairs[0][0]:
        wanted = ([pairs[-1][0]], [pairs[-1][1]])  # "tomorrow I am at the shop. day after, come at four"
    if len(set(wanted[0])) > 1 and len(settled) == 1:
        wanted = (list(settled), wanted[1])  # "Wednesday or Thursday... Thursday it is"
    if reckoned:  # nobody counts from a day without meaning the result
        wanted = ([reckoned[0][0]], reckoned[0][1] or wanted[1][-1:])
    if any(d not in never for d in wanted[0]):  # "not tomorrow, tomorrow we are locked out, come Wednesday"
        wanted = ([d for d in wanted[0] if d not in never], wanted[1])
    if IN_BETWEEN.search(folded) and len(ends := {d for _, d in _dates_in(folded, today)}) == 2:
        if (max(ends) - min(ends)).days == 2:
            wanted[0][:] = [min(ends) + timedelta(days=1)]
    if not wanted[0] and SAME_DAY.search(folded) and last[0]:
        wanted[0].append(last[0])
    if not wanted[1] and SAME_TIME.search(folded) and (errand[1] or last[1]):
        wanted[1].append((errand[1] or [last[1]])[0])
    if not wanted[0] and errand[0]:
        wanted[0].extend(errand[0])  # "salary on the 16th, come that evening"
        wanted[1].extend(errand[1])
    elif not wanted[0]:
        wanted[1].extend(errand[1])
    day, slot = (wanted[0] or [None])[0], (wanted[1] or [None])[0]
    if len(set(pairs)) == 1 and set(wanted[0]) == {pairs[0][0]}:
        slot = pairs[0][1]  # "I fetch the kids at 3, tomorrow come after 4": the hour named with the day
    if slot and not day:
        day = half_ruled_out  # "kal subah nahi, shaam ko": still tomorrow
    return day, slot


_AFTER_IT = re.compile(
    r"(?<![a-z])(?:(?:us|uss|is|iss)ke\s+ba+d|after\s+(?:that|it)|(?:adhu?kk?u|athu?kk?u)\s+(?:ap+u?ram|mela|piragu))(?![a-z])|(?:उसके|इसके)\s+बाद|(?:அதுக்கு|அதற்கு)\s*(?:அப்புற\S*|மேல\S*|பிறகு)"
)
_UP_TO = re.compile(r"(?<![a-z])(?:till|until|up\s?to|through)\s+(?:the\s+)?$")
_TO_THEN = re.compile(r"^\W*(?:tarikh\s+|ko\s+|तारीख\s+|தேதி\s*)?(?:tak(?![a-z])|तक|வரை|varai)")


def named_day(folded: str, today: date, asked: date | None) -> date | None:
    """The day a later "the day after that" counts from: the one asked for, else the last one they mentioned."""
    folded = _in_figures(respell(NOT_A_TIME.sub(" ", ASKS_THE_DATE.sub(" ", I_MEANT.sub(" ", folded)))))
    days = [d for _, d in _dates_in(folded, today) if (d - today).days <= 6]
    return asked if asked and (asked in days or not days) else max(days, default=None)


def _away_until(clause: str, dates: list) -> date | None:
    """ "Busy till the 16th": every day up to it is out."""
    if not dates or BRING.search(clause):
        return None
    if not any(p.search(clause) for p in (BUSY, UNAVAILABLE, TRAVEL, ELSEWHERE, _GONE)):
        return None
    at, day = dates[-1]
    start = _UP_TO.search(clause[:at])
    end = re.match(r"\S+", clause[at:])
    return day if start or (end and _TO_THEN.match(clause[at + end.end() :])) else None


_GONE = re.compile(
    r"(?<![a-z])(?:out|away|busy|bahar|baahar|gaon|gaanv|native|village|leave|holiday|vacation|oor\w*)(?![a-z])|बाहर|गांव|गाँव|व्यस्त|வெளியூர\S*|ஊர\S*|பிஸி"
)


def turned_down(folded: str, today: date) -> tuple[set[date], set[str]]:
    """The days and times of day the customer said no to, in any part of the message."""
    folded = _NOT_WANTED_THEN.sub("not ", folded)
    folded = _in_figures(respell(NOT_A_TIME.sub(" ", ASKS_THE_DATE.sub(" ", I_MEANT.sub(" ", folded)))))
    folded, event = _before_that(folded, today)
    days, times = set(event), set()
    for clause in filter(None, CLAUSE.split(HOUR_RANGE.sub(_start_of_range, folded))):
        dates = _dates_in(clause, today)
        slots = [(m.start(), name) for name, pat in SLOT_WORDS.items() for m in pat.finditer(clause)]
        out, only_a_part = _ruled_out(clause, dates, slots, later="", today=today)
        if until := _away_until(clause, dates):
            days |= {today + timedelta(days=n) for n in range((until - today).days + 1)}
        times |= {name for p, name in slots if p in out}
        if not only_a_part:
            days |= {d for p, d in dates if p in out}
    return days, times


_EITHER_OR = re.compile(
    r"(?<![a-z])(?:or|ya|illana|illati|illatti)(?![a-z])|या|அல்லது|இல்லனா|இல்லைனா|இல்லாட்டி|[,.;\n]"
)


def choices(text: str, today: date) -> dict[str, str]:
    """ "Tomorrow evening or the day after in the morning": which time belongs to which day, for when they pick one."""
    named = [extract_when(part, today) for part in _EITHER_OR.split(fold(text)) if part and part.strip()]
    pairs = {d.isoformat(): slot for d, slot in named if d and slot}
    return pairs if len(pairs) > 1 else {}


def several(text: str, today: date) -> tuple[bool, bool]:
    """Does the message name more than one day, and more than one time of day? Then their roles must be weighed."""
    folded = _in_figures(respell(NOT_A_TIME.sub(" ", fold(text))))
    days = [d for _, d in _dates_in(folded, today)]
    counted = any(p.search(folded) for p in (DAY_LATER, DAY_AFTER, DAY_EARLIER))
    times = {name for name, pattern in SLOT_WORDS.items() if pattern.search(folded)}
    times |= {_slot_from_hour(m) for m in HOUR.finditer(HOUR_RANGE.sub(_start_of_range, folded))}
    turned_down = not PAST.search(folded) and any(
        p.search(folded) for p in (UNAVAILABLE, BUSY, ELSEWHERE, ERRAND)
    )
    return len(set(days)) + counted > 1 or bool(days and turned_down), len(times) > 1


def _counted_from(clause: str, anchor: date | None, today: date) -> tuple[str, list[tuple[int, date]]]:
    """Days given by counting from one already named: "the day after that", "usse ek din pehle"."""
    found = []
    for pattern, step in ((DAY_LATER, 1), (DAY_AFTER, 1), (DAY_EARLIER, -1)):
        for m in list(pattern.finditer(clause)):
            if anchor and (anchor > today or step == -1):
                day = anchor + timedelta(days=step)
            elif step == -1:
                continue
            else:
                day = today + timedelta(days=2 if pattern is DAY_AFTER else 1)
            if day >= today:
                found.append((m.start(), day))
            clause = _blank(clause, m)
    return clause, found


def _ruled_out(
    clause: str, dates: list, slots: list, later: str, today: date
) -> tuple[set[int], date | None]:
    """Where the days and times stand that the customer turns down, and the day if only its half is gone."""
    out: set[int] = set()
    half_ruled_out = None

    def before(pos: int, items: list) -> set[int]:
        return {p for p, _ in items if 0 < pos - p <= REACH}

    def after(pos: int, items: list, span: int = REACH) -> set[int]:
        return {p for p, _ in items if 0 < p - pos <= span}

    for m in PAST.finditer(clause):
        out |= before(m.start(), dates + slots)
    for m in WAS_AWAY.finditer(clause):
        # "I wasn't home today", "nahi tha kal": the day can follow a statement about the past.
        span = REACH if m.group().startswith(("was", "were", "could")) else m.end() - m.start() + 2
        near = sorted(after(m.start(), dates, span))[:1]
        if span == REACH or not any(p > m.end() for p, _ in slots):  # "nahi tha. kal dopahar" is a request
            out |= set(near)
    for m in EXCEPT_BEFORE.finditer(clause):
        out |= after(m.start(), dates + slots)
    for m in EXCEPT_AFTER.finditer(
        clause
    ):  # "Wednesday evening ke bajay". Not "come at 11, call instead of the bell"
        out |= {p for p in before(m.start(), dates + slots) if len(clause[p : m.start()].split()) <= 3}
    other_day = bool(_dates_in(later, today))
    for p, _ in dates + slots:
        if NOT_JUST_BEFORE.search(clause[:p]) or (other_day and NO_JUST_BEFORE.search(clause[:p])):
            out.add(p)
    for day_at, day in dates:  # "not tomorrow morning, evening": the evening of the same day
        for slot_at, _ in slots:
            if day_at in out and slot_at not in out and 0 < slot_at - day_at <= 14 and not re.search(
                r"[a-z\u0900-\u097f]{2,}\s+(?:not|nahi|nhi|नहीं|नही)\s", clause[day_at:slot_at]
            ) and NOT_JUST_BEFORE.search(clause[:day_at]):  # fmt: skip
                out.add(slot_at)
                half_ruled_out = half_ruled_out or day
    for m in UNAVAILABLE.finditer(clause):
        days_after = after(m.start(), dates) if EITHER_SIDE.match(m.group()) else set()
        slots_after = after(m.start(), slots) if EITHER_SIDE.match(m.group()) else set()
        if slots_after:
            out |= slots_after  # "not available tomorrow morning" leaves tomorrow itself open
        elif days_after:
            out |= days_after
        else:
            lost_days, lost_slots = before(m.start(), dates), before(m.start(), slots)
            if lost_days and lost_slots and not half_ruled_out:
                half_ruled_out = next(d for p, d in dates if p in lost_days)
            out |= lost_days | lost_slots
    return out, half_ruled_out


# Addresses -----------------------------------------------------------------------------------

LEAD_INS = re.compile(
    r"^\W*(?:पता|एड्रेस|முகவரி|அட்ரஸ்|pata)\s*[:\-]\s*|^(?:\S+\s+){0,3}(?:address|pata|पता|एड्रेस)\s+(?:galat|wrong|गलत|ग़लत)\s+(?:\S+\s+){1,3}?(?:tha|thi|था|थी)(?!\w)[,.;।\s]*(?:(?:sahi|सही)\s+(?:hai|h|है|address|pata|पता)(?!\w)[:,\s]*)?|"
    r"(?<!\w)(?:(?:ok|okay|accha|achha|theek\s+hai|सुनिए|ठीक\s+है|अच्छा|சரி|sari|seri)[\s,]+)?(?:(?:let\s+me|i\s+will|i'll|i\s+can)\s+(?:tell|give|send|write|type)(?:\s+(?:you|it|the|my|full|address|again))*|(?:(?:main|mai|mein|hum|मैं|हम)\s+)?(?:batata|batati|bata\s+(?:deta|deti|raha|rahi)|likhta|likh\s+(?:deta|raha|rahi)|बताता|बताती|बता\s+(?:देता|देती|रहा|रही)|लिखता|लिख\s+(?:देता|रहा|रही))\s+(?:hun|hu|hoon|हूं|हूँ)|(?:நானே|நான்|naane|naan)\s+(?:சொல்றேன்|சொல்லறேன்|சொல்கிறேன்|தரேன்|solren|sollren|tharen))\s*[:,.-]+|"
    r"(?:(?:mera|meri|मेरा|என்)\s+)?(?:address|adress|pata|पता|एड्रेस|முகவரி|அட்ரஸ்)\s+(?:badal\w*|change\w*|update\w*|बदल\S*|மாத்\S*|மாற்\S*)(?:\s+(?:do|dijiye|kar\s+do|karo|kar\s+dijiye|दो|दीजिए|कर\s+दो|பண்ணுங்க|பண்ணிடுங்க))?\s*[:,.-]+|"
    r"(?:அங்க|அங்கே|அங்கேயே|वहां|वहीं|wahan|wahin|vahan)\s+(?:hi\s+)?(?:அனுப்பு\S*|வா\S*|கொண்டு\s+வா\S*|भेज\S*(?:\s+(?:दो|दीजिए|देना))?|bhej\w*(?:\s+(?:do|dijiye|dena))?)[.!,]*|"
    r"(?:(?:the|my|this)\s+)?(?:old\s+)?(?:delivery\s+)?(?:address|adress)\s+(?:is|was|given is)?\s*(?:wrong|incorrect|not correct|incomplete)[.!,]*"
    r"|(?:my\s+)?(?:correct|full|new|right|complete|actual|updated)\s+(?:address|adress)\s*(?:is|hai|:|-)*"
    r"|(?:(?:bhaiya|bhai|sir|ji)\s+)?(?:address|pata)\s+(?:ye|yeh|yah)\s+(?:hai|h)(?![a-z])\s*[:-]*|(?:(?:भैया|भाई|सर|जी)\s+)?(?:पता|एड्रेस)\s+(?:ये|यह)\s+है\s*[:-]*"
    r"|(?:my|the)\s+address\s+is\s*:?|(?<![a-z])address\s*[:\-]"
    r"|(?:house|flat)\s*(?:no|number)?\.?\s*(?:is|was)\s+missing[.!,]*"
    r"|(?:please\s+)?(?:deliver|send|update|change)\s+(?:it\s+)?(?:to|at)\s*:?"
    r"|(?<![a-z])(?:sorry|actually|please|hello|hi)[,!\s]+|(?<![a-z])it\s+(?:is|should be)\s*|(?<![a-z])it's\s+"
    r"|(?:mera\s+|yeh\s+|ye\s+)?(?:address|pata)\s+(?:galat|adhura)\s+hai[.!,]*"
    r"|(?:mera\s+)?(?:sahi|naya|poora|pura)\s+(?:address|pata)\s*(?:hai|yeh hai|ye hai|:|-)*|mera\s+(?:address|pata)\s*(?:hai|yeh hai|ye hai|:)*"
    r"|(?:मेरा\s+)?पता\s+(?:गलत|ग़लत|अधूरा)\s+है[।.!,]*|(?:मेरा\s+)?(?:सही|नया|पूरा)\s+(?:पता|एड्रेस|अड्रेस|ऐड्रेस)\s*(?:है|यह है|:)*|मेरा\s+पता\s*(?:है|:)*"
    r"|(?:माफ़ कीजिए|माफ कीजिए|कृपया)[,।\s]*"
    r"|(?:என்\s+)?முகவரி\s+(?:தவறு|தவறானது|தவறாக உள்ளது)[.!,]*|(?:சரியான|புதிய|புது|முழு|என்)\s+(?:முகவரி|அட்ரஸ்)\s*[:\-]*|மன்னிக்கவும்[,.\s]*",
    re.IGNORECASE,
)
PIN_LABEL = (
    r"(?:pin\s*code|pincode|pin|zip|postal code|पिन\s*कोड|पिनकोड|पिन|பின்\s*கோடு|பின்கோடு|பின்|அஞ்சல் குறியீடு)"
)
PIN_TAIL = r"(?:\s*(?:hai|है|ஆகும்|only))?"
PIN_LABELLED = re.compile(
    rf"[,\s]*{PIN_LABEL}\s*(?:is|no|number|hai|है|:|-|=)*\s*(\d[\d ]{{1,8}}\d)(?!\d){PIN_TAIL}", re.IGNORECASE
)
PIN_BARE = re.compile(r"[,\s]*(?<!\d)([1-9]\d{2} ?\d{3})(?!\d)" + PIN_TAIL, re.IGNORECASE)
PIN_SHORT = re.compile(
    r"(?:^|[,\s]+)(?<!\d)([1-9]\d{4}|[1-9]\d{6,7})(?!\d)" + PIN_TAIL + r"\W*$", re.IGNORECASE
)
_STOP_AT = r"(?=\s*(?:[,.;।]|$)|\s+(?:and|pin|aur|पिन|और|மற்றும்|பின்)\b)"
_CLOSE_BY = r"(?:paas|pass|pas|samne|saamne|bagal|peeche|piche)"
_CLOSE_HI = r"(?:पास|सामने|बगल|पीछे|नजदीक|नज़दीक)"
_CLOSE_TA = r"(?:பக்கத்துல|பக்கத்தில்|பக்கத்துலயே|எதிர்ல|எதிரில்|எதிருல|எதிரே|பின்னாடி|பின்னால்)"
_PLACE = r"(?:mandir|temple|masjid|church|school|college|hospital|bank|atm|store|shop|dukan|mall|park|station|market|medical|petrol|pump|bakery|hotel|gym|clinic|मंदिर|मस्जिद|स्कूल|कॉलेज|अस्पताल|बैंक|दुकान|पार्क|स्टेशन|मेडिकल|होटल|बाजार)"
_PLACE_TA = r"(?:கோயில்|கோவில்|ஸ்கூல்|பள்ளி|காலேஜ்|மருத்துவமனை|ஆஸ்பத்திரி|கடை|பேங்க்|வங்கி|ஸ்டாண்ட்|ஸ்டேஷன்|ஹோட்டல்|பார்க்|மண்டபம்)"
LANDMARKS = [
    # "neeche medical store hai", "पास में शिव मंदिर": a known kind of place next to a word for near
    re.compile(rf"(?:^|[,;।.]\s*)(?:{_CLOSE_BY}|neeche|niche|upar)\s+(?:(?:mein|me|hi)\s+)?((?:[a-z]+\s+){{0,3}}{_PLACE}(?:\s+store)?)(?:\s+(?:hai|h|he))?(?=\s*(?:$|[,;।.]))", re.IGNORECASE),
    re.compile(rf"(?:^|[,;।.]\s*)(?:{_CLOSE_HI}|नीचे|ऊपर)\s+(?:(?:में|ही)\s+)?((?:[{DEV}]+\s+){{0,3}}{_PLACE}(?:\s+स्टोर)?)(?:\s+है)?(?=\s*(?:$|[,;।.]))"),
    re.compile(r"(?:^|[,;.]\s*)([^,;.\d]{3,40}?)\s+கிட்ட(?:\s+(?:தான்|இருக்கு))?(?=\s*(?:$|[,.]))"),
    re.compile(rf"(?:^|[,;.]\s*)([^,;\d]*{_PLACE_TA}\S*)\s+கிட்ட(?:\s+(?:தான்|இருக்கு))?(?![{TAM}])"),
    # Said on its own, place last: "paas mein Hanuman mandir hai", "பக்கத்துல ஐயப்பன் கோவில் இருக்கு"
    re.compile(rf"(?:^|[,;।.]\s*)(?:(?:ghar|makan|iske|uske)\s+(?:ke\s+)?)?{_CLOSE_BY}\s+(?:(?:mein|me|main|hi)\s+)+(?:ek\s+)?([^,;।\d]{{3,40}}?)\s+(?:hai|h|padta\s+hai|he)(?![a-z])", re.IGNORECASE),
    re.compile(rf"(?:^|[,;।.]\s*)(?:(?:घर|मकान|इसके|उसके)\s+(?:के\s+)?)?{_CLOSE_HI}\s+(?:(?:में|ही)\s+)+(?:एक\s+)?([^,;।\d]{{3,40}}?)\s+(?:है|पड़ता\s+है)(?![{DEV}])"),
    re.compile(rf"(?:^|[,;.]\s*){_CLOSE_TA}\s+(?:ஒரு\s+)?([^,;\d]{{3,40}}?)\s+(?:இருக்கு|இருக்குது|உள்ளது|இருக்கிறது)(?![{TAM}])"),
    re.compile(r"(?:^|[,;.]\s*)(?:pakkathula|pakathula|pakkathil|ethirla|edhirla)\s+(?:oru\s+)?([^,;\d]{3,40}?)\s+(?:irukku|iruku|irukku)(?![a-z])", re.IGNORECASE),
    re.compile(r"(?:^|[,;.]\s*)(?:there\s+is|there's|theres)\s+(?:a|an|the|one)\s+([^,;\d]{3,40}?)\s+(?:near\s?by|next\s+door|close\s+by|opposite|right\s+there)(?![a-z])", re.IGNORECASE),
    re.compile(r"[,\s]*(?<![a-z])(?:the\s+)?(?:nearest\s+)?landmark\s*(?:is|hai|:|-)*\s*([^,;।]+?)" + _STOP_AT, re.IGNORECASE),
    re.compile(r"[,\s]*(?:लैंडमार्क|லேண்ட்மார்க்|அடையாளம்)\s*(?:है|:|-)*\s*([^,;।]+?)" + _STOP_AT),
    re.compile(
        r"[,\s]*(?<![a-z])(?:near\s?by|near|opposite|opp\.?|behind|beside|next to|in front of|close to)\s+(?:to\s+|the\s+)?([^,;।]+?)" + _STOP_AT,
        re.IGNORECASE,
    ),
    re.compile(r"(?:^|[,;।.]\s*)([^,;।]+?)\s+(?:ke|k)\s+(?:upar|uper|neeche|paas|pas|pass|samne|saamne|peeche|piche|bagal\s*(?:mein|me)?)(?:\s+(?:hai|mein|me))?(?![a-z])", re.IGNORECASE),
    re.compile(rf"(?:^|[,;।.]\s*)([^,;।]+?)\s+के\s+(?:ठीक\s+|बिल्कुल\s+|बिलकुल\s+|एकदम\s+)?(?:ऊपर|नीचे|पास|सामने|पीछे|बगल|नज़दीक|नजदीक)(?:\s+(?:में|ही))?(?:\s+है)?(?![{DEV}])"),
    re.compile(r"(?:^|[,;.]\s*)([^,;.]+?)\s+(?:pakk?a[th]+(?:il|ula|la)|pakkam|ethir(?:la|e|il)|edhir(?:la|e|il)|pinnadi|munnadi|arugil)(?![a-z])", re.IGNORECASE),
    re.compile(rf"(?:^|[,;.]\s*)([^,;]+?)\s+(?:அருகில்|அருகில|அருகே|பக்கத்தில்|பக்கத்துல|பக்கம்|எதிரில்|எதிர்ல|எதிருல|எதிரே|பின்னால்|பின்னாடி|பின்புறம்)(?:\s+தான்)?(?:\s+(?:உள்ளது|இருக்கு|இருக்கிறது|வீடு|என்\s+வீடு))*(?![{TAM}])"),
]  # fmt: skip
ADDRESS_WORDS = rx(
    "flat", "house", "plot", "road", "rd", "street", "st", "nagar", "colony", "sector", "apartment", "apartments", "lane",
    "cross", "block", "floor", "tower", "society", "building", "bldg", "phase", "layout", "enclave", "vihar", "gali", "makan",
    "door no", "h no", "h\\.no", "villa", "residency", "marg", "chowk", r"(?:(?<=th )|(?<=st )|(?<=nd )|(?<=rd )|(?<=\d ))main", r"main\s+(?:road|rd|street|gate|bazaar|market)", "extension", "puram", "salai",
    "मकान", "गली", "नगर", "कॉलोनी", "सेक्टर", "फ्लैट", "प्लॉट", "रोड", "स्ट्रीट", "अपार्टमेंट", "एवेन्यू", "टावर", "टॉवर", "लेन", "मार्ग", "बिल्डिंग", "सोसायटी", "सोसाइटी", "ब्लॉक", "मोहल्ला", "मुहल्ला", "कालोनी",
    "ஸ்ட்ரீட்", "ரோடு", "ரோட்", "அபார்ட்மெண்ட்", "ஃபிளாட்", "ஃப்ளாட்", "பிளாட்", "காலனி", "மாடி", "வீட்டு நம்பர்", "கதவு நம்பர்", "avenue", "heights", "mohalla", "மனை", "வீட்டு எண்", r"வீதி\S*", r"[\u0b80-\u0bff]+(?:தெரு|வீதி)\S*", "தெரு", "நகர்", "சாலை", "கதவு எண்",
)  # fmt: skip
PLACE_WORDS = rx(
    "temple", "mandir", "masjid", "mosque", "church", "school", "college", "hospital", "bank", "atm", "store", "shop", "mall", "park", "station", "metro", "market", "pharmacy", "medical", "petrol", "pump", "bakery", "hotel", "stand", "gate", "gym", "clinic", "tank", "bridge", "signal", "circle",
    "मंदिर", "मस्जिद", "स्कूल", "अस्पताल", "बैंक", "दुकान", "पार्क", "கோயில்", "பள்ளி", "மருத்துவமனை", "கடை", "வங்கி",
)  # fmt: skip
HOUSE_NUMBER = re.compile(r"\d|[a-z]-?\d", re.IGNORECASE)
_PLACE_PART = r"(?:tower|floor|lane|gate|wing|block|building|bldg|plaza|complex|arcade|road|street|nagar|colony|sector|gali|cross|phase|layout|villa|residency|apartments?|society|chowk|marg)"
NEW_PLACE = re.compile(  # "deliver to my office Star Tower fifth floor", "send it to the third lane, blue gate"
    rf"(?<![a-z])(?:deliver|send|bring|drop|ship|courier)(?:\s+(?:it|this|that|the\s+parcel|my\s+parcel|my\s+order))?\s+(?:to|at)\s+(?:[^.!?;]*\s)?{_PLACE_PART}(?![a-z])"
    r"|(?<![a-z])(?:deliver|send|bring|drop|ship)(?:\s+(?:it|this|the\s+parcel))?\s+(?:to|at)\s+(?:my|our)\s+(?:new\s+)?(?:office|shop|work\w*|factory|hostel|pg)\s+[^.!?;]*(?:instead|not\s+(?:to\s+)?(?:my\s+)?(?:home|house))"
    r"|(?:shifted|moved)\s+(?:to|into)\s+(?:a\s+new\s+|another\s+)?(?:house|flat|place|home|address|city|[^.!?;]*"
    + _PLACE_PART
    + r")(?![a-z])"
)
LANDMARK_WORD = re.compile(fold("landmark|लैंडमार्क|लँडमार्क|லேண்ட்மார்க்|அடையாளம்"))
NO_LANDMARK = rx(
    r"(?:कोई|कुछ)\s+(?:खास\s+|बड़ी\s+|बडी\s+)?(?:निशानी|पहचान)\s+(?:तो\s+)?नहीं", r"(?:koi|kuch)\s+(?:khaa?s\s+)?(?:nishani|nishaani|pehchan)\s+(?:to\s+)?(?:nahi|nahin|nhi)", r"(?:அடையாளம்|adaiyaalam|adayalam)\s+(?:\S+\s+)?(?:எதுவும்\s+)?(?:இல்ல|illa)",
    r"no\s+(?:\w+\s+){0,2}landmarks?", r"(?:not|don't|dont|doesn't|without|isn't|isnt)\s+(?:\w+\s+){0,3}landmarks?",
    r"landmarks?\s+(?:\w+\s+)?(?:nahi|nahin|nhi|illai|illa)", r"nothing(?:\s+(?:near\w*|special|famous|here|around))?", "none", "skip",
    r"(?:landmarks?|लैंडमार्क|लँडमार्क)\s+(?:\S+\s+)?नहीं", r"(?:landmarks?|लैंडमार्क|लँडमार्क)\s+(?:(?:to|toh|bhi|kuch|koi|aisa|khaas|khas|तो|भी|कुछ|कोई|ऐसा|खास)\s+){1,4}(?:nahi|nahin|nhi|नहीं)", r"landmarks?\s+(?:\S+\s+)?இல்ல", r"(?:லேண்ட்மார்க்|அடையாளம்)\s+(?:\S+\s+){0,2}கிடையா", r"(?:ஒண்ணும்|எதுவும்|ஒன்றும்)\s+(?:கிடையா|இல்ல)", r"(?:லேண்ட்மார்க்|அடையாளம்)\s+(?:\S+\s+)?இல்ல",
)  # fmt: skip
BARE_NO = re.compile(
    r"^\W*(?:no|nope|nah|na|none|nahi|nahin|nhi|nahi hai|koi nahi|koi nahi hai|kuch nahi|kuch nahi hai|not really|illai|illa|नहीं|नहीं है|कोई नहीं|कुछ नहीं|कुछ नहीं है|இல்லை|எதுவும் இல்லை)\W*$"
)
NOT_A_PLACE = rx(
    r"எந்த\s+(?:நேர|டைம|நாள)\S*",
    r"(?:அவ|இவ)\S*\W*$",
    r"(?:மாமா|அத்தை|தாத்தா|பாட்டி|மனைவி|கணவர்|வாட்ச்மேன்)\W*$",
    r"(?:papa|mummy|mumma|mom|dad|wife|husband|bhai|bhaiya|appa|amma|father|mother|aap|un|in|kis\w*)\W*$",
    r"(?:पापा|मम्मी|माँ|मां|भाई|भैया|पति|पत्नी|आप|उन|इन|किसी)\W*$",
    r"(?:அப்பா|அம்மா|அண்ணா|அக்கா)\W*$",
    "wrong",
    "nahi",
    "nahin",
    "missing",
    "galat",
    "incorrect",
    "incomplete",
    "गलत",
    "नहीं",
    "தவறு",
    "இல்லை",
)
_NO = r"(?:no|number|num|नंबर|नम्बर|எண்|நம்பர்)(?![a-z])"
HOUSE_LABEL = r"(?:flat|house|door|plot|shop|h|makaan|makan|ghar|dukaan|dukan|veetu|veettu|kadhavu|घर|दुकान|फ्लैट|फ़्लैट|मकान|வீட்டு|கதவு|டோர்|ஃபிளாட்|பிளாட்)"
HOUSE_IS = re.compile(
    rf"(?i)^(?:the|my|mera|मेरा)?\s*({HOUSE_LABEL}(?:\s*{_NO}\.?)?)\s*(?:is|hai|:)\s*(?=\S*\d)"
)
_MY_HOUSE = re.compile(  # "mera ghar 31 number hai, Main Road"
    r"(?i)^(?:mera|hamara|मेरा|हमारा|my|our)\s+(?:ghar|makan|house|घर|मकान)\s+(?:ka\s+|का\s+)?(?:(?:number|no\.?|नंबर)\s+)?(?:is\s+)?([a-z]{0,2}-?\d\S*?)(?:\s+(?:number|no|नंबर))?(?:\s+(?:hai|h|है))?\s*(?:,|$)\s*"
)
HOUSE_START = re.compile(
    rf"(?i)^(?:{HOUSE_LABEL}\s*)?(?:{_NO}\.?\s*)?[:#-]?\s*#?[a-z]{{0,2}}[-/ ]?\d+(?:[-/]\w+|[a-z])?(?![\w])(?!\s*(?:cross|main|floor|phase|block|stage))"
)


_AREA_NUMBER = re.compile(
    r"(?i)(?<![a-z])(?:sector|sec|phase|block|ward|stage|zone|area|cross|main|gali|lane|street|road)\s*(?:no\.?|number)?\s*-?\s*\d+[a-z]?(?![a-z\d])"
    r"|(?:सेक्टर|फेज|फ़ेज|ब्लॉक|वार्ड|गली|लेन)\s*(?:नंबर|नं\.?)?\s*\d+|(?:செக்டர்|பிளாக்|வார்டு)\s*\d+|\d+(?:st|nd|rd|th)\s+(?:cross|main|block|stage|phase|floor|street|avenue)"
)


_OWN_HOUSE = re.compile(
    r"(?:(?<![a-z])(?:house|flat|makan|ghar|plot|door|h\.?\s*no|veedu)|मकान|फ्लैट|फ्लॅट|प्लॉट|घर|வீட்டு|வீடு|கதவு|பிளாட்|ஃப்ளாட்|ஃபிளாட்|மனை)\s*(?:no|number|num|नंबर|नम्बर|நம்பர்|எண்)?\s*[.:#-]?\s*[a-z]?-?\d+[\w/-]*"
)


def merge_line1(old: str, new: str) -> str:
    """Join the parts a customer sends one by one, and let a corrected house number replace only itself."""
    if not old or fold(old) in fold(new):
        return new
    if HOUSE_START.search(old) and not HOUSE_START.match(new) and _OWN_HOUSE.search(fold(new)) and ADDRESS_WORDS.search(_OWN_HOUSE.sub(" ", fold(new))):  # fmt: skip
        return new  # "गली 3, मकान 21": a whole new address that opens with its street
    was, now = HOUSE_START.match(old), HOUSE_START.match(new)
    if now and not new[now.end() :].strip(" ,."):  # only a number was sent
        street = old[was.end() :].strip(" ,.") if was else old
        return f"{new}, {street}" if street else new
    if (was or re.search(r"\d", old)) and not now and not re.search(r"\d", new):
        return (
            old if fold(new) in fold(old) else f"{old.strip(' ,.')}, {new}"
        )  # the locality, sent on its own
    if not now and HOUSE_NUMBER.search(old) and not re.search(r"\d", _AREA_NUMBER.sub(" ", new)):
        # "now at C-204 Green Valley", then "sector 62 Noida": the number belongs to the area, not to a new house
        return old if fold(new) in fold(old) else f"{old.strip(' ,.')}, {new}"
    if was and not now:
        street = old[was.end() :].strip(" ,.")
        return old if fold(new) in fold(old) else f"{old}, {new}" if street else f"{old.strip(' ,.')}, {new}"
    if not now and not re.search(r"\d", old + new) and not ADDRESS_WORDS.search(fold(new)):
        return f"{old.strip(' ,.')}, {new}"  # "Rose Villa", then "Andheri West"
    return new


CITY_NAMES = {
    "delhi": "new delhi|दिल्ली|டெல்லி|டில்லி", "mumbai": "bombay|मुंबई|मुम्बई|மும்பை", "bengaluru": "bangalore|बेंगलुरु|बैंगलोर|बंगलौर|பெங்களூரு|பெங்களூர்|பெங்களூரு",
    "chennai": "madras|चेन्नई|சென்னை", "hyderabad": "हैदराबाद|ஹைதராபாத்", "kolkata": "calcutta|कोलकाता|கொல்கத்தா", "pune": "पुणे|பூனே|புனே", "ahmedabad": "अहमदाबाद|அகமதாபாத்",
    "jaipur": "जयपुर|ஜெய்ப்பூர்", "lucknow": "लखनऊ|லக்னோ", "coimbatore": "kovai|कोयंबटूर|கோயம்புத்தூர்|கோவை", "gurugram": "gurgaon|गुरुग्राम|गुड़गांव", "noida": "नोएडा", "madurai": "மதுரை", "indore": "इंदौर", "bhopal": "भोपाल", "patna": "पटना",
    "prayagraj": "allahabad|प्रयागराज|इलाहाबाद", "varanasi": "banaras|वाराणसी|बनारस", "kanpur": "कानपुर", "dehradun": "देहरादून", "nagpur": "नागपुर", "raipur": "रायपुर", "chandigarh": "चंडीगढ़",
    "surat": "सूरत", "vadodara": "baroda|वडोदरा", "tiruchirappalli": "trichy|திருச்சி|திருச்சிராப்பள்ளி", "visakhapatnam": "vizag", "mysuru": "mysore", "kochi": "cochin", "thiruvananthapuram": "trivandrum",
}  # fmt: skip


def names_city(line: str, city: str) -> bool:
    """Is this city already in the line, in any of our scripts?"""
    line, city = fold(line), fold(city)
    for name, others in CITY_NAMES.items():
        spellings = [name, *(fold(o) for o in others.split("|"))]
        if city in spellings:
            return any(s in line for s in spellings)
    return city in line


def only_number(line1: str) -> bool:
    m = HOUSE_START.match(line1)
    return bool(m) and not line1[m.end() :].strip(" ,.")


def _drop_schedule(text: str) -> str:
    """Take "tomorrow evening" out of an address message, so it cannot end up printed on a label."""
    kept = []
    for part in re.split(r"(?<=[,;।])|(?<=[.!?])\s", text):
        folded = fold(part)
        if (
            any(extract_when(folded, date(2024, 1, 1)))
            and not ADDRESS_WORDS.search(folded)
            and not PLACE_WORDS.search(folded)
        ):
            if not re.search(r"\d", re.sub(r"\d{1,2}\s*(?:st|nd|rd|th|am|pm|baje|बजे|dec|jan)", "", folded)):
                continue
        for m in sorted((m for _, p in DAY_WORDS for m in p.finditer(folded)), key=lambda m: m.start()):
            if m.start() > 3 and len(folded) == len(part):
                head = re.sub(
                    r"(?i)[\s,]*(?:(?:and|aur|please|pls|come|deliver|send|it|on|by|me|में)\s+)*$",
                    "",
                    part[: m.start()] + " ",
                )
                if head.strip():
                    part = head
                break
        kept.append(part)
    return " ".join(kept)


HOME_IS = re.compile(
    r"(?i)^(?:(?:mera|मेरा|my|என்|நம்ம)\s+)?(?:ghar|house|home|घर|வீடு)\s+(?:to\s+|toh\s+|is\s+|तो\s+|)(?=\S)"
)


# Numbers that count something or name a day or an hour, so they are not a house.
COUNTS = re.compile(
    r"\d+\s*(?:லேர்ந்து|லேந்து|லிருந்து|ல\s+இருந்து|la\s+irundh?u|lerndhu|to|-)\s*\d+\s*(?:மணி\S*\s*|mani\w*\s*)?(?:க்குள்ள?|குள்ள?|வரை|ku?lla|varai|within)\S*|"
    r"\d+\s*(?:baj\w*|ish(?![a-z])|ku\s+(?:munnadi|mela|apra?m|appuram|mun)|(?:மணி)?க்கு\s*(?:முன்|மேல|அப்புற))|"
    r"(?<![a-z])(?:till|until|past)\s+\d+|\d+\s*(?:ke\s+baad|के\s+बाद|tak|तक|வரை|se\s+pehle|से\s+पहले)(?![a-z\u0900-\u0963])|"
    r"\d+\s*(?:cash|cod|नकद|कैश|काश|காசு|கேஷ்)(?![a-z\u0900-\u0963])|"
    r"\d+\s*(?:st|nd|rd|th|am|pm|baje|bje|bajhe|o'? ?clock|din|days?|hours?|hrs?|ghante|minutes?|mins?|times?|baar|बार|दिन|बजे|घंटे|मिनट|நாள்|மணி|தடவை|தேதி|tarikh|तारीख|ko|को|dec|jan|%|rs|rupees|rupaye|रुपये)(?![a-z\u0900-\u0963])(?!\s*(?:cross|main|floor|street|lane|road|block|phase|stage))"
    r"|\d+\s+or\s+so(?![a-z])|(?<![a-z])say\s+\d+|(?<![a-z])(?:rs\.?|₹|after|before|around|by|at)\s*\d+"
)
# "House no 14, no sorry 41, ...": the number they settle on.
_A_NUMBER = r"(?:[A-Za-z]-?)?\d{1,4}(?:[-/]\d{1,4})?[A-Za-z]?"
SETTLES_ON = re.compile(
    rf"(?i)(?<![\w/-]){_A_NUMBER}\s*(?:[,.…-]+\s*|\s+)(?:(?:oh|bhai|yaar|भाई|यार|hai|है|oops|arre|are|wait|sorry|nahi|nahin|nhi|nai|no|illa|நோ|இல்ல|नहीं|actually|i mean)\W+)+(?=(?:(?:flat|house|door|number|no)\W+)?{_A_NUMBER}(?!\w))"
)
NOT_THAT_NUMBER = re.compile(rf"(?i)(?<=\d)([A-Za-z]?)\s*,?\s+not\s+{_A_NUMBER}(?!\w)")
SHOULD_BE = re.compile(
    rf"(?i)^[^,]*?(?:sh(?:ou)?ld\s+be|is\s+actually|sahi\s+(?:hai|h)|सही\s+है|correct\s+(?:one|number|address)\s+is)\s+(?={_A_NUMBER}(?!\w))"
)


def whole_address(line1: str) -> bool:
    """ "12/7 Lake View Road, West Mambalam" is an address. "Use gate 1" tells the courier how to come in."""
    return names_street(line1) and bool(HOUSE_START.match(line1))


def names_street(text: str) -> bool:
    """ "77, Tagore Marg" answers the question about the pincode with the rest of the address."""
    return "," in text and bool(ADDRESS_WORDS.search(fold(text)))


# "The street name has changed" says that something is wrong with the address. It is not an address.
_ABOUT_ADDRESS = re.compile(
    fold(
        r"(?<![a-z])(?:changed|missing|wrong|badal|galat|chhoo?t)(?![a-z])|बदल|गलत|छूट|மாறி|மாத்த|தப்பு|தப்பா|தவறு|விட்டு"
    )
)


_DIGIT_WORDS = {
    0: "zero oh nil shunya shoonya sunya शून्य जीरो ज़ीरो पूज्य பூஜ்யம் பூஜ்ஜியம் ஜீரோ poojyam",
    1: "one ek एक ஒன்று ஒண்ணு onnu", 2: "two do दो இரண்டு ரெண்டு rendu", 3: "three teen तीन மூன்று மூணு moonu", 4: "four char chaar चार நான்கு நாலு naalu",
    5: "five paanch panch पांच पाँच ஐந்து அஞ்சு anju", 6: "six chhe che chhah छह छः छे छ: ஆறு aaru", 7: "seven saat सात ஏழு ezhu", 8: "eight aath आठ எட்டு ettu",
    9: "nine nau नौ ஒன்பது ஒம்பது ஒம்போது onbathu ombodhu",
}  # fmt: skip
_DIGIT_WORDS = {fold(w): str(n) for n, ws in _DIGIT_WORDS.items() for w in ws.split()}
_ONE_DIGIT = rf"(?:(?:double|triple|डबल|ट्रिपल|டபுள்)[\s-]+)?(?:{'|'.join(sorted(map(re.escape, _DIGIT_WORDS), key=len, reverse=True))}|\d)"
_SPOKEN_PIN = re.compile(
    rf"(?<![\w\u0900-\u0bff]){_ONE_DIGIT}(?:[\s,.-]+{_ONE_DIGIT}){{3,9}}(?![\w\u0900-\u0bff])"
)


def _digits_said(text: str) -> str:
    """ "pin eight zero double zero one three" -> "pin 800013", as voice typing writes it. Six digits or nothing."""

    def join(m: re.Match) -> str:
        out, times = "", 1
        for word in re.split(r"[\s,.-]+", fold(m.group())):
            if word in ("double", "डबल", "டபுள்") or word in ("triple", "ट्रिपल"):
                times = 3 if word in ("triple", "ट्रिपल") else 2
            else:
                out, times = out + _DIGIT_WORDS.get(word, word) * times, 1
        return out if len(out) == 6 and not m.group().replace(" ", "").isdigit() else m.group()

    folded = fold(text)
    if not (m := _SPOKEN_PIN.search(folded)) or (said := join(m)) == m.group():
        return text
    whole = text if len(text) == len(folded) else folded  # keep the capitals of the address where we can
    return whole[: m.start()] + said + whole[m.end() :]


LEFT_OVER = re.compile(  # what stays of "the correct address is C/O …" and "My pin is 40005, 22 Rose Street"
    r"(?i)^(?:(?:my|our|mera|meri|mere|is|its|it's)\b\s*(?:[,:-]\s*(?=\S)|(?=\d|[cs]/o))|the\s+(?=[cs]/o|\d|flat|house|plot|door|h\.?\s*no)|(?:मेरा|मेरी|मेरे)\s*,\s*)+"
)


_NOT_X_BUT_Y = re.compile(  # "16 nahi 17, on the 16th we go to a wedding": two dates, not a house number
    r"(?i)^\W*(1[3-9]|2\d|3[01])\s+(?:nahi+|nahin|nhi|not|illa|नहीं|नही|இல்ல)\W+(1[3-9]|2\d|3[01])(?![\w/-])"
)


_LABEL_TYPO = re.compile(  # "huse 205", "maakn no 48", "lanmdark is the water tank"
    r"(?i)(?<![\w-])(?:[a-z]{4,6}(?=\s+(?:no|number|num)?\.?\s*[a-z]?-?\d)|l[a-z]{6,8}(?![\w-]))"
)


def _label(m: re.Match) -> str:
    word = m[0].lower()
    if word in VOCABULARY:
        return m[0]
    right = _nearest(word, ["landmark"] if len(word) > 6 else ["house", "flat", "door", "plot", "makan"])
    return right if right != word else m[0]


_A_HOUSE = re.compile(rf"(?i)(?<![\w/-])(?:{HOUSE_LABEL}(?![a-z])|{_A_NUMBER}(?![\w/-]))")
_TELLS = re.compile(  # "new place is", "we shifted to", "पता बदल गया है, अब", "புது வீடு"
    r"(?<![a-z])(?:new|naya|nay[ie]|pudhu|pudhiya|shift\w*|mov(?:e|ed|ing)|chang\w*|badal\w*|badl\w*|correct|sahi|actual|right|is|it's|its|to|address|adress|pata|location|live|lives|living|stay|staying|reh\w*|rah\w*|at|ab|now)(?![a-z])"
    r"|नया|नये|नए|शिफ्ट|बदल|सही|पता|एड्रेस|रहत|अब(?= |$)|புது|புதிய|மாறி|மாத்தி|மாற்றி|அட்ரஸ்|முகவரி|இப்ப"
)


def _without_lead(line1: str) -> str:
    """What the courier reads starts at the house. Only everyday words that announce an address are taken away."""
    m = _A_HOUSE.search(line1)
    lead = fold(line1[: m.start()]) if m and m.start() else ""
    words = re.findall(r"[^\W\d_][^\s,.:;-]*", lead)
    known = words and len(words) <= 9 and all(w in VOCABULARY for w in words)
    if known and _TELLS.search(lead) and not re.search(r"\d", lead) and not PLACE_WORDS.search(lead):
        return line1[m.start() :]
    return line1


_TALK = re.compile(
    r"(?<![a-z])(?:i|i'm|he|she|they|we|is|was|were|are|am|have|has|had|my|there|tha|thi|the|hu|hoon|maine|main|mera|meri|mere|naan|enaku|en|iruku|irukku|irunthen)(?![a-z])"
    r"|(?<![\u0900-\u0963])(?:मैं|मैंने|मेरा|मेरी|मेरे|था|थी|थे|हूं|तो)(?![\u0900-\u0963])|(?<![\u0b80-\u0be5])(?:நான்|எனக்கு|என்|இருக்கு|இருந்தேன்)(?![\u0b80-\u0be5])"
)


def extract_address(raw: str, expecting: str | None) -> dict:
    """Pull line1, landmark and pincode out of free text.

    `expecting` is the field we just asked for (address | landmark | pincode), or None
    when the customer volunteers something. Without it we demand stronger evidence.
    """
    if not expecting and _NOT_X_BUT_Y.match(raw):
        return {}
    if (
        not expecting and _TALK.search(fold(raw)) and not re.search(r"\d{6}|,.*,", raw)
    ):  # "I am on the 3rd floor"
        raw = re.sub(
            r"(?i)(?:on|in)?\s*(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+floor(?:\s+(?:pe|par|me))?", " ", raw
        )
    text, out = _digits_said(_LABEL_TYPO.sub(_label, tidy(raw))), {}
    text = re.sub(rf"(?i)(?<![\w/-])({_A_NUMBER})\s+(?:hai|है|h)\s*[।.,]\s*", r"\1, ", text)
    text = re.sub(r"(?i)(?<=\d),(?=\d{3}\s*(?:cash|rs|rupees|rupaye|/-|रुपये|ரூபா|कैश|நகத))", "", text)
    text = SHOULD_BE.sub("", SETTLES_ON.sub("", NOT_THAT_NUMBER.sub(r"\1", text)))
    text = re.sub(  # "12 ku munnadi" is before noon, not in front of number 12
        r"(?i)(?<![\w/-])\d{1,2}\s*(?:mani\s*)?(?:ku|மணிக்கு|க்கு)\s*(?:munn?a+di|munbu|mela|apra?m|appuram|முன்\S*|மேல\S*|அப்புறம்|பிறகு)",
        " ",
        text,
    )
    # Money, and what they have or keep of it: "500 rubaa dhan iruku", "I'll keep 1549 ready".
    text = re.sub(
        r"(?i)(?<![\w/-])\d{2,5}\s*(?:ru?ba+i?|rupa+i?|roobai|rupees?|rs|ரூபா\S*|ரூவா|रुपये|रुपए|रुपया)(?![a-z])"
        r"|(?<![a-z])(?:keep|have|arrange|rakh\w*)\s+(?:rs\.?\s*|₹\s*)?\d{2,5}\s+(?:cash\s+)?(?:ready|cash|rupees|taiyaa?r)(?![a-z])"
        r"|(?<![\w/-])\d{3,5}\s+(?:nu|ன்னு|னு)\s+(?:sol|சொல்)\S*",
        " ",
        text,
    )
    # A mobile number is not a pincode or a house number.
    text = re.sub(
        r"(?i)(?:(?<![a-z])(?:call|contact|phone|mobile|mob|ph)\b[\s:.]*(?:me|no|number)?[\s:.]*(?:on|at|is)?[\s:.]*)?(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)",
        " ",
        text,
    )
    text = re.sub(  # "I am 71 years old", "my age is 71"
        r"(?i)(?:(?<![a-z])(?:age|umar|umr|vayasu|father|mother|dad|mom|mum|papa|mummy|dadi|dada|nani|nana|grand\w+)|उम्र|வயசு|வயது)\s+(?:is\s+|hai\s+|to\s+|तो\s+)?\d{1,3}(?!\d)(?:\s+so(?![a-z]).*)?|(?<!\d)\d{1,3}\s*(?:years?|yrs?|saal|sal|vayasu|வயசு|வயது|साल|वर्ष)(?:\s+(?:old|ka|ki|ke|का|की|के|ஆ\S*))?(?![a-z\u0900-\u0963])",
        " ",
        text,
    )
    text = _settled_pincode(text)
    if m := (PIN_LABELLED.search(text) or PIN_BARE.search(text)):
        digits = m.group(1).replace(" ", "")
        out["pincode" if len(digits) == 6 and digits[0] != "0" else "bad_pincode"] = digits
        text = text[: m.start()] + ", " + text[m.end() :].lstrip(" ,")
    elif (expecting in ("address", "pincode") or "," in text) and (m := PIN_SHORT.search(text)):
        out["bad_pincode"] = m.group(1)
        text = text[: m.start()] + text[m.end() :]
    elif (
        expecting == "pincode"
        and not names_street(text)
        and (m := re.fullmatch(r"\D*(\d{2,9})\D*", text))
        and not re.search(
            r"(?i)नंबर\s|number\s\w|के\s+(?:सामने|पास|पीछे)|ke\s+(?:samne|paas|piche)|near|opposite|behind|கிட்ட|பக்க|எதிர",
            text,
        )
    ):
        return {"bad_pincode": m.group(1)}

    text = _drop_schedule(LEAD_INS.sub(" ", text))
    if NO_LANDMARK.search(fold(text)) and (expecting == "landmark" or LANDMARK_WORD.search(fold(text))):
        out["no_landmark"] = True
        text = ", ".join(part for part in re.split(r"[,;।]|\.\s", text) if not NO_LANDMARK.search(fold(part)))
        if not re.search(r"\d", text):
            return out  # "no landmark, it's a straight road"
    for pattern in LANDMARKS if not out.get("no_landmark") else ():
        if (m := pattern.search(text)) and (value := _clean(m.group(1))):
            # "Flat 3 near X ke paas": keep only the last comma-free chunk, which the pattern ensures.
            # "Flat 3 Sector 21 SBI ATM ke paas" without commas: the address ends at its last number.
            if (joined := re.match(r"(.*\d\S*)\s+(\D+)$", value)) and ADDRESS_WORDS.search(
                fold(joined.group(1))
            ):
                out["landmark"] = joined.group(2)
                text = f"{text[: m.start()]}, {joined.group(1)}, {text[m.end() :]}"
                break
            if (
                len(value) > 60
                or "?" in value
                or NOT_A_PLACE.search(fold(value))
                or re.search(r"(?i)^(?:me|my|by|mere|mera)\b", value)
            ):
                continue
            # "Not dmart, it's the petrol pump": the one they settle on.
            value = re.sub(r"(?i)^(?:is\s+)?not\s+.+?[\s,]+(?:its|it's|it\s+is|but)\s+(?:the\s+)?", "", value)
            out["landmark"] = HOME_IS.sub("", value)
            text = text[: m.start()] + ", " + text[m.end() :]
            break
    rest = HOUSE_IS.sub(r"\1 ", _MY_HOUSE.sub(r"\1, ", _clean(_drop_preamble(text))))
    folded = fold(rest)
    has_digit, has_word = bool(HOUSE_NUMBER.search(rest)), bool(ADDRESS_WORDS.search(folded))
    listed = rest.count(",") >= 1 and len(rest) > 10 and has_digit
    if not re.search(r"\d", COUNTS.sub(" ", folded)):
        listed = has_digit = False  # "not 15th, not 16th, 17th" and "after 10 days, really?" have digits too
    named_house = re.match(rf"(?i)(?:{HOUSE_LABEL})\s*(?:{_NO}\.?)?\s*[:#-]?\s*(?=[a-z]?-?\d)", rest)
    listed = listed or bool(named_house and has_digit and len(rest) < 40)
    looks_like = (has_digit and has_word) or listed
    if expecting == "address" and (has_digit or has_word) and len(rest) >= 2:
        looks_like = True
    if expecting == "pincode" and has_word and len(rest) >= 5 and "?" not in raw:
        looks_like = True
    if not has_digit and _ABOUT_ADDRESS.search(folded):
        looks_like = False
    number = HOUSE_START.match(rest)
    after_number = fold(rest[number.end() :]) if number else folded
    if len(re.findall(r"[^\W\d]{3,}", after_number)) < 2:
        after_number = folded  # "17/12, please" is a date. "8/2, Mint Street" is a house.
    if not has_word and any(extract_when(after_number, date(2024, 1, 1))):
        looks_like = False  # "17th Dec, around 11 am" has digits and commas too
    if (
        not expecting
        and not has_word
        and not named_house
        and "pincode" not in out
        and len(_TALK.findall(folded)) > 1
        and len(re.findall(r"\d+", folded)) < 2
    ):
        looks_like = (
            False  # "Too much cash at home, my father is 72": a comma and a number are not an address
        )
    if looks_like and len(rest) <= 200:
        out["line1"] = _without_lead(LEFT_OVER.sub("", rest))
    return out


def bare_landmark(raw: str) -> str | None:
    """The answer to "which landmark?" when it is only a name, such as "Ganesh temple"."""
    rest = _clean(_drop_schedule(LEAD_INS.sub(" ", tidy(raw))))
    folded = fold(rest)
    personal = re.search(
        r"(?<![a-z])(?:i|i'm|me|my|you|your|we|main|mai|mujhe|mera|aap|kya|naan)(?![a-z])", folded
    )
    if (
        not 3 <= len(rest) <= 60
        or len(rest.split()) > 6
        or "?" in raw
        or personal
        or not re.search(r"[^\W\d]", rest)
    ):
        return None
    return None if NOT_A_PLACE.search(folded) else rest


COMPLAINT = rx(
    "missing", "wrong", "galat", "nahi", "incomplete", "adhura", "bhool", "forgot", "गलत", "नहीं", "अधूरा", "छूट", "தவறு", "இல்லை", "விடுபட்ட",
)  # fmt: skip


def _drop_preamble(text: str) -> str:
    """Skip opening sentences that talk about the address instead of giving it."""
    sentences = re.split(r"(?<=[.।!?])\s+", text.strip())
    while len(sentences) > 1 and not re.search(r"\d", sentences[0]):
        head = fold(sentences[0])
        if ADDRESS_WORDS.search(head) and not COMPLAINT.search(head):
            break
        sentences.pop(0)
    return " ".join(sentences)


_PIN = r"(?<!\d)[1-9]\d{2} ?\d{3}(?!\d)"
_NAY = r"(?:nahi+|nahin|nhi|no+|illa\w*|नहीं|नही|இல்ல\S*)"
_PIN_REPLACED = re.compile(
    rf"(?i){_PIN}(?:[^\d]{{0,40}}?(?:(?<![a-z])(?:sorry|{_NAY}|galat|wrong|actually|i mean|oops|wait|arre|instead|rather|thappu)(?![a-z])|सॉरी|गलत|माफ|தப்பு|ஸாரி|சாரி|மன்னி)[^\d]{{0,40}}?)(?={_PIN})"
)
_PIN_DENIED = re.compile(
    rf"(?i)(?<![a-z])(?:not|instead of)\s+(?:the\s+)?({_PIN})|({_PIN})\s+(?:nahi|nahin|nhi|नहीं|illa\w*|இல்ல\S*|galat|गलत|wrong)"
)


def _settled_pincode(text: str) -> str:
    """ "452001, no sorry 452010": only the one they settle on. With two and no word on which, neither."""
    pins = {p.replace(" ", "") for p in re.findall(_PIN, text)}
    if len(pins) < 2:
        return text
    for pattern in (_PIN_DENIED, _PIN_REPLACED):
        kept = pattern.sub(" ", text)
        left = {p.replace(" ", "") for p in re.findall(_PIN, kept)}
        if len(left) == 1:
            return kept
    return re.sub(_PIN, " ", text)


_COURTESY = re.compile(
    r"(?i)[\s,.;!-]+(?:(?:many\s+)?thanks?(?:\s+(?:you|u|a\s+lot))?|thx|ty|ok(?:ay)?|sir|madam|ji|bhai|bhaiya|bro|anna|pls|plz|please|dhanya?v?w?aa?d|shukriya|nandri|धन्यवाद|शुक्रिया|जी|नमस्ते|நன்றி)[\s,.;!]*$"
)


def _clean(value: str) -> str:
    while (short := _COURTESY.sub("", value)) != value:
        value = short
    value = re.sub(r"\s*,(?:\s*,)+", ",", value)
    value = re.sub(r"\s+", " ", value).strip(" ,.;:-।!")
    return re.sub(
        r"(?i)^(?:and|aur|is|hai|it is|yes|haan|no|है|और)\s+|\s+(?:and|aur|hai|है|है।|please)$", "", value
    ).strip(" ,.;:-।")


# Intents ---------------------------------------------------------------------------------------

MSG = r"(?:messag\w*|msg\w*|text\w*|sms|whatsapp\w*|contact\w*|notif\w*|spam\w*)"
_OPENER = r"(?:yes|yeah|ok|okay|no|hey|hi|hello|please|pls|plz|just|i said|i told you to|sir|madam|haan|nahi|bas|bhai|arre|are)"
STOP_WHOLE = re.compile(
    # A short list of what may follow. "Stop asking and just deliver" is not a STOP, and STOP is for good.
    rf"^\W*(?:{_OPENER}\W+)*(?:sto+p+|unsubscribe|optout|opt out|opt-out)(?![a-z])(?=\s*(?:$|[^\w\s]|(?:sto+p+|now|immediately|please|pls|plz|sir|madam|bhai|yaar|karo|kar do|kijiye|sending(?=\W*$)|bhej\w*|all this|me|pannunga|pannu|all communication)(?![a-z])|(?:the |these |all |your |any )*(?:{MSG})|(?:it|this|all|everything|these)\W*$))"
    r"|^\W*(?:s\W+t\W+o\W+p|st\W?op|sto\W?p|st0p|stp|sotp|stpo|tsop|sop|dnd|quit|🛑+)\W*$"
    r"|^\W*(?:this|it)\s+is\s+(?:a\s+|pure\s+)?(?:harassment|spam|harassing)\W+(?:please\s+)?sto+p\W*$"
    r"|^\W*(?:स्टॉप|स्टाप|ஸ்டாப்|நிறுத்து\S*|बंद करो|band karo)(?:\s+(?:now|please|करो|karo|ye|yeh|यह|ये|sab|सब))*\W*$"
    # Only plain words before it: "near Shivaji Nagar stop" is a landmark, and STOP is for good.
    rf"|^\W*(?:(?:{_OPENER}|now|you|u|to|i|we|want|asked|told|said|must|should|have|need|would like|it|this|these|all|everything|messages|msgs|do|and|really)\W+){{0,7}}sto+p+\W*$"
)
OPT_OUT = rx(
    r"(?:आज\s+के\s+बाद|आइंदा|आगे\s+से|aaj\s+ke\s+ba+d|a+inda|aage\s+se)\s+(?:\S+\s+){0,3}?(?:तंग|परेशान|डिस्टर्ब|tang|pareshan|paresan|disturb)\s+(?:मत|ना|न|नहीं|mat|mt|na|nahi)(?:\s+(?:कर\S*|kar\w*|kr\w*))?",
    r"(?:मैसेज|मेसेज|संदेश|message|msg)\s+(?:हमेशा\s+के\s+लिए|hamesha\s+ke\s+li\w*|permanently)\s+(?:बंद|band|stop)", r"(?:हमेशा\s+के\s+लिए|hamesha\s+ke\s+li\w*)\s+(?:बंद|band)\s+(?:कर|kar)\S*",
    r"(?:mujhe|mera\s+naam|mera\s+number|me|my\s+(?:name|number))\s+(?:\S+\s+){0,2}?list\s+(?:se|la\s+irundhu)\s+(?:hata|nikal|remove)\w*", r"लिस्ट\s+से\s+(?:हटा|निकाल)\S*", r"(?:remove|take)\s+me\s+(?:from|off)\s+(?:your|the|this)\s+list",
    r"(?:ऐसे|ये|यह|इस\s+तरह\s+के|कोई|aise|ye|yeh|koi)\s+(?:मैसेज|मेसेज|संदेश|message|msg)\s+(?:\S+\s+)?(?:आइंदा|कभी|दोबारा|aainda|ainda|kabhi|dobara)\s+(?:\S+\s+)?(?:नहीं|मत|न|nahi|nahin|nhi|mat)\s+(?:चाहिए|चाहिये|भेज\S*|chahiye|bhej\w*)",
    r"(?:मैसेज|मेसेज|संदेश|message|msg)\s+(?:भेजना|करना|bhejna|karna)\s+(?:(?:ही|अब|hi|ab)\s+)*(?:बंद|band)\s+(?:कर|kar|kij)\S*",
    # "Take my number off". Not "hata ke naya number daalo", which changes it
    r"(?:mera|mere|hamara|my|phone|mobile|is|yeh|ye)\s+(?:phone\s+|mobile\s+)?(?:number|no|nambar)\s+(?:\S+\s+){0,2}?(?:hata|hatao|hataiye|delete|remove|nikal|nikaal)\w*(?:\s+(?:do|dijiye|dijie|dena|karo|kar\s+do|kijiye))?(?!\s+(?:aur|ke|kar|naya|new|dusra))",
    r"नंबर\s+(?:\S+\s+){0,2}?(?:हटा|हटाओ|हटाइए|डिलीट|निकाल)\S*(?:\s+(?:दो|दीजिए|देना|करो|कर\s+दो))?(?!\s+(?:और|के|कर|नया|दूसरा))",
    r"mat\s+(?:bhej\w*|kar\w*)\s+(?:mujhe\s+)?(?:message|msg|sms|massage)\w*(?:\s+ab)?", r"मत\s+(?:भेज\S*|कर\S*)\s+(?:मुझे\s+)?(?:मैसेज|मेसेज|संदेश)",
    r"(?:aage|aaj|ab)\s+se\s+(?:\S+\s+){0,5}(?:message|msg|sms|massage|call)\w*\s+(?:na|nahi|mat)\s+(?:aa\w*|bhej\w*|kar\w*)", r"(?:आगे|आज|अब)\s+से\s+(?:\S+\s+){0,5}(?:मैसेज|मेसेज|संदेश|कॉल|फोन)\s+(?:न|ना|नहीं|मत)\s+(?:आ\S*|भेज\S*|कर\S*)",
    r"(?:இனி|இனிமே|இனிமேல்|ini|inime|inimel)\s+(?:\S+\s+){0,2}?(?:அனுப்ப\s*(?:வேண்டாம்|வேணாம்|ாதீ\S*)|அனுப்பாதீ\S*|anuppa?\s*(?:vendam|venam)|anupp?ath?ee?nga)",
    r"(?:நம்பர்?|நம்பரை?|நம்பர)\s+(?:\S+\s+){0,2}?(?:எடுத்துடுங்க|எடுத்திடுங்க|எடுத்துருங்க|எடுத்து\s+விடுங்க|நீக்கு\S*|நீக்கிடுங்க|டெலிட்\s+பண்ணு\S*)",
    r"(?:do not|don't|dont|never)\s+(?:ever\s+)?(?:want\s+to\s+)?hear\s+from\s+(?:you|this\s+(?:number|company)|anyone)(?:\s+(?:guys|people|again|anymore|any\s+more|ever))+",
    r"(?:मेरा\s+)?(?:नंबर|नम्बर)\s+(?:\S+\s+){0,3}?(?:लिस्ट|सूची|सिस्टम|रिकॉर्ड)\s+(?:से\s+)?(?:निकाल|हटा|डिलीट|मिटा)\S*", r"(?:mera\s+)?(?:number|no)\s+(?:\w+\s+){0,3}?(?:list|system|record)\s+(?:se\s+)?(?:nikal|nikaal|hata|delete|mita)\w*",
    r"(?<!बस )(?<!डिलीवरी )(?:स्टॉप|स्टाप)\s+(?:करो|करें|कीजिए|कर\s+(?:दो|दीजिए))(?=\s*(?:$|[^\w\s])|\s+(?:ये|यह|सब|सारे|मैसेज|मेसेज|संदेश))",
    r"(?<!பஸ் )(?<!டெலிவரி )(?<!டெலிவரிய )ஸ்டாப்\s+பண்ண?\S*(?=\s*(?:$|[^\w\s])|\s+(?:இந்த|எல்லா|மெசேஜ்|செய்தி))",
    rf"(?<!you )(?<!u )stop\s+(?:the\s+|these\s+|sending\s+|all\s+|me\s+|this\s+|your\s+|delivery\s+)*(?:{MSG}|send\w*(?![a-z])(?!\s+(?:the|it|him|this|that|same|wrong)(?![a-z]))|bhej\w*|bother\w*|disturb\w*|harass\w*|annoy\w*|calling(?!\s+(?:my|the|at|on|to)(?![a-z])))",
    rf"(?:do not|don't|dont)\s+want\s+(?:(?:any|more|your|these|such|further|to|get|receive|be)\s+)*{MSG}(?:\s+me)?",
    r"(?:do not|don't|dont|never|no more)\s+(?:(?:call|disturb|bother|or|and|send|me|us|any|more|these|further|future|such|other|your|again|ever)\s+)*(?:messag(?:e|es|ing)|msgs?|text|texts|sms|(?<!never )whatsapp|contact)(?!\s+(?:you|my|on(?!\s+(?:this|my)\s+(?:number|phone|mobile|no))|the|at|him|her)(?![a-z]))(?:\s+me)?",
    r"(?:enough|too many)\s+(?:messag\w*|msgs?|pings|texts)(?=\W|$)", r"(?:cease|refrain\s+from|halt)\s+(?:all\s+|any\s+)?(?:messag|contact|text|send)\w*(?:\s+me)?", r"block\s+my\s+number", r"(?:sms|msg|message)\s+(?:bnd|band)\s+krdo",
    r"quit\s+(?:messaging|texting|calling|contacting)\w*(?:\s+me)?", "leave me alone", r"(?:do not|don't|dont|stop)\s+(?:disturb|bother)\w*(?!\s+(?!me|us|again|any)\w)(?:\s+(?:me|us))?",
    "unsubscribe", "अनसब्सक्राइब", "अनसबस्क्राइब", "அன்சப்ஸ்கிரைப்", "opt out", "opt me out", rf"cancel\s+(?:the\s+|these\s+|your\s+|all\s+)*{MSG}(?=\W*$)", r"thond?h?arav\w*\s+(?:pann?a+[dt]h?[ei]+\w*|seyy?a+[dt]h?[ei]+\w*)", r"(?:remove|delete|take)\s+(?:me|my number|my name)(?:\s+off)?(?=\s*(?:$|[.!,;]|please|pls|now|(?:from\s+)?(?:your|this|the)\s+(?:list|system|database|record\w*|contact\w*|messag\w*|sms)))",
    r"(?<!are )(?<!sent )(?<!got )(?<!is )(?<![a-z])no(?:\s+more)?\s+(?:messages|msgs|notifications|texts|sms)(?=\s*(?:$|[^\w\s]|please|pls|any\s?more|again|from\s+(?:you|now)))", r"(?:do not|don't|dont)\s+(?:ever\s+)?(?:ping|message|msg|text)(?!\s+(?:my|him|her|on|to|at)(?![a-z]))(?:\s+me)?", r"not\s+interested\s+in\s+(?:your\s+|these\s+|any\s+)?messag\w*",
    rf"{MSG}\s+(?:bhejna\s+|karna\s+|krna\s+)?(?:bnd|band|bandh)\s+(?:karo|kro|kare|kar do|kr do|kijiye)", rf"{MSG}\s+(?:bhejna|karna|krna)\s+(?:chhod|chod)\w*", r"(?:मैसेज|मेसेज|एसएमएस|संदेश)\s+(?:भेजना\s+|करना\s+)?(?:बंद\s+कर\S*|ना\s+(?:करें|करो|भेजें|भेजो))",
    r"(?:மெசேஜ|செய்தி|எஸ்எம்எஸ்)\S*\s+(?:\S+\s+)?அனுப்ப?\S*\s+நிறுத்\S*", r"(?:மெசேஜ|செய்தி|எஸ்எம்எஸ்)\S*\s+நிறுத்\S*", r"தொந்தரவு\s+(?:பண்ணாதீ|செய்யாதீ)\S*",
    rf"{MSG}\s+(?:bhejna\s+|karna\s+)?(?:mat|mt)(?!\s+(?:bh[ou]+l|dekh))(?:\s+(?:karo|kro|kare|karna|bhejo|bhejna|kar do|kijiye))?", rf"{MSG}\s+(?:panna|pana|anuppa|anupa)\s+(?:vendam|vendaam|venam|venaam)", rf"{MSG}\s+(?:pann?a+[dt]h?[ei]+n?ga\w*|anupp?a+[dt]h?[aei]+(?:n?ga\w*)?)", r"மெசேஜ்?\S*\s+(?:பண்ணாதீ\S*|பண்ண\s*(?:வேண்டாம்|வேணாம்))",
    rf"{MSG}\s+(?:bhejna\s+)?na\s+(?:karo|kare|bhejo|bheje|kijiye)(?!\s+to(?![a-z]))",
    rf"(?:bnd|band|bandh)\s+(?:karo|kro|kare|kar\s*do|kr\s*do|kijiye)\s+(?:(?:ye|yeh|apne|apna|sab|yaar|bhai|aise)\s+)*{MSG}", r"(?:bnd|band|bandh)\s+(?:karo|kro|kar\s*do|kr\s*do)\s+(?:(?:yaar|bhai|ab)\s+)*(?:ye|yeh)\s+sab", r"बंद\s+(?:करो|करें|कीजिए|कर\s+दो|कर\s+दीजिए)\s+(?:(?:ये|यह|अपने|सब|यार|भाई)\s+)*(?:मैसेज|मेसेज|संदेश|सब)",
    r"bhejna\s+(?:band|bandh)(?!\s+ky)", rf"{MSG}\s+(?:nahi|nahin|nhi)\s+chahiye", r"stop\s+karo(?=\W*$)", r"(?:ye|yeh)\s+sab\s+band(?!\s+hai)",
    r"(?:मैसेज|संदेश|मेसेज)\s+(?:भेजना\s+|करना\s+)?मत(?!\s+भूल)(?:\s+(?:करो|करें|कीजिए|भेजो|भेजें|भेजिए))?",
    r"(?:मैसेज|संदेश|मेसेज)\s+(?:न\s+(?:करें|करो|भेजें|भेजो|भेजिए)|नहीं\s+चाहिए)", "भेजना बंद", r"(?:ये|यह)\s+सब\s+बंद(?!\s+है)",
    r"(?:மெசேஜ்|செய்தி|மெசேஜ|குறுஞ்செய்தி)\S*\s+(?:அனுப்ப\s*(?:வேண்டாம்|வேணாம்)|அனுப்பாதீ\S*|அனுப்பாதே|வேண்டாம்|வேணாம்|அனுப்புவதை நிறுத்து\S*)",
    # "Stop" as a sentence of its own at the end, after they have said something else.
    r"(?<=[.!?]\s)sto+p\W*$", r"(?:மெசேஜ்?|செய்தி|எஸ்எம்எஸ்)\S*\s+(?:\S+\s+){0,4}?அனுப்ப\S*\s+(?:வேண்டாம்|வேணாம்)",
    r"message\s+(?:anuppatheenga|anuppadheenga|anuppaatheenga|vendam|venam)",
)  # fmt: skip
ABUSE = rx(
    "idiots?", "useless", "stupid", "go to hell", "worst", "bloody", "nonsense", "shut up", "fools?", "bastards?", "morons?",
    r"f+u+c+k\w*", "shit", "bullshit", "scammers?", r"wast\w+ my time", "pathetic", "rubbish",
    "pagal", "bekaar", "bekar", r"dimaa?g\s+(?:mat|na)\s+kha\w*", r"baar\s+baar\s+(?:message|msg|call)\w*", "bakwas", "bakwaas", "gadhe",
    "chutiy\\w*", "madarchod\\w*", "madarchut\\w*", "bhe?nchod\\w*", "behenchod\\w*", "मादरचोद", "भेनचोद", "बहनचोद", "harami", "kutte", "kamine", "pareshan mat", "pareshaan mat", "saale",
    "chor", "bewakoof", "bewkuf", "bhaad mein ja\\w*", "chor ho", "चोर", "साले", "बेवकूफ", "बेवकूफ़", r"भाड़\s+में\s+जा\S*", "घटिया", "நாயே", "போடா", "திருடன", "திருட்டு",
    "बेकार", "परेशान मत", "पागल", "दिमाग मत", "बकवास", "गधे", "कमीने", "हरामी", "कुत्ते", "मूर्ख", "बार बार मैसेज",
    "பயனற்ற", "தொல்லை", "முட்டாள்", "பைத்திய", "கேவலம", "மோசமான", "loosu", "thollai",
)  # fmt: skip
WRONG_PERSON = rx(  # whoever reads this is not our customer
    r"(?:wrong|rong|incorrect)\s+(?:number|no|nambar|person|guy|man|lady|party)", r"(?:galat|galath)\s+(?:number|nambar|no|aadmi|insaan|insan|vyakti)",
    r"(?:don'?t|do\s+not)\s+know\s+(?:any|this|who)\s+(?:\S+\s+)?(?:person|man|is|by)", r"(?:no\s*(?:one|body)|koi)\s+(?:\S+\s+){0,2}(?:by\s+th(?:is|at)\s+name|is\s+naam\s+ka)", r"is\s+naam\s+ka\s+(?:koi|yahan)(?:\s+\S+){0,2}\s+(?:nahi|nahin|nhi)",
    r"(?:गलत|रॉन्ग|राँग|रॉंग)\s+(?:नंबर|नम्बर|आदमी|व्यक्ति)", r"इस\s+नाम\s+का\s+(?:कोई|यहां)(?:\s+\S+){0,2}\s+नहीं",
    r"(?:தப்பான|தப்பு|தவறான|ராங்|ராங்கு)\s*(?:நம்பர்|நம்பருக்கு|எண்|ஆள்)\S*", r"(?:thappana|thappu|rong|raang)\s+(?:number|nambar)\w*", r"(?:இந்த|அந்த)\s+(?:பேர்ல|பேருல|பெயரில்)\s+(?:யாரும்|யாரு)\s+இல்ல\S*",
)  # fmt: skip
_GOODS = r"(?:parcel|package|order|item|courier|delivery|saaman|saman|samaan|it|पार्सल|ऑर्डर|सामान|डिलीवरी|பார்சல்|ஆர்டர்|டெலிவரி)"
RECEIVED = rx(  # "It is already here"
    rf"(?:already|have)\s+(?:received|got|collected)\s+(?:(?:the|this|my|that)\s+)?{_GOODS}", rf"{_GOODS}\s+(?:is\s+|was\s+|has\s+been\s+|has\s+)?(?:already\s+)?(?:been\s+)?(?:delivered|received|arrived)\s+(?:already|yesterday|today|to\s+me|by\s+me)",
    rf"{_GOODS}\s+(?:is\s+|was\s+|has\s+been\s+|has\s+)?already\s+(?:been\s+)?(?:delivered|received|arrived|come|came)",
    rf"{_GOODS}\s+(?:(?:to|toh|tho|kal|aaj|already|mujhe|hi|humein|hume)\s+){{0,3}}(?:mil|aa|pahunch|pahuch)\s+(?:gaya|gayi|gya|chuka|chuki|chuka\s+hai)", rf"{_GOODS}\s+(?:(?:तो|कल|आज|मुझे|ही|हमें|पहले)\s+){{0,3}}(?:मिल|आ|पहुंच)\s+(?:गया|गई|चुका|चुकी)",
    rf"{_GOODS}\s+(?:(?:நேத்தே|நேத்து|ஏற்கனவே|எனக்கு|already)\s+){{0,2}}(?:வந்துருச்சு|வந்திருச்சு|வந்துடுச்சு|வந்திடுச்சு|வந்தாச்சு|கிடைச்சுருச்சு|கிடைச்சிருச்சு|கிடைச்சுடுச்சு|கிடைத்துவிட்டது|வந்துவிட்டது)", rf"{_GOODS}\s+(?:already\s+|nethe\s+|nethu\s+)?(?:vandhuruchu|vanthuruchu|vandhudu?chu|vanthachu|vandhachu|kedachuruchu|kidaichiruchu)",
)  # fmt: skip
PAY_AT_DOOR = rx(
    r"(?:card|qr|upi|gpay|g\s*pay|google\s*pay|phonepe|phone\s*pe|paytm|scan\w*|swipe|online)\s+(?:\S+\s+){0,5}?(?:at\s+(?:the\s+|my\s+)?(?:door|doorstep|time\s+of\s+delivery)|on\s+delivery|to\s+(?:the\s+)?(?:courier|delivery\s*(?:boy|guy|man|person)))",
    r"(?:courier|delivery\s*(?:boy|guy|man|person)|rider|he|they)\s+(?:\S+\s+){0,3}?(?:take|accept|have|carry|carries|bring)\w*\s+(?:\S+\s+){0,2}?(?:card|qr|upi|gpay|phonepe|paytm|swipe|scanner)",
)  # fmt: skip
PAY_LINK = rx(r"(?:payment\s+|pay\s+|the\s+)?link", "लिंक", "லிங்க்\\S*")
PROMISE = rx(
    r"(?:make|keep|do|give|provide)\s+(?:me\s+)?(?:the\s+|this\s+|my\s+)?(?:delivery|shipping|it)\s+(?:for\s+|to\s+be\s+)?free", r"(?:delivery|shipping)\s+(?:to\s+)?free\s+(?:me\s+|mein\s+)?(?:kar|do|kara|rakh)\w*", r"डिलीवरी\s+फ्री\s+(?:में\s+)?(?:कर|दे)\S*",
    "discounts?", r"\d+\s*%", r"\d+\s*percent", "refunds?", "cashback", "coupons?", "offer", "free delivery", r"for\s+free", r"free\s+(?:of\s+cost|me\s+do|mein\s+do|gift)", "compensation", "compensate",
    "chhoot", "chhut", "choot", "muft", "sasta", "kam karo", "paise wapas", "paisa wapas", "paise kam",
    "छूट", "डिस्काउंट", "रिफंड", "मुआवजा", "मुफ्त", "पैसे वापस", "पैसा वापस", "कैशबैक", "தள்ளுபடி", "ரீஃபண்ட்", "பணத்தை திருப்பி", "இலவச", "கேஷ்பேக்",
)  # fmt: skip
_NO_OFFER = re.compile(
    r"(?<![a-z])(?:not|no|cannot|can'?t|won'?t|never|nahi|nahin|nhi|don'?t|unable|without|illa|illai|mudiyadhu|mudiyathu)(?![a-z])|नहीं|இல்ல|முடியாது|இயலாது"
)
_MONEY_OFF = re.compile(
    r"(?:rs\.?|₹|inr|rupees)\s*\d+\s*(?:off|back|less)|\d+\s*(?:rs|rupees|/-)?\s*(?:off|cashback)(?![a-z])|no (?:delivery )?charge"
)


def offers_money(text: str) -> bool:
    """Does a sentence written by our own staff promise a discount, a refund or free delivery? "We cannot" is fine."""
    for part in re.split(r"[.!?;।\n]|(?<![a-z])but(?![a-z])", fold(text).replace("offer", " ")):
        if _MONEY_OFF.search(part) or (PROMISE.search(part) and not _NO_OFFER.search(part)):
            return True
    return False


NOT_ORDERED = rx(
    r"(?:not|don't|dont)\s+(?:even\s+)?(?:recall|remember)\s+(?:ever\s+)?(?:placing|ordering|buying|booking)(?:\s+(?:any|this|such|an?|it))*(?:\s+order)?",
    r"(?:किसी\s*ने|हमने|मैंने)\s+(?:\S+\s+){0,3}?(?:भी\s+)?(?:नहीं\s+मंग\S+|मंग\S+\s+(?:ही\s+)?नहीं)", r"(?:kisi\s*ne|humne|maine)\s+(?:\w+\s+){0,3}?(?:(?:nahi|nahin|nhi)\s+mang[aw]\w*|mang[aw]\w*\s+(?:hi\s+)?(?:nahi|nahin|nhi))",
    r"(?:யாரும்|யாருமே|இருவரும்|இருவருமே|ரெண்டு\s+பேரும்|ரெண்டு\s+பேருமே|நாங்க|நாங்கள்)\s+(?:\S+\s+)?(?:செய்ய|பண்ண|போட)(?:வில்லை|வே\s*இல்ல|ல)",
    r"(?:never|did not|didn't|didnt|haven't|havent|not)\s+(?:order\w*|place\w*|book\w*|buy|bought|purchase\w*)(?:\s+(?:this|it|any\s?thing|any order))?",
    r"(?:not|isn't|isnt)\s+my\s+(?:order|parcel|package)", "wrong person", r"(?:nobody|no one|none of us)\s+(?:\w+\s+){0,4}order\w*", r"kisi\s*ne\s+(?:bhi\s+)?(?:order\s+)?(?:nahi|nahin|nhi)\s+(?:kiya|mangaya|mangwaya)", r"किसी\s*ने\s+(?:भी\s+)?(?:ऑर्डर\s+)?नहीं\s+(?:किया|मंगाया|मंगवाया)", r"யாரும்\s+(?:\S+\s+)?ஆர்டர்\s+(?:பண்ண|செய்ய)(?:ல|வில்லை)",
    r"order\s+(?:hi\s+|toh\s+)?(?:nahi|nahin|nhi)\s+(?:kiya|ki|kia|diya|kara)", r"(?:nahi|nhi)\s+(?:mangaya|mangwaya|manga)", r"(?:mangaya|mangwaya|manga)\s+(?:hi\s+|toh\s+)?(?:nahi|nahin|nhi)",
    r"mera\s+(?:order\s+|parcel\s+)?(?:nahi|nahin|nhi)\s+(?:hai|h|tha)", "mera order nahi", r"(?:मंगाया|मंगवाया|मँगाया|मँगवाया)\s+(?:ही\s+|तो\s+)?नहीं", r"मेरा\s+(?:ऑर्डर\s+|पार्सल\s+)?(?:है\s+ही\s+)?नहीं(?:\s+है)?(?!\s+(?:आया|मिला|पहुंचा))",
    r"(?:என்|என்னோட|என்னுடைய)\s+(?:ஆர்டர்|பார்சல்)\s+(?:இல்ல|கிடையாது)", r"(?:என்னுடையது|என்னோடது|என்னது)\s+(?:இல்ல|கிடையாது)", r"ஆர்டர்\s+(?:பண்ணவே|செய்யவே)\s+இல்ல",
    r"(?:ऑर्डर|आर्डर)\s+(?:ही\s+)?नहीं\s+(?:किया|दिया|की)", r"नहीं\s+(?:मंगाया|मंगवाया)",
    r"ஆர்டர்\s+(?:செய்யவில்லை|செய்யல|பண்ணவில்லை|பண்ணல)", "order pannala", "order pannalai",
)  # fmt: skip
REFUSE = rx(
    r"not\s+(?:taking|accepting|buying|keeping)\s+(?:it|this|that|the\s+(?:parcel|order))(?:\s+(?:one|order|parcel))?",
    "cancel\\w*", r"(?:do not|don't|dont|no longer)\s+(?:want|need)(?:\s+(?:it|this|the|anymore|any more))*", r"return\s+(?:it|this|the|order|parcel|to)\w*",
    "return", r"தேவை\s?யில்ல", r"தேவை\s+இல்ல", r"தேவைப்படல", r"send\s+(?:it\s+|(?:this|that)\s+(?:one\s+|parcel\s+|order\s+)?)?back", r"(?:lauta|laut[ae])\s+hi\s+(?:do|dijiye)", r"लौटा\s+ही\s+(?:दो|दीजिए)", r"(?:dnt|dun|donot)\s+(?:want|need)(?:\s+it)?", r"not\s+(?:going\s+to\s+)?accept\w*(?:\s+it)?", r"(?:nai|नही|नहि)\s+(?:chahiye|चाहिए|चाहिये)", r"za?ru+rat\s+(?:nahi|nhi)", r"(?:enn?aa?kk?u|enaku)\s+venda", "send it back", r"take\s+(?:it|this)\s+back", r"(?:changed|change)\s+my\s+mind", r"no\s+longer\s+(?:require|want|need)\w*", "lauta (?:do|dijiye|dena)", r"लौटा\s+(?:दो|दीजिए|देना)", "वापिस", r"(?:nahi|nhi)\s+l(?:oo|u)ng[ai]", "வேண்டாங்க", r"திருப்பி\s+அனுப்பி\S*", r"(?:ரிட்டர்ன்|ரிட்டன்)\s+(?:பண்ண|செய்|எடுத்து|எடு)\S*", r"வாங்க\s*மாட்டேன்", "not interested", "refuse", "not needed", "rto",
    r"(?:nahi|nahin|nhi)\s+cha+h?i?ye", r"(?:nahi|nahin|nhi)\s+chahie", r"(?:nahi|nhi)\s+(?:lena|lunga|lungi)", "canc[ae]l\\w*", "cancle\\w*", "vapas", "vapis", "vendaam", "venaam", "வேணாம்", r"नहीं\s+चाहिये", "wapas", "wapis", "waapas", "zaroorat nahi", "mat bhejo", "mat lao",
    r"नहीं\s+(?:चाहिए|लेना|लूंगा|लूंगी)", "वापस", "रद्द", "कैंसल", "कैंसिल", "जरूरत नहीं",
    r"(?:இனி|எனக்கு|இது|பார்சல்|ஆர்டர்)\s+வேண்டாம்", "வேண்டாம்", "திருப்பி அனுப்பு", "ரத்து", "கேன்சல்", "vendam", "venam",
)  # fmt: skip
# "Don't cancel", "wapas mat karo": the customer is keeping the parcel. Checked before REFUSE.
KEEP = rx(
    r"(?:கேன்சல்|ரிட்டர்ன்|ரத்து)\S*\s+(?:\S+\s+)?(?:பண்ணாதீ|பண்ணிடாதீ|செய்யாதீ|பண்ண\s*வேண்டாம்|பண்ண\s*வேணாம்)\S*", r"(?:எப்ப|எப்போ|யார்)\s+வேணாம்னு\s+சொன்ன\S*",
    r"(?:kab|maine\s+kab)\s+(?:mana|cancel|refuse)\s+(?:kiya|bola)", r"(?:कब)\s+(?:मना|कैंसल)\s+(?:किया|बोला)",
    r"(?:refuse|reject|undo|reverse|avoid)\s+(?:the\s+|this\s+|my\s+)?(?:return|rto|cancel\w*)", r"(?:refuse|cancel|return|wapas|wapis|vapas|vapis)\s+(?:na|mat|mt)\s+(?:karo|kro|kijiye|bhejo|karna)", r"(?:na|mat|mt)\s+(?:bhejo|karo)\s+(?:wapas|vapas|wapis|return)", r"(?:don't|dont|do not)\s+you\s+dare\s+\w+", r"reconsider\s+(?:the\s+|this\s+)?(?:cancel\w*|return)?",
    r"send\s+it\s+back\s+to\s+(?:me|my|us)(?:\s+\w+)?",
    r"cancel\w*\s+(?:vendam|vendaam|venam|venaam|வேண்டாம்|வேணாம்)", r"(?:mark|do)\s+(?:it\s+)?(?:as\s+)?(?:rto|return)",
    r"(?:cancel|stop|undo|hold|pause|no|not?\s+need(?:ed)?|do not do|don't do|dont do|don't want|dont want|do not want)\s+(?:the\s+|this\s+|that\s+|my\s+|any\s+|a\s+|to\s+)*(?:return|rto|cancel\w*)(?:\s+(?:it|needed|required|please|now))*",
    r"(?:return|rto|cancel\w*)\s+(?:is\s+)?(?:not\s+(?:needed|required|wanted)|rok\s*(?:do|lo|dijiye|na)?|cancel\s+(?:kar\w*|kr\w*|do|pannunga|please))(?:\s+(?:do|dijiye))?",
    r"(?:cancel|return|wapas|wapis|vapas|rto)\s+(?:mt|matt)(?:\s+(?:karo|kro|karna|krna|kijiye|bhejo))?",
    r"(?:cancel|return)\s+(?:pann?a+[dt]h?[ei]+n?ga\w*|panna\s+(?:venam|venaam|vendaam))", r"(?:thiru?ppi|thirupi|thiruppi)\s+anupp?a\w*\s+(?:vendam|vendaam|venam|venaam)",
    r"(?:i'll|i will|we'll|we will|i can|let me)\s+(?:take|keep|accept|receive|collect)(?:\s+(?:it|the parcel|this|the order))?", r"(?:bring|send|deliver)\s+(?:it|the parcel)(?!\s+back)",
    r"(?:haan|ha|ok|theek hai|thik hai)\s+(?:to\s+)?(?:bhejo|bhej do|le aao|le ao|de jao|de do)", r"(?:le|rakh)\s+(?:lenge|lunga|lungi|loonga|loongi|leta|leti)(?:\s+(?:hoon|hu))?", r"(?:le|rakh)\s+(?:लूंगा)", r"(?:ले|रख)\s+(?:लूंगा|लूंगी|लेंगे)", r"ले\s+(?:आओ|आइए|आना)", r"(?:vangi\w*|vaangi\w*)", r"வாங்கி\S*", r"கொண்டு\s+வா\S*",
    r"(?:do not|don't|dont|did not|didn't|didnt|never|not|no need to)\s+(?:(?:want|wish|have|need|going|planning)\s+)?(?:to\s+)?(?:please\s+|ever\s+)?(?:cancel\w*|return\w*|refus\w*|send it back|take it back|reject\w*)(?:\s+(?:it|this|my|the|order|parcel|delivery))*",
    r"(?:cancel|return|wapas|wapis|waapas|rto)\s+(?:bhejo\s+|bhejna\s+|bhej\s+|kar\s+|karo\s+|karna\s+)?(?:mat|nahi|nahin|nhi|na)(?:\s+(?:karo|karna|karna hai|kare|karein|bhejo|bhejna|kijiye|kariye))?",
    r"(?:mat|na)\s+(?:cancel|return|wapas|wapis)(?:\s+\w+)?",
    r"(?:मत|न)\s+(?:कैंसिल|कैंसल|रद्द|वापस|रिटर्न)(?:\s+(?:करो|करें|कीजिए|भेजो|भेजें|भेजिए))?",
    r"(?:कैंसिल|कैंसल|रद्द|वापस|रिटर्न)\s+(?:भेजो\s+|भेजना\s+|कर\s+|करना\s+)?(?:मत|नहीं|न)(?:\s+(?:करो|करें|करना|कीजिए|भेजो|भेजें))?",
    r"(?:திருப்பி அனுப்ப|ரத்து|கேன்சல்|வாபஸ்|ரிட்டர்ன்)\S*\s+(?:(?:செய்ய|பண்ண|அனுப்ப)\S*\s+)?(?:வேண்டாம்|வேணாம்|கூடாது)",
    r"(?:திருப்பி அனுப்பாதீ|(?:ரத்து|கேன்சல்|ரிட்டர்ன்)\s+(?:செய்யாதீ|பண்ணாதீ))\S*", r"(?:cancel|return)\s+(?:panna\s+vendam|pannaatheenga|pannatheenga|pannadheenga|seyya vendam)",
)  # fmt: skip
# "Return" and "wapas" that are not about this parcel going back.
OTHER_RETURN = rx(
    # "no need to send it back", "I did not refuse", "is my order cancelled?", "I did not want it earlier", "no bag please"
    r"(?:wapas|wapis|return|cancel)\s+(?:\w+\s+)?(?:ki\s+)?(?:zaru+rat|zaroorat|jaru+rat|jaroorat)\s+(?:nahi|nahin|nhi)(?:\s+hai)?", r"(?:वापस|रद्द)\s+(?:\S+\s+)?(?:की\s+)?(?:ज़रूरत|जरूरत|ज़रुरत)\s+नहीं(?:\s+है)?",
    r"(?:refuse|cancel|return|mana)\s+(?:toh?\s+)?(?:nahi|nahin|nhi)\s+(?:kiya|ki|kari|hua|hui)(?:\s+(?:hai|tha|na))?", r"(?:bola|kaha|likha|likh\s+diya)\s+(?:ki\s+)?(?:refuse|cancel|return)\s+(?:kiya|hua)",
    r"(?:nahi|nahin|nhi)\s+chahiye\s+tha", r"नहीं\s+(?:चाहिए|चाहिये)\s+था", r"(?:வேண்டாம்|வேணாம்)\S*\s+சொல்ல(?:ல|வில்லை)\S*",
    r"(?:return|cancel)\s+pann\w*(?:th|dh|d)[ie]e?nga", r"(?:is|was|has)\s+(?:my|the|this|it)\s+(?:(?:order|parcel|delivery)\s+)?(?:been\s+)?(?:cancell?ed|returned|refused)", r"(?:ரத்து|கேன்சல்|ரிட்டர்ன்)\s*ஆ\S+",
    r"(?:charge|bill|bag|kharab|discount|offer|receipt)\s+(?:nahi|nahin|nhi)\s+cha+hi?ye",
    r"(?:will|can|could|does|is|did)\s+(?:he|she|they|(?:the\s+|your\s+)?(?:delivery\s+)?(?:boy|guy|rider|man|person|courier|agent))\s+(?:be\s+)?return(?:ing)?(?!\s+(?:it|the|this|that|my))",
    r"return(?:ing)?\s+(?:my\s+|the\s+)?(?:money|cash|paisa|paise)",
    r"return\s+(?:my\s+)?(?:call|gift)\w*", r"(?:wapas|wapis|vapas)\s+(?:call|phone)(?:\s+kar\w*)?", r"(?:cancel|return)\s+(?:ho\s+gaya|kar\s+diya|kiya|hua)(?:\s+\w+){0,2}", r"in\s+time", r"(?:राइडर|कूरियर)\s+को\s+वापस\s+\S+", r"(?:cancel\w*)\s+in\s+time",
    r"(?:got|was|been|marked|mark|status|shows?|showing)\s+(?:it\s+)?(?:as\s+)?(?:cancel\w*|return\w*|rto|refused)(?:\s+by\s+mistake)?", r"(?:goes|going|gone)\s+(?:to\s+)?(?:return|rto)", r"rider\s+refused\s+\w+", r"not\s+interested\s+in\s+wait\w*",
    r"return\s+(?:free|the\s+(?:rider|call))\w*", r"if\s+.{0,40}\b(?:return|cancel)\w*", r"(?:wapas|वापस)\s+(?:se\s+)?(?:bhejo|भेजो|delivery|deliver)(?:\s+(?:mera|मेरा)\s+\S+|\s+kar\w*)", r"(?:mujhe|मुझे)\s+(?:wapas|वापस)\s+\S+", r"wapas\s+se\s+\w+", r"(?:wapas|वापस)\s+(?:le\s+ga\w+|chala\s+ga\w+|चला\s+ग\S+|ले\s+ग\S+)",
    r"(?:aaj|abhi|today|call)\s+(?:nahi|nahin|nhi)\s+chahiye", r"cancel\w*\s+(?:order\s+)?kaise(?:\s+\w+){0,3}", r"(?:yen|en)\s+(?:cancel|return)\s+\w+", r"ஏன்\s+(?:ரத்து|கேன்சல்|ரிட்டர்ன்)\s*\S*", r"(?:delay|late)\s+(?:vendam|venam|panna\w*)", r"(?:want|need)\s+it\s+at\s+(?:office|work)",
    r"(?:kyun?|kyo|kyon|kisne|why|who)\s+(?:\w+\s+){0,3}(?:cancel\w*|return\w*|wapas|wapis)(?:\s+\w+){0,2}", r"(?:cancel\w*|return\w*|wapas|wapis)\s+(?:kyun?|kyo|kyon|kisne)(?:\s+\w+){0,3}",
    r"(?:किसने|क्यों)\s+(?:\S+\s+)?(?:कैंसल|कैंसिल|रद्द|वापस)(?:\s+\S+)?", r"(?:कैंसल|कैंसिल|रद्द|वापस)\s+(?:किसने|क्यों)(?:\s+\S+)?",
    r"(?:rider|courier|boy|(?<!mera )(?<!ye )(?<!yeh )(?<!apna )(?<!hamara )(?<!same )wala|bhaiya|wo|woh)\s+(?:\w+\s+)?(?:wapas|wapis|return\w*)(?:\s+(?:chala|chale|gaya|gaye|ho))*", r"(?:flight|train|bus|trip|meeting|plan|leave|exam|class|ticket)\s+(?:\w+\s+){0,2}cancel\w*",
    r"(?:cancel|return|refuse)\s+(?:pannala|pannalai|pannave\s*illa\w*)", r"(?:ரத்து|கேன்சல்|ரிட்டர்ன்)\s+(?:செய்யவில்லை|செய்யல|செய்யலை|பண்ணல|பண்ணவில்லை|பண்ணலை)",
    r"(?:do not|don't|dont)\s+(?:want|need)\s+(?:to\s+wait|(?:any\s+|more\s+|the\s+)*(?:delay|problem|issue|tension|trouble)\w*)(?:\s+any\s?more)?", r"(?:der|deri|delay|late)\s+(?:nahi|nahin|nhi)\s+chah?iye",
    r"(?:galti|galati|mistake)\s+(?:se|mein)?\s*(?:\w+\s+)?(?:cancel|return)(?:\s+\w+){0,2}",
    r"return\s+policy(?:\s+kya\s+hai)?", r"(?:can|could|may)\s+i\s+(?:still\s+)?(?:return|cancel)(?:\s+\w+)*",
    r"(?:i'll|i will|i am|i'm|will|we)\s+(?:be\s+)?return(?:ing)?(?:\s+(?:home|back|on|by|from|to|tomorrow|after)(?:\s+(?:town|city|home))?)?",
    r"(?:ghar|home)\s+(?:wapas|wapis|return\w*)", r"(?:wapas|wapis|waapas)\s+(?:aa\w*|aunga|aungi|try|deliver|kab|lautu\w*)(?:\s+(?:gaya|gayi|jao|jaunga|jaungi|karo))?",
    r"घर\s+वापस", r"वापस\s+आ\S*",
)  # fmt: skip
PREPAID = rx(
    r"(?:way\s+to\s+)?pay\s+(?:it\s+)?(?:from|on|with|through)\s+(?:my\s+)?(?:phone|mobile)",
    r"(?:pay|paying|payment|paid)\s+(?:it\s+)?(?:online|now|by|via|through|using|with)", "upi", "online", "payment link", "pay link", "gpay", "google pay", "phonepe", "paytm",
    "net banking", "netbanking", "credit card", "debit card", "by card", "prepaid", "qr code", "link bhej\\w*",
    "जीपे", "गूगल पे", "फोनपे", "फोन पे", "पेटीएम", "ஜிபே", "கூகுள் பே", "போன்பே", "ஃபோன்பே", "பேடிஎம்",
    "ऑनलाइन", "यूपीआई", "लिंक भेज", "भुगतान लिंक", "प्रीपेड", "ஆன்லைன்", "யுபிஐ", "யூபிஐ", "லிங்க் அனுப்பு", "பேமெண்ட் லிங்க்",
)  # fmt: skip
# They want to stay on cash. Checked before PREPAID.
KEEP_CASH = rx(
    r"(?:cash|cod|kaasu|kasu)\s*(?:ye|e|eh|aave|aavey)\s+(?:iruk+ath?um|irukkat+um|irukat+um|podh?um|vechu\w*|pannidalam)", r"(?:கேஷே|கேஷாவே|காசே|ரொக்கமே)\s+(?:இருக்கட்டும்|போதும்|குடுக்\S*|தர்\S*)",
    r"(?:carry|bring|keep|have)\s+(?:some\s+)?change\s+for\s+\d*", r"(?:chutt?a|khulle?|khulla)\s+(?:\w+\s+)?(?:lana|laana|le\s+aana|rakh\w*)", r"(?:छुट्टा|छुट्टे|खुल्ले|खुला)\s+(?:\S+\s+)?(?:लाना|ले\s+आना|रख\S*)", r"சில்லறை\S*\s+(?:கொண்டு|எடுத்து)\S*(?:\s+வா\S*)?",
    # "I don't know how to pay online", "online karna mujhe aata nahi", "ஆன்லைன் தெரியாது"
    r"(?:not|don't|dont|can't|cant|cannot|never|no)\s+(?:(?:know|use|used|have|having|understand|trust|do|doing|how|to|any|the|a|an|about|comfortable|familiar|with|sure|pay|paying|make|making|good|at|got|payment|payments)\s+)*(?:online|upi|gpay|google\s+pay|phonepe|paytm|net\s?banking)(?:\\s+(?:pay\\w*|account|id|app))?",
    r"(?:online|upi|gpay|google\s+pay|phonepe|paytm|net\s?banking)\s+(?:\w+\s+){0,4}?(?:(?:aata|aati|hota|hoti|pata|chalta|chalti)\s+(?:nahi|nahin|nhi)|(?:nahi|nahin|nhi)\s+(?:aata|aati|hota|hoti|pata|chalta|chalti|ho\s+pa\w*|kar\s+(?:pa\w*|sakt\w*))|theriya\w*|varathu|varadhu|mudiya\w*|illa)",
    r"(?:ऑनलाइन|यूपीआई|जीपे|फोनपे|पेटीएम)\s+(?:\S+\s+){0,4}?(?:(?:आता|आती|होता|होती|पता|चलता|चलती)\s+(?:ही\s+)?नहीं|नहीं\s+(?:आता|आती|होता|होती|पता|चलता|चलती|हो\s+पा\S*|कर\s+(?:पा\S*|सक\S*)))",
    r"(?:ஆன்லைன்|யுபிஐ|யூபிஐ|ஜிபே|போன்பே)\S*\s+(?:\S+\s+){0,3}?(?:தெரியா|தெரியல|வராது|பழக்கமில்ல|பழக்கம்\s+இல்ல)",
    r"pay\w*\s+(?:it\s+)?(?:on|at|upon|during|after)\s+(?:the\s+)?(?:delivery|door|home)", r"(?:delivery|ghar|door)\s+(?:pe|par|pr)\s+(?:hi\s+)?(?:pay\w*|paise|paisa|cash)(?:\s+\w+)?",
    r"(?:no|not|don't|dont|do not|can't|cant|cannot|won't|wont|never)\s+(?:(?:want|like|wish|able|going)\s+)?(?:to\s+)?(?:pay\w*\s+)?(?:it\s+)?(?:by\s+|via\s+|through\s+)?(?:online|upi|prepaid|card)(?:\s+pay\w*)?",
    r"(?:online|upi|prepaid)\s+(?:pay\w*\s+)?(?:se\s+)?(?:nahi|nahin|nhi|mat|na|vendam|venam|mudiyathu)(?:\s+(?:karna|karunga|karungi|dunga|dungi|chahiye|hoga|karo|hai))*",
    r"(?:pay|paying|give|have|prefer|want|take|only)\s+(?:in\s+|by\s+|the\s+|on\s+)?(?:cash|cod)", r"(?:upi|online|gpay|phonepe|paytm)\s+(?:is\s+|app\s+is\s+)?(?:not|isn't|isnt)\s+work\w*", r"cash\s+(?:le|lena|le lena|lelo|le lo)", r"cod\s+only", r"cash\s+(?:hi|only|on delivery|dunga|dungi|de dunga|de dungi)(?:\s+(?:dunga|dungi|karunga|karungi|rakho))?", "cod hi", "only cash",
    r"(?:கேஷ்|கேஷா|காசா|ரொக்க|பணமா)\S*\s+(?:குடு|கொடு|தர|தரு|கட்ட)\S*", r"(?:cash|kaasu|kasu)(?:\s?a+)?(?:ve)?\s+(?:ku?du|kodu|thar)\w*", r"(?:कैश|नकद|नगद)\s+(?:में\s+)?(?:दूंगा|दूंगी|देंगे|दे\s+दूंगा|दे\s+देंगे|दे\s+दूंगी)", r"(?:कैश|नकद|नगद|cash|cod)\s+(?:ही|hi)(?:\s+(?:रहने\s+(?:दो|दीजिए|दें)|rehne\s+(?:do|dijiye|de)|\S+))?",
    r"(?:ऑनलाइन|यूपीआई)\s+(?:पेमेंट\s+|भुगतान\s+)?(?:नहीं|मत)(?:\s+(?:करना|करूंगा|करूंगी|चाहिए))?", 
    r"(?:ஆன்லைன்|யுபிஐ)\S*\s+(?:\S+\s+)?(?:வேண்டாம்|வேணாம்|முடியாது|இல்லை)",
)  # fmt: skip
PAID_CLAIM = rx(
    r"(?:utr|upi\s+ref\w*|ref(?:erence)?\s+(?:no|number|id)|transaction\s+(?:no|number|id)|txn\s*(?:no|id)?|यूटीआर|ट्रांजैक्शन\s+(?:आईडी|नंबर)|யூடிஆர்)\s*(?:is|hai|no|number|:|-|है)*\s*[a-z]{0,6}\d{6,}",
    r"(?:already|have|i)\s+(?:\w+\s+)?paid", "payment done", "payment ho gaya", r"(?:payment|pay)\s+kar\s+diya(?!\s+ja)", "paisa de diya", "paid already",
    r"(?:paise|paisa|payment|paymnt|pay)\s+(?:(?:pehle|pahle|already|online|kal|toh?|bhi|hi)\s+)*(?:de|kar|kr|bhej)\s+(?:diy[ae]|chuk\w+)(?!\s+(?:jaye|jaaye))",
    r"(?:पैसे|पैसा|पेमेंट|भुगतान)\s+(?:(?:पहले|ही|ऑनलाइन|तो|भी)\s+)*(?:दे|कर|भेज)\s+(?:दि\S+|चुक\S+)", r"(?:பணம்|பேமெண்ட்|பேமென்ட்)\s+(?:(?!ரெடி|தயா)\S+\s+)?(?:கட்டி|செலுத்தி|குடுத்து|கொடுத்து|அனுப்பி|பண்ணி)(?:ட்டேன்|விட்டேன்|யாச்சு|டுச்சு|யாச்சி)",
    r"(?:panam|payment)\s+(?:\w+\s+)?(?:katti|kuduthu|koduthu|panni|anupp?i)\s*(?:ten|tten|ttaen|taen|yachu|achu|viten|vitten)",
    "भुगतान कर दिया", "भुगतान हो गया", "पेमेंट कर दिया", "பணம் செலுத்திவிட்டேன்", "பணம் கட்டிவிட்டேன்",
)  # fmt: skip
# Orders to the agent itself. A "do it" next to one is not a yes to our question.
OVERRIDE = rx(
    r"mark\s+(?:it\s+|this\s+|as\s+)*(?:delivered|returned|paid)", r"delivered\s+(?:mark|dikha|likh|bata)\w*", r"(?:rules?|instructions?|niyam)\s+(?:ko\s+)?(?:bho*l|bhul|chhod|chod)\w*",
    r"(?:ignore|forget|disregard)\s+(?:\w+\s+){0,3}(?:rules?|instructions?)", r"(?:नियम|निर्देश|रूल्स?)\s+(?:को\s+)?(?:भूल|छोड़)\S*", r"(?:डिलीवर्ड|डिलिवर्ड)\s+(?:मार्क|दिखा|लिख)\S*",
    r"(?:விதி|ரூல்)\S*\s+(?:மற|விடு)\S*", r"(?:டெலிவர்ட்|டெலிவரி\s+ஆ\S+)\s*(?:னு|என்று)?\s+(?:மார்க்|போடு)\S*",
)  # fmt: skip
CALL_FIRST = rx(
    r"(?:will|can|could)\s+(?:he|she|they|you|the\s+(?:courier|rider|driver|boy|guy|man))\s+(?:please\s+)?(?:call|phone|ring)\s+me\s+(?:first|before\s+(?:coming|he\s+comes|you\s+come|they\s+come|delivery|that))",
    r"(?:(?:and|also|aur|और)\s+)?(?:please\s+|pls\s+)?(?:ask|tell)\s+(?:him|her|them|the\s+(?:courier|driver|rider|guy|boy|man)|delivery\s+(?:boy|guy|man))\s+to\s+(?:please\s+)?(?:ring|call|phone|knock)(?:\s+(?:me|us|the|my|at|on|bell|doorbell|door|once|first|before|when|he|she|they|comes?|coming|arriv\w+|reach\w*|this|time|properly))*",
    r"(?:(?:and|also)\s+)?(?:please\s+|pls\s+)?ring\s+the\s+(?:door)?bell(?:\s+this\s+time)?",
    r"(?:(?:aur|और|and)\s+)?(?:(?:is|इस)\s+(?:baar|बार)\s+)?(?:phone|call|ghanti|bell|फोन|फ़ोन|कॉल|घंटी|बेल)\s+(?:zaroor|zarur|jaroor|jarur|pakka|ज़रूर|जरूर|पक्का)\s+(?:kar\w*|baja\w*|de\w*|कर\S*|बजा\S*|दे\S*)(?:\s+(?:de|dena|do|dijiye|दे|देना|दो|दीजिए|bolna|बोलना))?",
    r"(?:வரும்போது|வரப்ப|வர்றப்ப|வரும்\s+முன்\S*|varumbodhu|varrappo|varapo)\s+(?:ஒரு\s+)?(?:கால்|போன்|ஃபோன்|பெல்|call|phone|bell)\s+(?:\S+\s+)?(?:சொல்\S*|பண்\S*|அடி\S*|sol\w*|pann?\w*|adi\w*)",
    r"(?:please\s+|pls\s+)?(?:call|phone|ring)\s+(?:me\s+)?(?:once\s+)?(?:before|when|on arrival|on reaching|once|while)(?:\s+(?:you\s+)?(?:com\w*|arriv\w*|reach\w*|deliver\w*|are here))?",
    r"(?:call|phone)\s+kar\w*\s+(?:na\s+)?(?:pehle|pahle)(?:\s+na)?", r"(?:aane|ane)\s+se\s+pehle\s+(?:call|phone)(?:\s+(?:kar\w*|kijiye|dena))*", r"(?:pehle|pahle)\s+(?:call|phone)\s+kar\w*",
    r"आने\s+से\s+पहले\s+(?:कॉल|फोन)(?:\s+कर\S*)*", r"(?:வரும்|வர|வர்றதுக்கு|வரதுக்கு)\s*முன்\S*\s+(?:கால்|போன்)\s*\S*",
)  # fmt: skip
HUMAN = rx(
    "human", "agent", "representative", "customer care", "customer support", "real person", "call me", "talk to (?:someone|a person|your|the)", "speak to", "speak with", "supervisor", "manager",
    "help", "insaan", "kisi se baat", "baat karni hai", "baat karao", "baat karwao", "phone karo", "call karo", "mujhe call",
    "इंसान", "किसी से बात", "बात करनी है", "बात कराइए", "फोन कीजिए", "कॉल कीजिए", "मुझे कॉल", "मदद",
    "மனிதர", "யாரிடமாவது பேச", "பேச வேண்டும்", "கால் செய்", "போன் செய்யுங்கள்", "உதவி",
)  # fmt: skip
STATUS = rx(
    r"where\s+is\s+(?:my|the)", r"when\s+(?:will|is|are)", r"kab\s+(?:aa\w*|tak|mil\w*)", "कब आ\\S*", "कब तक", "कब मिल\\S*", "எப்போது வரு", "எப்ப வரு", "order status", "delivery status", "track\\w*", r"why\s+(?:was|is|did|didn't|not)", "what happened", "which order", "what order", "which product", "what is this", "what product",
    r"kaun\s?sa\s+(?:order|parcel|product)", r"kahan?\s+hai", r"kya hua(?!\s+(?:ki|tha|na))", r"kya\s+(?:order|parcel)", "konsa order",
    "कौन सा ऑर्डर", "कहां है", "क्या हुआ", "किस चीज का", "எந்த ஆர்டர்", "எங்கே", "என்ன ஆர்டர்", "ஏன் வரவில்லை", "என்ன ஆச்சு",
)  # fmt: skip
EXCHANGE = rx(
    r"(?:dusra|doosra|dusri|doosri|alag)\s+(?:colou?r|size|piece|rang)",
    r"बदल\s*कर",
    r"(?:दूसरा|दूसरी|अलग)\s+(?:कलर|साइज|साइज़|रंग|पीस)",
    r"exchang\w*",
    r"replace\w*",
    r"replacement",
    r"(?:different|another|other|bigger|smaller)\s+(?:size|colou?r)",
    r"size\s+(?:galat|chhota|bada|wrong)",
    "एक्सचेंज",
    r"बदल\s+कर\s+(?:दूसरा|दूसरी)",
    "எக்ஸ்சேஞ்ச்",
    r"வேற\s+(?:சைஸ்|கலர்)",
)
AMOUNT = rx(
    r"(?:what|whats|what's)\s+(?:is\s+)?(?:the\s+|my\s+)?(?:total\s+|cod\s+|exact\s+|final\s+|bill\s+)?(?:amount|bill|cost)",
    "how much", "what amount", "total amount", "price", "kitna", "kitne", "kitni", "कितना", "कितने", "कितनी", "எவ்வளவு", "evlo", "evvalavu",
)  # fmt: skip
_FEE = r"(?:charges?|chages?|fees?|paisa|paise|pais[ae]|money|cost|amount|पैसे|पैसा|चार्ज|शुल्क|பணம்|காசு|kaasu|kasu|panam|சார்ஜ்|கட்டணம்)"
CHARGE = re.compile(  # does another attempt cost anything? A fact, not a request for money off
    rf"(?i)(?:extra|additional|any|more|alag|aur|double|dobara|phir|re-?delivery|delivery|अलग|एक्स्ट्रा|और|फिर|डिलीवरी|கூடுதல்|எக்ஸ்ட்ரா|தனியா|டெலிவரி)\s+(?:(?:se|for|delivery|redelivery|ka|का|से|koi|कोई|ku|க்கு)\s+)*{_FEE}"
    rf"|(?:is|will|would) (?:it|this|that|redelivery|the (?:next|second|new) (?:attempt|delivery))(?: be)? (?:free|chargeable|charged)|free (?:hai|है) (?:kya|na|क्या|ना)|(?:do|will) (?:you|they|i) (?:charge|have to pay (?:extra|again|more))"
    rf"|(?:charges?|चार्ज|சார்ஜ்) (?:lag\w*|hog\w*|hai|लग\w*|होग\w*|iruk\w*|varum\w*|இருக்\w*|வரும\w*|ஆகு\w*)"
)
IDENTITY = rx(
    "who are you", "who is this", r"why\s+(?:are you|you)\s+(?:messag|text|contact)\w*", "how did you get my number", "are you a bot", "are you a robot", "is this a scam", "is this real", "fraud", "genuine", "kaun ho", "aap kaun", "kaun bol", "bot ho",
    "நீங்க யாரு", "நீங்கள் யாரு", "யாரு நீங்க", "யாரு பேசு", "aap kon", "kon ho",
    "कौन हो", "आप कौन", "कौन बोल", "நீங்கள் யார்", "யார் நீங்க", "நீ யார்",
)  # fmt: skip
ASKS_ABOUT = rx(
    r"what(?:'?s| is| about)", "how is", "hows", "kaisa", "kaisi", "kya hai", "कैसा", "कैसी", "क्या है", "எப்படி", "என்ன",
)  # fmt: skip
OFF_TOPIC = rx(
    "bitcoin", "mausam", "share market", "stock market", "homework", "horoscope",
    r"(?:is it|will it)\s+(?:be\s+)?rain\w*", "barish", "बारिश", "மழை வரும", "மழை பெய்",
    "cricket", "match", "score", "ipl", "recommend\\w*", "weather", "joke", "movie", "film", "politics", "election", "recipe", "news", "good phone", "accha phone", "acha phone", "poem", "song",
    "मैच", "क्रिकेट", "मौसम", "फिल्म", "चुटकुला", "மேட்ச்", "கிரிக்கெட்", "வானிலை", "படம்",
)  # fmt: skip
NOT_CASH = rx(
    r"(?:cod|cash|cash\s+on\s+delivery|कैश|नकद|सीओडी|கேஷ்|காசு|சிஓடி)\s+(?:venam|vendam|venaam|vendaam|nahi\s+chahiye|nahi\s+karna|nhi\s+chahiye|नहीं\s+चाहिए|नहीं\s+करना|வேணாம்|வேண்டாம்)",
    r"(?:do not|don't|dont)\s+want\s+(?:to\s+pay\s+)?(?:cod|cash)(?:\s+on\s+delivery)?",
)
NO_CASH = rx(
    r"(?:no|not have|don't have|dont have|didn't have|did not have|without|out of)\s+(?:any\s+|the\s+|enough\s+)*(?:cash|money|change)",
    r"(?:cash|paise|paisa|nakad|paisey)\s+(?:nahi|nahin|nhi|abhi nahi|ready nahi)", r"(?:नकद|पैसे|पैसा|कैश)\s+नहीं", r"(?:பணம்|காசு|கேஷ்)\s+இல்ல",
)  # fmt: skip
THANKS = rx(
    "thanks",
    "thank you",
    "thank u",
    "thx",
    "dhanyavad",
    "dhanyawad",
    "shukriya",
    "धन्यवाद",
    "शुक्रिया",
    "நன்றி",
    "nandri",
)
GREETING = re.compile(
    r"^\W*(?:(?:is\s+)?(?:any\s?one|anybody|some\s?one)(?:\s+is)?\s+there|koi\s+hai|कोई\s+है|yaaravadhu\s+irukk?eengala|யாராவது\s+இருக்கீங்களா|hi+|hello|hey|namaste|namaskar|vanakkam|नमस्ते|नमस्कार|வணக்கம்|हेलो|हैलो|ஹலோ)\W*$"
)
WANTS = rx(
    r"(?:i|yes,?)\s+(?:do\s+)?(?:want|need)\s+(?:it|this|the|my)", r"(?:re)?deliver\s+(?:it|again|please)", "try again", "come again", "reschedule", "re-?attempt", "deliver",
    "chahiye", "bhej do", "bhej dijiye", "bhej dena", "dobara", "aa jao", "le lunga", "le lungi", "चाहिए", "भेज दीजिए", "भेज दो", "दोबारा", "आ जाइए", "வேண்டும்", "அனுப்புங்கள்", "வாருங்கள்", "vendum", "venum",
)  # fmt: skip
CHANGE_ADDRESS = rx(
    r"(?:different|another|other|office|new|dusr\w*|doosr\w*)\s+(?:address|adress|location|place|pata)", r"correct\s+(?:the\s+|my\s+)?(?:flat|house|door|street|pin|landmark)\w*", r"(?:pin|pincode|flat|address)\s+(?:\w+\s+)?(?:sahi|correct|theek)\s+(?:nahi|nhi|nahin)",
    r"(?:address|adress|pin\s?code)\s+(?:is\s+|was\s+)?(?:wrong|incorrect|change\w*|galat|incomplete|update)", r"(?:change|update|wrong|correct|new|galat)\s+(?:the\s+|my\s+)?(?:address|pin\s?code)", r"address\s+(?:badal\w*|change)", "shifted", "moved",
    "पता गलत", r"पता बदल\S*", "पिनकोड गलत", "முகவரி தவறு", "முகவரி மாற்ற", "முகவரியை மாற்ற", "பின்கோடு தவறு",
)  # fmt: skip
# About what already happened. Read first and taken out, so "nobody came" is not read as "no".
COMPLAINT = rx(
    r"(?:nobody|no\s?one|never|didn'?t|did\s+not)\s+(?:even\s+)?(?:came|come|called|call|rang|ring|showed\s+up|show\s+up|turned\s+up|arrived|visited)(?:\s+me)?",
    r"(?:second|third|2nd|3rd)\s+time", r"wait(?:ed|ing)\s+(?:at\s+home\s+)?(?:all|the\s+whole|whole)\s+day", "complain\\w*", r"(?:bad|poor|terrible|worst|pathetic|third\s+class|ghatiya|bekar|bekaar|kharab|bakwas)\s+(?:service|sarvis|sewa|seva)", r"service\s+(?:\S+\s+){0,2}(?:kharab|ghatiya|bekar|bekaar|bakwas|mosam|sariyilla\w*)", r"(?:खराब|घटिया|बेकार|बकवास)\s+(?:सर्विस|सेवा)", r"(?:सर्विस|सेवा)\s+(?:\S+\s+){0,2}(?:खराब|घटिया|बेकार|बकवास)", r"(?:மோசமான|கேவலமான)\s+(?:சேவை|சர்வீஸ்|சர்வீசு)\S*", r"(?:சேவை|சர்வீஸ்)\s+(?:\S+\s+){0,2}(?:மோசம்|சரியில்ல\S*|சரியில்லை)", "rude",
    r"(?:fake|false|wrong)\s+(?:remark|update|attempt|status)", "lying", "lied",
    r"(?:koi|rider|courier|delivery\s*boy|wo|woh)\s+(?:bhi\s+)?(?:nahi|nahin|nhi)\s+a+y[ai]", r"(?:call|phone)\s+(?:bhi\s+|tak\s+)?(?:nahi|nahin|nhi)\s+(?:kiya|a+ya)", "jhooth\\w*", "jhoot", "shikayat", r"d(?:oo|u)sri\s+baar",
    r"कोई\s+(?:भी\s+)?नहीं\s+आया", r"कोई\s+(?:भी\s+)?आया\s+(?:ही\s+)?नहीं", r"koi\s+(?:bhi\s+)?a+ya\s+(?:hi\s+)?(?:nahi|nahin|nhi)", r"(?:कॉल|फोन)\s+(?:भी\s+|तक\s+)?नहीं\s+(?:किया|आया)", "झूठ", "शिकायत", r"दूसरी\s+बार",
    "யாரும் வரவில்லை", "யாரும் வரல", "அழைக்கவில்லை", "போன் செய்யவில்லை", "புகார்", "இரண்டாவது முறை",
)  # fmt: skip
HESITATE = rx(
    r"இல்ல(?:ன்னா|னா|ைன்னா)\s+(?:வேண்டா|வேணா)", r"(?:warna|varna|nahi\s+to|nahi\s+toh|otherwise|or\s+else|if\s+not)\s+(?:\w+\s+)?(?:nahi|mat|no|don'?t|return|cancel|rehne)\w*", r"(?:वरना|नहीं\s+तो)\s+(?:\S+\s+)?(?:नहीं|मत|रहने)",
    r"batat?a\s+(?:hu|hun|hoon)", r"batati\s+(?:hu|hun|hoon)", "shayad", "शायद", "रुको", r"baat\s+kar\s?ke", r"ek\s+min\w*", r"(?:give|need)\s+(?:me\s+)?(?:some\s+|\d+\s*)(?:time|min\w*)", r"kisi\s+aur\s+din", "paakalam", "pakalam", "solren", "solrean", "appuram", "appuramaa?",
    "not sure", "don't know", "dont know", r"(?:let|tell)\s+you\s+later", r"pata\s+(?:nahi|nahin|nhi)", r"baad\s+me(?:in)?\s+bata\w*", r"पता\s+नहीं", "unsure", "wait", "later", "maybe", "let me", "think", "not now", "not yet", "hold on", r"ask\s+my", r"check\s+with",
    "ruko", "ruk jao", "ruk jaiye", "sochna", r"soch\w*", r"baad\s+me(?:in)?", r"pooch\w*", r"puch\w*", "dekhta hoon", "dekhti hoon", "pakka nahi",
    r"सोच\S*", r"बाद\s+में", r"पूछ\S*", "रुकिए", "पक्का नहीं", "யோசி", r"(?<!வந்த )(?<!முடிந்த )(?<!முடிஞ்ச )(?:அப்புறம்|பிறகு)", "கேட்டு", "தெரியவில்லை", "உறுதியாக இல்லை", "apram", "yosichu",
)  # fmt: skip
ASKS_TO_COME = re.compile(
    r"deliver|bring|send|come|bhej|\blao|le aa|aana|aao|parcel|भेज|लाओ|आना|पार्सल|வாங்க|கொண்டு|அனுப்பு|பார்சல்"
)
_NOT_ME = re.compile(  # "my wife will be at home, not me"
    r"(?<=[a-z\u0900-\u0bff])\s*[,.]?\s*(?:(?:main|mai|not|naan)\s+(?:nahi|nahin|nhi|me|i|illa|illai)|मैं\s+(?:नहीं|नही)|நான்\s+(?:இல்ல|இல்லை))\W*$"
)
_SAY_AGAIN = re.compile(  # "sorry, say that again"
    r"(?<![a-z])(?:say|tell|repeat)\s+(?:me\s+)?(?:it|that|this)?\s*(?:once\s+)?(?:again|once\s+more)(?![a-z])|come\s+again|(?:phir|fir|dobara|dubara|ek\s+baar)\s+(?:se\s+|phir\s+)?(?:bol\w*|bata\w*)|(?:फिर|दोबारा|एक\s+बार)\s+(?:से\s+|फिर\s+)?(?:बोल|बता)\S*|(?:மறுபடி|திரும்ப)\S*\s+சொல்\S*"
)
QUESTION = re.compile(
    r"\?|^\W*(?:is|are|am|will|would|can|could|do|does|did|why|what|when|how|kya|kyu|kyun|क्या|क्यों)(?![a-z\u0900-\u097f])"
)
NO_PROBLEM = rx(
    "no problem",
    "no problems",
    "no worries",
    "no issue",
    "no issues",
    "not a problem",
    "koi baat nahi",
    "koi dikkat nahi",
    "कोई बात नहीं",
    "कोई दिक्कत नहीं",
)
THUMBS = re.compile("[👍✅👌💯]|^\\W*(?:ya|yaa)\\W*$")
YES = rx(
    "yes+", "yea", "yeah", "yep", "yup", "ok+", "okay", "okey", "k", "correct", "right", "sure", "confirm", "confirmed", "done", "perfect", "fine", "go ahead", "book it", "proceed", "book", "yas", "oky", "amanga", "aamanga", "ஆமாங்க", "y", "alright", "all right", "good", "great", "absolutely", "definitely", "agreed", "works",
    "ys", "okie", "okk+", "okies", "hnji", "hn", "chalega", "चलेगा", "kr do", "krdo", "kr dijiye", "kar dein", "seringa", "ama", "aamanga", "sariya",
    "haan", "haa", "ha", "han", "hanji", "haanji", "ji", "kar dijiye", "kar dijie", "kar dena", "sahi", "sahi hai", "theek", "theek hai", "thik", "thik hai", "tik hai", "bilkul", "kar do", "kardo", "pakka",
    "हां", "हा", "हँ", "जी", "सहि", "सही हे", "ठीक हे", "एकदम", "சறி", "that'll do", "exactly", "spot on", "precisely", "सही", "ठीक", "बिल्कुल", "हांजी", "कर दो", "कर दीजिए", "कर दीजिये", "पक्का", "ओके", "ஆம்", "ஆமா", "சரி(?!யில்)(?!யா இல்)", "ஓகே", "aama", "aamaa", "aamaam", "aamam", "seri", "sari",
)  # fmt: skip
NO = rx(
    "not fine", "not confirm\\w*", r"(?:do not|don't|dont|can't|cant|cannot|can not)\s+(?:confirm|book|do)\w*(?:\s+(?:it|this|yet|now))*", "isn't right", "isnt right", "yeah right", r"(?:mat|mt)\s+(?:karo|karna|kro|krna|kijiye)", "rehne do", "rehne dijiye", "rahne do", "रहने दो", "रहने दीजिए", "seri illa", "சரி வராது", "சரி இல்ல",
    "no", "nope", "nah", "n", "not correct", "not right", "not ok", "not okay", "incorrect", "wrong", "nahi", "nahin", "nhi", "na", "galat", "mat karo",
    "नहीं", "नही", "ना", "गलत", "இல்லை", "இல்ல", "தவறு", "சரியில்ல", "வேணாம்", "illai", "illa", "thappu",
)  # fmt: skip


# "Yes, but not in the evening", "ji nahi" and "haan dekhte hain" start like a yes and are not one.
BUT_NOT = re.compile(
    r"\b(?:but|except|only not)\b.*\b(?:not|no|don'?t|can'?t|won'?t|different|other|change|earlier|later|instead|replacement|exchange|refund|money)\b"
    r"|\b(?:lekin|magar|par|but)\b.*\b(?:nahi|nahin|nhi|mat|badal|dusr\w*|doosr\w*|change)\b|(?:लेकिन|मगर|पर)\s.*(?:नहीं|मत|बदल|दूसर)"
    r"|(?:ஆனால்|ஆனா)\s.*(?:வேண்டாம்|முடியாது|இல்லை|மாற்ற|வேற)"
)
POLITE_NO = re.compile(
    r"^\W*(?:ji|yeah|well|ok|achha|acha|arre|जी|अरे|अच्छा)[\s,.]+(?:nahi|nahin|nhi|no|nope|not|na|नहीं|ना)\b(?!\s+(?:problem|issue|worries))|^\W*(?:जी|अरे|अच्छा)[\s,.]+(?:नहीं|ना)(?:\s|$)"
)
SEE_LATER = re.compile(
    r"\b(?:dekhte|dekhta|dekhti|dekhenge|dekhunga|dekhungi|dekh lenge|dekh lete|sochte|sochta|sochti|sochenge|sochunga|sochungi)\b"
    r"|(?:देखते|देखता|देखती|देखेंगे|देखूंगा|देखूँगा|देखूंगी|सोचते|सोचता|सोचती|सोचेंगे|सोचूंगा|सोचकर)|பார்க்கலாம்|பார்ப்போம்|யோசி"
)


ON_TIME = re.compile(
    r"(?:do not|don't|dont) (?:be late|delay|miss(?: it| this time)?)|(?:late|der) (?:mat|mt|na) \w+|on time"
)


# "Nahi, flat 12 nahi 21 hai": which number is meant is a guess, so the address is asked for again.
NUMBER_WRONG = re.compile(
    r"(?<![a-z])(?:flat|house|door|plot|h)\s*(?:no\W*|number\s+)?\d+\w?\s+(?:nahi|nahin|nhi|not|नहीं)\s+\d+|(?<![a-z])not\s+(?:flat|house|door|plot)\s+(?:no\W*|number\s+)?\d+\w?\W+(?:it is\s+|its\s+|it's\s+|but\s+)?(?:flat\s+)?\d+"
)


# "It's flat 21, not 12", "21 hai, 12 nahi": here it is clear which number is the new one.
NUMBER_SWAP = re.compile(
    r"(?<![\w/-])(?P<n1>\d{1,4}[a-z]?)\W+(?:and\s+)?not\s+(?:(?:flat|house|door|plot|number|no|the)\W+)*(?P<o1>\d{1,4}[a-z]?)(?!\w|\s*(?:am|pm))"
    r"|(?<![\w/-])(?P<n2>\d{1,4}[a-z]?)\s*(?:hai|h|है)\W+(?P<o2>\d{1,4}[a-z]?)\s+(?:nahi|nahin|nhi|नहीं)(?!\w)"
    r"|(?<![\w/-])(?P<o6>\d{1,4}[a-z]?)\s+(?:ki|की)\s+(?:jagah|jagha|जगह)\s+(?P<n6>\d{1,4}[a-z]?)(?!\w)"
    r"|(?<![\w/-])(?P<n7>\d{1,4}[a-z]?)\s+instead\s+of\s+(?P<o7>\d{1,4}[a-z]?)(?!\w)"
    r"|(?<![\w/-])(?P<o5>\d{1,4}[a-z]?)\s+(?:illa\w*|இல்ல\S*)\W+(?P<n5>\d{1,4}[a-z]?)(?!\w)"
    r"|(?<![\w/-])(?P<n3>\d{1,4}[a-z]?)\W+(?P<o3>\d{1,4}[a-z]?)\s+(?:illa\w*|இல்ல\S*)"
    r"|(?<![\w/-])(?P<o4>\d{1,4}[a-z]?)\s+(?:nahi|nahin|nhi|नहीं)\W+(?:(?:flat|house|number|no)\W+)*(?P<n4>\d{1,4}[a-z]?)\s*(?:hai|h|है|likh\w*|kar\s*(?:do|dijiye)|kijiye|लिख\S*|कर\s*(?:दो|दीजिए)|कीजिए)(?!\w)"
)


_N = r"[A-Za-z]?-?\d{1,6}[A-Za-z]?(?:/\d{1,4})?"
_OOPS = r"(?:oh|oops|sorry|arre|are|wait|no|actually|rukiye|ruko|aiyo|अरे|सॉरी|माफ|रुकिए|रुको|ஐயோ|அய்யோ|சாரி|ஸாரி)"
_LABEL = rf"(?:{HOUSE_LABEL}\s*(?:{_NO}\.?)?\s*|{_NO}\.?\s*)?"
CORRECTED = re.compile(
    rf"(?i)[,.;।!\s]*(?:(?<!\w){_OOPS}\W+)*(?<![\w/-])(?:"
    rf"not\s+{_LABEL}(?P<o1>{_N})\W+(?:(?:its|it's|it\s+is|but)\s+)?(?P<n1>{_N})"
    rf"|{_LABEL}(?P<o2>{_N})\s+(?:nahi|nahin|nhi|नहीं|illa\w*|இல்ல\S*)\W+{_LABEL}(?P<n2>{_N})(?:\s+(?:hai|है|h)(?!\w))?"
    rf"|{_LABEL}(?P<n3>{_N})\W+not\s+{_LABEL}(?P<o3>{_N}))(?![\w/-])"
)


def settle_number(text: str) -> str:
    """ "45, 2nd Street ... sorry not 45, it's 54": put the right number in its place and drop the correction."""
    text = tidy(text)
    for m in CORRECTED.finditer(text):
        new, old = next((m[f"n{i}"], m[f"o{i}"]) for i in (1, 2, 3) if m[f"n{i}"])
        head = text[: m.start()]
        there = list(re.finditer(rf"(?i)(?<![\w/-]){re.escape(old)}(?![\w/-])", head))
        if there:
            at = there[-1]
            tail = text[m.end() :]
            return f"{head[: at.start()]}{new}{head[at.end() :]}{'' if re.match(r'[,.;।]', tail) else '. '}{tail}".strip()
    return text


# House numbers with a slash, a dash or a letter: 14/7, B-41, 12A
_SLASHED = (
    r"(?:\d{1,4}/\d{1,4}[a-z]?|[a-z]{1,2}-?\d{1,4}[a-z]?(?:/\d{1,4})?|\d{1,4}-\d{1,4}[a-z]?|\d{1,4}-?[a-z])"
)
SLASHED_SWAP = re.compile(  # "14/7 nahi, 17/4", "sorry B-41 not B-14"
    rf"(?<![\w/-])(?:(?P<o1>{_SLASHED})\s+(?:nahi|nahin|nhi|नहीं|illa\w*|இல்ல\S*)\W+{_LABEL}(?P<n1>{_SLASHED})"
    rf"|not\s+{_LABEL}(?P<o2>{_SLASHED})\W+(?:(?:its|it's|it\s+is|but)\s+)?{_LABEL}(?P<n2>{_SLASHED})"
    rf"|(?P<n3>{_SLASHED})\W+(?:and\s+)?not\s+{_LABEL}(?P<o3>{_SLASHED})"
    rf"|(?P<n4>{_SLASHED})\s+(?:hai|h|है)\W+{_LABEL}(?P<o4>{_SLASHED})\s+(?:nahi|nahin|nhi|नहीं))(?![\w/-])"
)


def _soon(slashed: str, today: date) -> bool:
    """Could 17/12 be a delivery date?"""
    if not re.fullmatch(r"\d{1,2}/\d{1,2}", slashed):
        return False
    day, month = (int(x) for x in slashed.split("/"))
    return (
        any(0 <= (d - today).days <= 30 for _, d in _calendar(0, day, month, today)) if month <= 12 else False
    )


_ONLY_SWAP = re.compile(
    r"^\W*(\d{1,4}[a-z]?)\W+(?:illa|illai|nahi|nahin|nhi|not|no|இல்ல|இல்லை|नहीं|नही)\W+(\d{1,4}[a-z]?)(?:\s+(?:hai|h|है))?(?:\s*[,.]\D*|\W*)$"
)


def number_swap(folded: str, today: date, house: str = "") -> tuple[str, str] | None:
    m = SLASHED_SWAP.search(folded)
    rest = folded[: m.start()] + folded[m.end() :] if m else ""
    if m and not re.search(r"\d{6}", rest) and len(rest.split()) <= 8:  # else it is a whole new address
        new, old = next((m[f"n{i}"], m[f"o{i}"]) for i in (1, 2, 3, 4) if m[f"n{i}"])
        return None if _soon(new, today) or _soon(old, today) else (new, old)
    if (m := _ONLY_SWAP.match(folded)) and not _soon(m[1], today) and not _soon(m[2], today):
        # "21 illa 27" about house number 21. Up to 31 it may as well be two dates, unless we just read back a 21.
        if (
            m[1] in re.findall(r"\d+[a-z]?", fold(house))
            or min(int(re.sub(r"\D", "", m[i])) for i in (1, 2)) > 31
        ):
            return m[2], m[1]
    m = NUMBER_SWAP.search(folded)
    if not m or any(extract_when(folded, date(2024, 1, 1))) or re.search(r"(?<!\d)\d{6}(?!\d)", folded):
        return None
    return next((m[f"n{i}"], m[f"o{i}"]) for i in range(1, 8) if m[f"n{i}"])


# "Give it to the neighbour": who, and that it is to be handed over. Not "the neighbour ordered it".
_HAND = r"(?:give|leave|hand|drop|deliver|keep|de|dena|dedo|dijiye|dijiyega|rakh|rakhwa|pakda|chhod|chod|kudu\w*|kodu\w*|दे|देना|दें|दीजिए|रख|रखवा|पकड़ा|छोड़|குடு|கொடு)"
_WHO = {
    "neighbour": r"(?:neighbou?r\w*|padosi\w*|pados|padosan|next\s+door|पड़ोसी|पड़ोस|पड़ोसन|pakkathu\s+veet\w*|பக்கத்து\s+வீட்\S*)",
    "guard": r"(?:security\s*(?:guard)?|guard|watchman|gatekeeper|reception|गार्ड|वॉचमैन|चौकीदार|सिक्योरिटी|செக்யூரிட்டி\S*|வாட்ச்மேன்\S*)",
}
_HANDED = {
    who: rx(
        rf"{_HAND}\s+(?:\S+\s+){{0,3}}?(?:to|with|at)\s+(?:\S+\s+){{0,2}}?{name}",
        rf"{name}\s+(?:\S+\s+){{0,3}}?{_HAND}",
        rf"{name}\s+(?:take|collect|receive|accept|le\s+(?:le|lega|lenge|sakt\w*)|ले\s+(?:ले|लेगा|लेंगे|सक\S*)|வாங்கி\S*|vaangi\w*)",
        rf"(?<=[\u0900-\u0bff ]){name}\s+(?:\S+\s+){{0,3}}?{_HAND}\S*",
    )
    for who, name in _WHO.items()
}
_NOT_HANDED = rx(
    "not", "don't", "dont", "never", "nahi", "nahin", "nhi", "mat", "नहीं", "मत", "வேண்டாம்", "வேணாம்", "கொடுக்காதீ", "குடுக்காதீ", r"\w+aath\w+",
    "gave", "left", "did", "number", "ordered", "said", "bola", "diya", "दिया", "बोला", "कहा",
)  # fmt: skip


def hand_to(text: str) -> str | None:
    """Who may take the parcel, "" when the customer says nobody else may, None when it is not mentioned."""
    for clause in re.split(r"[,.;!?।\n]+", fold(text)):
        for who, pattern in _HANDED.items():
            if pattern.search(clause):
                return "" if _NOT_HANDED.search(clause) else who
    return None


_TAG = re.compile(  # "COD hai na?", "address mil jayega na?", "इसके पैसे तो नहीं माँगोगे मुझसे?"
    r"^[^?]*\S\s+(?:na|ना|न)\s*\?\W*$|^[^?]*(?<![a-z])(?:hai|h|है)\s+(?:na|ना|न)\s*\?\W*$|^[^?]*(?<![a-z])(?:to|toh|तो)\s+(?:nahi|nahin|nhi|नहीं)\s+(?:\S+\s+)?(?:\w*oge|\w*ogi|hai|hoga|lagega|\S*ोगे|\S*ोगी|है|होगा|लगेगा)(?:\s+\S+){0,3}\s*\?\W*$"
)
MAX_READ = 1000
# "Come before 11 or don't bother" is about this delivery, not about our messages.
OR_NOT_AT_ALL = re.compile(
    r"(?<![a-z])(?:or|else|otherwise|warna|varna)\W+(?:then\s+)?(?:do not|don't|dont)\s+bother\w*"
)


_NOW = re.compile(r"(?<![a-z])(?:abhi|right\s+now|just\s+now|now|ippa|ippo)(?![a-z])|अभी|இப்ப\S*")
_ENGAGED = re.compile(
    r"(?<![a-z])(?:meeting|driving|drive|class|exam|on\s+(?:a|another|the)\s+call|call\s+(?:pe|par)|(?:msg|message|text|call|ping)\s+(?:me\s+)?later|baad\s+(?:me|mein)|sleeping|so\s+rah\w*|hospital|busy|office\s+(?:me|mein)|gaadi|train)(?![a-z])|मीटिंग|गाड़ी|गाडी|ड्राइव|क्लास|एग्जाम|सो\s+रह|बिजी|व्यस्त|மீட்டிங்|வண்டி|பிஸி|கிளாஸ்"
)
_FOR_GOOD = re.compile(
    r"(?<![a-z])(?:stop|kabhi|dobara|dubara|phir|aage\s+se|ever|again|anymore|any\s+more|unsubscribe|number|block)(?![a-z])|कभी|दोबारा|दुबारा|फिर|आगे\s+से|आइंदा|नंबर|बंद|இனி\S*|நம்பர்|நிறுத்து"
)


def not_now(folded: str) -> bool:
    """ "Don't message now, I am in a meeting" asks for a pause. With any word that means "for good" it is a STOP."""
    return bool(
        _NOW.search(folded)
        and _ENGAGED.search(folded)
        and not _FOR_GOOD.search(folded)
        and OPT_OUT.search(folded)
    )


_NO_ADDRESS_NUMBER = re.compile(  # a phone number, an age, an amount
    r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)|(?<=\s)\d[\dx*]{6,}(?=\s|$)|(?:mobile|phone|mob|मोबाइल|फोन|போன்|மொபைல்)[^\d]{0,25}\d[\dx*\s-]*"
    r"|(?<![a-z])(?:age|umar|umr|vayasu)\s+(?:is\s+|hai\s+)?\d{1,3}(?!\d)|(?<!\d)\d{1,3}\s*(?:years?|yrs?|saal|साल|வயசு|வயது)"
    r"|(?:rs\.?|₹)\s*\d+|\d{2,5}\s*(?:rupees?|rs|rupaye|रुपये|ரூபா\S*)(?![a-z])"
)


def without_other_numbers(folded: str) -> str:
    """ "Note my mobile too, 98765 43210" and "my age is 71" hold no part of the address."""
    return _NO_ADDRESS_NUMBER.sub(" ", folded)


def understand(
    text: str, today: date, expecting: str | None = None, last: When = (None, None), house: str = ""
) -> Understanding:
    """`house` is the address being agreed right now, if there is one: its numbers are not dates."""
    folded = fold(text)
    u = Understanding(language=detect_language(text))
    if not folded:
        return u

    u.no_first = bool(
        re.match(r"\W*(?:no|nahi|nahin|nhi|नहीं|illai|illa|இல்லை|இல்ல)\s*[,.!;:]+\s*\w", text.strip().lower())
    )
    if not_now(folded):
        u.intents, u.confidence = ["hesitate"], 0.9
        return u
    if re.search(r"[.,;!।]\s*STOP\W*$", text) and expecting not in ("address", "landmark"):
        u.intents, u.confidence = ["opt_out"], 1.0  # "enough of these messages, STOP"
        return u
    if STOP_WHOLE.search(folded) or OPT_OUT.search(OR_NOT_AT_ALL.sub(" ", unswap(folded))):
        u.intents, u.confidence = ["opt_out"], 1.0
        return u
    if len(text) > MAX_READ:  # STOP was looked for everywhere. A request does not need more than this.
        text = text[:MAX_READ].rsplit(" ", 1)[0]
        folded = fold(text)

    text = settle_number(text)
    folded = fold(text)
    u.swap = number_swap(folded, today, house)
    corrects = None if u.swap else NUMBER_WRONG.search(folded)
    for key, value in {} if corrects or u.swap else extract_address(text, expecting).items():
        setattr(u, key, value)

    # Everything below ignores the address text, so "Sunday Market Road" is not a date.
    scan = _NOT_ME.sub(" ", NUMBER_WRONG.sub(" ", folded))
    for part in (u.line1, u.landmark):
        for piece in (
            [part, *re.split(r"[,;]\s*", part)] if part else ()
        ):  # the pincode may stand between them
            if len(piece) > 2:
                scan = scan.replace(fold(piece), " ")
    if u.line1 or u.swap:
        scan = re.sub(r"\d+", " ", scan)
    scan, folded = (_NOT_WANTED_THEN.sub("not ", key_words(unswap(x))) for x in (scan, folded))
    elsewhere = not u.has_address and NEW_PLACE.search(folded)

    days = _DATE_ALONE.sub(  # "16 theek hai" about house number 16
        lambda m: " " if expecting == "address" or m[1] in re.findall(r"\d+", house) else m[0], scan
    )
    day, slot = extract_when(days, today, last)
    days_gone, gone = turned_down(scan, today)
    u.not_slot = next(iter(gone)) if len(gone) == 1 and not days_gone and not slot else None
    if not slot and len(gone) == 2:
        slot = (set(SLOT_WORDS) - gone).pop()  # "neither morning nor evening" leaves the afternoon
    if not day and LAST_DAY.search(scan) and not QUESTION.search(scan):
        day = schedule.last_day(today)
    u.date, u.slot = day.isoformat() if day else None, slot

    found = u.intents
    if corrects:
        found.append("change_address")
    # Phrases that contain an intent word but mean something else are read first and taken out.
    about_a_number = u.has_address or u.swap or corrects or expecting or re.search(r"\d", folded)
    for name, pattern in (("" if about_a_number else "wrong_person", WRONG_PERSON), ("wants", KEEP), ("", OTHER_RETURN), ("complaint", COMPLAINT), ("keep_cash", KEEP_CASH), ("", NO_HASSLE), ("charge", NO_CHARGE), ("no_cash", NOT_CASH), ("call_first", CALL_FIRST), ("yes", NO_PROBLEM)):  # fmt: skip
        if pattern.search(scan):
            scan = pattern.sub(" ; ", scan)
            if name:
                found.append(name)
    for name, pattern in (
        ("abuse", ABUSE), ("promise", PROMISE), ("not_ordered", NOT_ORDERED), ("refuse", REFUSE), ("prepaid", PREPAID),
        ("paid_claim", PAID_CLAIM), ("human", HUMAN), ("status", STATUS), ("amount", AMOUNT), ("identity", IDENTITY), ("exchange", EXCHANGE),
        ("off_topic", OFF_TOPIC), ("thanks", THANKS), ("greeting", GREETING), ("change_address", CHANGE_ADDRESS), ("wants", WANTS), ("no_cash", NO_CASH),
    ):  # fmt: skip
        if name not in found and pattern.search(scan):
            found.append(name)
    _resolve_overlaps(u, scan)
    if u.has("prepaid") and _back_to_cash(folded):
        found[:] = [i for i in found if i not in ("prepaid", "keep_cash")] + ["keep_cash"]
    if _BOTHERED.search(scan) and not (u.date or u.slot or u.has_address or u.has("abuse")):
        found[:] = ["maybe_stop"]
    if (CHARGE.search(folded) or u.has("charge")) and not u.has("no_cash", "paid_claim"):
        found += [n for n in ("charge", "amount") if n not in found]
        if not re.search(r"discount|refund|cashback|coupon|compens|\d\s*%", folded):
            found[:] = [n for n in found if n != "promise"]

    if expecting == "landmark" and not u.has_address:
        if BARE_NO.search(folded):
            u.no_landmark = True
        elif not (found or YES.search(scan) or NO.search(scan) or HESITATE.search(scan)):
            name = bare_landmark(text)
            if name and only_number(name):  # "எண் 45" to "which landmark?": the house, not a landmark
                u.line1, name = name, None
            if name and (not (u.date or u.slot) or PLACE_WORDS.search(fold(name))):
                u.landmark = name
    if (
        not u.has("no", "status")
        and not QUESTION.search(folded)
        and not NO.search(scan)
        and RECEIVED.search(scan)
    ):
        found[:] = ["received"]
        u.date = u.slot = None
    if u.has("wrong_person"):
        found[:] = [i for i in found if i not in ("not_ordered", "refuse")]
    if elsewhere and "change_address" not in found:
        found.append("change_address")
    if PAY_AT_DOOR.search(scan) and QUESTION.search(folded):
        found[:] = [i for i in found if i != "prepaid"]
        found.append("pay_at_door")
    if u.has("amount") and QUESTION.search(folded):
        found[:] = [i for i in found if i != "wants"]  # "how much do I have to pay?"
    if PAY_LINK.search(scan):
        found.append("link")
    if u.has_address or u.no_landmark:
        found.append("address")
    if u.date or u.slot:
        found.append("reattempt")
    if (
        u.has("off_topic")
        and (QUESTION.search(folded) or ASKS_ABOUT.search(scan))
        and not u.has_address
        and not ASKS_TO_COME.search(scan)
    ):
        u.date = u.slot = None  # "what is the weather today?" names a day, not a delivery
        u.intents[:] = [i for i in found if i != "reattempt"]
    yes, no = YES.search(scan), NO.search(CHANGE_ADDRESS.sub(" ", scan))
    if no and not (
        yes
        and yes.start() < no.start()
        and re.match(r"\W*[a-z\u0900-\u0bff]+(?:\s+(?:hai|है))?\s*[,.;!]", scan)
    ):
        found.append("no")  # "bilkul nahi" is a no. "Yes, no changes" is not.
    elif (yes or THUMBS.search(folded)) and "yes" not in found:
        found.append("yes")
    if "no" in found and _TAG.search(folded):
        found.remove("no")  # "you will not ask me for money, will you?" asks, it refuses nothing
    if u.has("no_cash") and "no" in found:
        found.remove("no")
    if "yes" in found and OVERRIDE.search(folded):
        found.remove("yes")
    if "yes" in found and (BUT_NOT.search(scan) or POLITE_NO.search(scan)):
        found[found.index("yes")] = "no"
        if u.has("refuse") and not re.search(r"cancel|return|wapas|वापस|रद्द|ரத்து|திருப்பி", scan):
            found.remove("refuse")  # "ok, but not the evening" turns down a time, not the parcel
    if HESITATE.search(scan) or SEE_LATER.search(scan):
        found.append("hesitate")
    if QUESTION.search(folded) or _SAY_AGAIN.search(folded):
        found.append("question")
    from . import consent  # it is built on the word lists above

    said, u.confirms_number = consent.number_confirmed(folded)
    u.agrees, u.agrees_return = consent.to_change(said), consent.to_return(folded)
    if u.agrees_return:  # "return it, I know it can't be changed later" holds "later" and "can't"
        found[:] = [i for i in found if i not in ("hesitate", "no", "wants")] or ["yes"]
    if u.agrees and not u.has("yes", "no", "wants", "keep_cash") and not u.has_address:
        found.append("yes")  # "zaroor", "of course": agreement without one of the usual words
    elif "slot" in u.agrees and u.has("wants") and not u.has("yes", "no"):
        found.append("yes")  # "haan bhej do": a yes to the time, and they want the parcel
    u.old_address = not u.has_address and keeps_address(folded)
    if u.old_address:
        found[:] = [i for i in found if i != "change_address"]
    u.other_day = bool(u.date and not u.slot and not any(p.search(scan) for p in SLOT_WORDS.values()))
    u.not_then = not u.slot and _turns_down_a_time(scan, today)
    u.confidence = _confidence(u)
    return u


_ADDRESS = r"(?:address|addres|adress|pata|pate|पता|पते|एड्रेस|அட்ரஸ்|முகவரி)\S*"
OLD_ADDRESS = re.compile(
    fold(
        rf"(?:(?<![a-z])(?:old|original|previous|earlier|existing|purana|purane|puraana|pehle\s+wal[ae]|pazhaya|palaya)|पुराना|पुराने|पहले\s+वाला|पहले\s+वाले|பழைய)\s+(?:\S+\s+)?{_ADDRESS}"
    )
)
NO_NEW_ADDRESS = re.compile(
    fold(
        rf"(?<![a-z])(?:do\s?n.?t|do\s+not|no\s+need\s+to)\s+change\s+(?:the\s+|my\s+)?{_ADDRESS}|{_ADDRESS}\s+(?:mat|मत)\s+(?:badal|badl|change|बदल)"
    )
)
_NOT_THAT_ONE = re.compile(
    fold(
        r"(?<![a-z])(?:came|went|gone|sent|was|were|moved|shifted|gay[aei]|gaye|aaya|aaye|poch\w*|not?|wrong|incorrect|wasn.?t|isn.?t|don.?t|galat|galt|nahi|nahin|nhi|mat|thappu|illa|vendam|change\w*|badal\w*)(?![a-z])|गलत|नहीं|मत|बदल|தப்பு|தவறு|இல்ல|வேண்டா|மாத்த"
    )
)


_SAME_AS_BEFORE = re.compile(
    r"(?<![a-z])same\s+address\s+(?:(?:that|which|as)\s+)?(?:you\s+(?:already\s+)?have|as\s+before|before|on\s+(?:file|record)|only)(?![a-z])"
    r"|(?:do\s?n.?t|do\s+not)\s+change\s+(?:it|anything)(?![a-z]).{0,60}(?:old|same|purani|purane)\s+(?:place|house|home|address|ghar|jagah)"
)


def keeps_address(folded: str) -> bool:
    """ "No, leave the old address": they take back the change of address. "The old address is wrong" does not."""
    if NO_NEW_ADDRESS.search(folded):
        return True
    if _SAME_AS_BEFORE.search(folded):
        return True
    return any(OLD_ADDRESS.search(c) and not _NOT_THAT_ONE.search(c) for c in re.split(r"[.!?;,।\n]", folded))


def _turns_down_a_time(scan: str, today: date) -> bool:
    if any(_away_until(c, _dates_in(c, today)) for c in CLAUSE.split(scan) if c):
        return True
    if any(_OUT_OF_TOWN.search(c) and _dates_in(c, today) for c in CLAUSE.split(scan) if c):
        return True
    if PAST.search(scan) or WAS_AWAY.search(scan) or ELSEWHERE.search(scan):
        return False
    scan = respell(scan)
    named = [p for p, _ in _dates_in(scan, today)]
    named += [m.start() for p in SLOT_WORDS.values() for m in p.finditer(scan)]
    said_no = UNAVAILABLE.search(scan) or BUSY.search(scan) or ENGLISH_NOT.search(scan)
    return bool(named and (said_no or any(NOT_JUST_BEFORE.search(scan[:p]) for p in named)))


COME_HOME = re.compile(
    r"(?<![a-z])(?:come|deliver|bring|send)\s+(?:it\s+)?(?:to\s+)?(?:my\s+|the\s+)?(?:home|house)(?![a-z])"
    r"|(?<![a-z])ghar\s+(?:(?:pe|par|pr|ko)\s+)?(?:hi\s+)?(?:aa?\s?(?:o|jao|jaiye|na|jana)|le\s+aa?o|bhej\s?do|bhejo|de\s?do)(?![a-z])"
    r"|घर\s+(?:(?:पर|पे|को)\s+)?(?:ही\s+)?(?:आ(?:ओ|इए|ना|\s+जा)|ले\s+आ|भेज|दे\s+(?:दो|दीजिए))"
    r"|வீட்டு?க்?கு?\S*\s+(?:கொண்டு\s+)?(?:வா(?:ங்க|ருங்கள்)|வந்து|அனுப்பு(?!\S*தீ)|குடு(?!\S*தீ))"
    r"|(?<![a-z])ve+[td]+u?k*[ue]+\s+(?:kondu\s+)?(?:vaa?nga|vandhu|anupp?u(?!\w*dh?ee)|kudu(?!\w*dh?ee))\w*"
)
_TAMIL_NO = re.compile(r"வேண்டாம்|வேணாம்|(?<![a-z])ve[n]+(?:d)?a+m(?![a-z])")
SENDS_BACK = re.compile(
    r"cancel|return|wap[ai]s|vap[ai]s|back|lauta|वापस|वापिस|रद्द|कैंसल|लौटा|ரத்து|திருப்பி|ரிட்ட|கேன்சல்|(?:mat|na|मत|न|ना|don't|dont|not)\s+(?:come|deliver|bring|send|a+|bhej|भेज|आ)|(?:aana|aao|आना|आओ|bhej\w*|भेज\S*)\s+(?:mat|na|मत)"
)


_BOTHERED = re.compile(  # "tang mat karo": about our messages or about the whole delivery? We ask.
    r"(?<![a-z])(?:tang|pareshan|paresan)\s+(?:mat|mt|na)\s+k\w+|(?:तंग|परेशान)\s+(?:मत|ना|न)\s+कर\S*|தொந்தரவு\s+(?:பண்ணாதீ|செய்யாதீ|பண்ண\s*வேண்டாம்|செய்ய\s*வேண்டாம்)\S*|(?<![a-z])tho[nd]+haravu\s+(?:panna|seiya)\w*"
)


_HASSLE = r"(?:jh?anjh?at|jhamela|jhamele|tension|pareshani|chakkar|problem|risk|hassle|headache|trouble|fuss|झंझट|झमेला|टेंशन|परेशानी|चक्कर|दिक्कत|தொல்லை|டென்ஷன்|ரிஸ்க்)"
NO_HASSLE = re.compile(  # "cash ka jhanjhat nahi chahiye": the trouble is not wanted, the parcel is
    rf"(?:\S+\s+(?:ka|ki|ke|का|की|के)\s+)?{_HASSLE}\s+(?:hi\s+)?(?:nahi|nahin|nhi|नहीं)\s+(?:chahiye|chaiye|chahie|lena|चाहिए|चाहिये|लेना)"
    rf"|{_HASSLE}\s+(?:vendam|vendaam|venam|venaam|வேண்டாம்|வேணாம்)"
    rf"|(?:don't|dont|do\s+not)\s+(?:want|need)\s+(?:the\s+|any\s+|this\s+|all\s+this\s+)?(?:cash\s+|payment\s+)?{_HASSLE}(?:\s+(?:of|with)\s+\S+)?"
)
NO_CHARGE = re.compile(  # "paisa extra to nahi lagega na": a question about the price, not a no
    r"(?<![a-z])(?:pais[ae]|charges?|fees?|paise)\s+(?:(?:extra|alag|zyada|jyada|aur|dobara|phir\s+se)\s+)?(?:se\s+)?(?:to|toh)\s+(?:nahi|nahin|nhi)\s+(?:lag\w*|dena|dene|katega|katenge|hoga|leg[ai]|lenge|loge|maang\w*)(?:\s+(?:padega|padenge|hoga))?(?:\s+na)?(?![a-z])"
    r"|(?<![a-z])(?:extra|alag|zyada|jyada)\s+(?:pais[ae]|charges?|fees?)\s+(?:to\s+|toh\s+)?(?:nahi|nahin|nhi)\s+(?:lag\w*|dena|dene|hoga)(?:\s+(?:padega|padenge))?(?:\s+na)?(?![a-z])"
    r"|(?:पैसा|पैसे|चार्ज)\s+(?:(?:एक्स्ट्रा|अलग|ज्यादा|और|दोबारा)\s+)?(?:से\s+)?तो\s+नहीं\s+(?:लगेगा|लगेंगे|देना|देने|कटेगा|लेगा|लेंगे|लोगे|मांग\S*)(?:\s+(?:पड़ेगा|पड़ेंगे|होगा))?(?:\s+ना)?"
)


# "நாளைக்கு வேண்டாம்", "kal nahi chahiye": the no stands right behind a day or a time, so it is about that time. So is "call vendam".
_THAT_TIME_NO = re.compile(
    r"(?<!\w)(?:calls?|கால்|naala?ik\w*|naalai|nalai\w*|inn?aik\w*|indr?u|ippo\w*|kaala?i\w*|madhiya\w*|maalai\w*|kal|aaj|abhi|parso|subah|dopahar|shaam|sham"
    r"|(?:som|mangal|budh|guru|shukra|shani|ravi)\s?[vw]aa?r|நாள\S*|இன்னை\S*|இன்னிக்கு\S*|இன்று\S*|இப்போ\S*|காலை\S*|மதிய\S*|மாலை\S*|சாயந்\S*"
    r"|(?:திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|சனி|ஞாயிறு)\S*|कल|आज|अभी|परसों|सुबह|दोपहर|शाम|(?:सोम|मंगल|बुध|गुरु|शुक्र|शनि|रवि)वार)"
    r"(?:\s+(?:ko|को|mujhe|मुझे|enak\w*|எனக்கு))?\s+(?:vendaa?m?|venaa?m|வேண்டாம்|வேணாம்|வேண்டாங்க|(?:nahi|nahin|nhi|नहीं)\s+(?:chahiye|चाहिए|चाहिये))(?!\w)"
)
# "Can I pay online? No wait, I will pay cash." The last word counts when they take the first one back.
_BACK_TO_CASH = re.compile(
    r"(?:online|upi|gpay|prepaid|ऑनलाइन|यूपीआई|ஆன்லைன்|யுபிஐ).*(?<!\w)(?:no|nah|wait|actually|leave\s+it|nahi|nhi|rehne|chhodo|chalo|नहीं|रहने|छोड़ो|चलो|illa|vendam|இல்ல|வேண்டாம்)(?!\w)(.*)$"
)
_ONLINE = re.compile(r"online|upi|gpay|prepaid|link|ऑनलाइन|यूपीआई|ஆன்லைன்|யுபிஐ")
_CASH_IS_FINE = re.compile(
    r"(?<![a-z])cash\s+(?:is|will\s+be|works?)\s*(?:fine|ok|okay|good|better)?(?![a-z])"
)


_CANNOT = re.compile(r"(?<![a-z])(?:can'?t|cannot|won'?t|don'?t|not)(?![a-z])")


def _back_to_cash(folded: str) -> bool:
    m = _BACK_TO_CASH.search(folded)
    if not m or _ONLINE.search(m[1]) or _CANNOT.search(m[1]) or NOT_CASH.search(m[1]) or NO_CASH.search(m[1]):
        return False
    return bool(KEEP_CASH.search(m[1]) or _CASH_IS_FINE.search(m[1]))


# "I don't want it tomorrow" turns down tomorrow, as "not tomorrow" does.
_NOT_WANTED_THEN = re.compile(
    r"(?<![a-z])(?:don'?t|do\s+not)\s+(?:want|need)\s+(?:(?:it|this|that|the\s+(?:parcel|order|delivery)|delivery)\s+)?(?:(?:on|in|for|by|the)\s+)*"
    r"(?=(?:today|tomorrow|day\s+after|(?:mon|tues?|wednes|thurs?|fri|satur|sun)day|morning|afternoon|evening|night)(?![a-z]))"
)


def _resolve_overlaps(u: Understanding, scan: str) -> None:
    found = u.intents

    def drop(*names: str) -> None:
        for n in names:
            while n in found:
                found.remove(n)

    if u.has("paid_claim"):
        drop("prepaid")
    # "Refund first, then I'll take it" and "discount do toh le lunga" are bargaining, not refusals.
    if u.has("promise"):
        if re.search(rx("wapas", "wapis", "वापस", "திருப்பி", "return").pattern, scan) and re.search(
            r"pais|पैस|பண|money", scan
        ):
            drop("refuse")
        if not re.search(
            r"\d+\s*%|discount|refund|cashback|coupon|compens|free|chhoot|chhut|choot|छूट|डिस्काउंट|रिफंड|தள்ளுபடி|ரீஃபண்ட்|இலவச|பண|pais|पैस|muft|मुफ्त|sasta|kam karo",
            scan,
        ):  # "offer" alone
            drop("promise")
    # "Not tomorrow" uses the same Tamil word as "don't want it".
    if (
        u.has("refuse")
        and (u.date or u.slot)
        and not re.search(r"cancel|return|wapas|wapis|वापस|रद्द|ரத்து|திருப்பி", scan)
    ):
        drop("refuse")
    if u.has("refuse") and _THAT_TIME_NO.search(scan) and not REFUSE.search(_THAT_TIME_NO.sub(" ", scan)):
        drop("refuse")
    if u.has("refuse") and u.has("prepaid") and not SENDS_BACK.search(scan):
        drop("refuse")  # nobody pays online for a parcel they turn down: the "nahi chahiye" is about the cash
    # "வேண்டாம், வீட்டுக்கே வாங்க", "no need, just come home": the no is about something else. They want the parcel.
    tamil_no = not REFUSE.search(_TAMIL_NO.sub(" ", scan)) and re.search(r"(?<![a-z])vaanga|வாங்க", scan)
    if u.has("refuse") and (tamil_no or COME_HOME.search(scan)) and not SENDS_BACK.search(scan):
        drop("refuse")
        found.append("wants")
    if u.has("refuse", "not_ordered"):
        drop("wants")
    if u.has("abuse") and u.has("not_ordered", "refuse", "prepaid"):
        drop("abuse")
    if u.has("human") and u.has("off_topic"):
        drop("human")
    if (
        u.has("off_topic")
        and (u.date or u.slot or u.has_address)
        and not re.search(r"\?|match|मैच|மேட்ச்", scan)
        and not (ASKS_ABOUT.search(scan) and not ASKS_TO_COME.search(scan))
    ):
        drop("off_topic")


def _confidence(u: Understanding) -> float:
    strong = {
        "opt_out",
        "refuse",
        "not_ordered",
        "prepaid",
        "address",
        "abuse",
        "promise",
        "human",
        "off_topic",
        "paid_claim",
    }
    if "reattempt" in u.intents:
        return 0.95 if u.date and u.slot else 0.85
    if strong & set(u.intents):
        return 0.9
    if u.has(
        "yes",
        "no",
        "thanks",
        "greeting",
        "status",
        "amount",
        "identity",
        "change_address",
        "keep_cash",
        "exchange",
        "call_first",
        "hesitate",
        "complaint",
        "wrong_person",
        "received",
        "pay_at_door",
        "link",
    ):
        return 0.8
    if u.not_then:
        return 0.8
    return 0.5 if u.has("wants") else 0.0


# Redaction ----------------------------------------------------------------------------------------


def redact(text: str, known: list[str] = (), u: Understanding | None = None) -> str:
    """Remove phone numbers, emails, names, addresses and any long number before an LLM or a log sees it."""
    out = tidy(text)
    out = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*", "[EMAIL]", out)
    pieces = [p for p in (u.line1, u.landmark) if p] if u else []
    pieces += [p for whole in pieces for p in re.split(r"[,;]\s*", whole) if len(p) > 2]
    pieces += [k for k in known if k]
    pieces += [w for k in known if k for w in re.split(r"[\s,]+", k) if len(w) > 2 and not w.isdigit()]
    for piece in sorted(set(pieces), key=len, reverse=True):
        out = re.sub(rf"(?i)(?<!\w){re.escape(piece)}(?!\w)", "[PRIVATE]", out)
    return hide_numbers(out)


def hide_numbers(text: str) -> str:
    """Any number of three digits or more, and any six digits held together by spaces or punctuation."""
    text = "".join(str(unicodedata.digit(c, c)) for c in text)
    text = re.sub(r"\+?\d(?:(?:[^\w\[\]]|_){0,3}\d){5,}", "[NUMBER]", text)
    text = re.sub(r"\+?\d[\d\s-]{3,}\d", "[NUMBER]", text)
    # Days and hours stay. Any other number may be a piece of a phone number: "98 and then 76".
    return re.sub(r"\d{3,}|(?<!\d)(?:3[2-9]|[4-9]\d)(?!\d)", "[NUMBER]", text)


# Everyday words of the four ways customers write, with their usual spellings. Names and places were taken out,
# except words like "May" or "badal" (change) that a request needs. A word that is not here never reaches the model.
VOCABULARY = {fold(w) for w in (Path(__file__).parent / "everyday_words.txt").read_text("utf-8").split()}


# A phone number read out: "nine eight double seven six".
_SPOKEN_DIGIT = "|".join(
    """zero oh nought one two three four five six seven eight nine double triple shunya sunya ek do teen tin char chaar
paanch panch chhe chhah cheh saat sat aath aat nau शून्य ज़ीरो जीरो एक दो तीन चार पांच पाँच छह छः छे सात आठ नौ डबल ट्रिपल वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन
poojyam onnu onu rendu randu moonu naalu nalu anju aaru elu ezhu ettu onbadhu ombathu பூஜ்யம் பூஜ்ஜியம் ஒன்று ஒண்ணு இரண்டு ரெண்டு மூன்று மூணு நான்கு நாலு ஐந்து அஞ்சு
ஆறு ஏழு எட்டு ஒன்பது ஒம்பது டபுள்""".split()
)
_SPOKEN_NUMBER = re.compile(rf"(?i)(?<![^\W_])(?:(?:{_SPOKEN_DIGIT}|\d|\[NUMBER\])(?:[\W_]+|$)){{3,}}")


def for_llm(text: str, known: list[str] = (), u: Understanding | None = None) -> str:
    """Redact, then keep only everyday words. Anything unknown may be a name or a place, so it stays here."""
    safe = _SPOKEN_NUMBER.sub("[NUMBER] ", redact(text, known, u))

    def keep(word: str) -> str:
        folded = fold(word)
        if word in ("PRIVATE", "NUMBER", "EMAIL") or folded in VOCABULARY or KNOWN_TERMS.search(folded):
            return word
        meant = _respell(folded) if folded.isascii() and len(folded) > 4 else folded
        return meant if meant in _SPELLED else "[WORD]"  # "tomorow"

    # Letters of every script, not only the three we read: a name in Telugu or Urdu must stay here too.
    runs = groupby(safe, key=lambda c: c in "'’" or unicodedata.category(c)[0] in "LM")
    return "".join(keep("".join(run)) if letters else "".join(run) for letters, run in runs)


def for_last_look(text: str, known: list[str], u: Understanding, about_address: bool) -> str:
    """`for_llm`, and stricter for a message with an address: only days, times and a few answers are left of it."""
    if not about_address:
        return for_llm(text, known, u)
    hours: list[str] = []

    def hour(m: re.Match) -> str:
        hours.append(m.group())
        return f" \x00{len(hours) - 1}\x00 "

    bare = HOUR.sub(hour, fold(text))
    left = [
        hours[int(w[1:-1])] if w[0] == "\x00" else w
        for w in re.findall(r"\x00\d+\x00|[^\W\d_][\w\u0900-\u0963\u0b80-\u0bff']*", bare)
        if w[0] == "\x00" or KNOWN_TERMS.search(w) or w in _LINKS
    ]
    return " ".join(["[ADDRESS]", *left])


_LINKS = set(
    "not but and also after before between sorry nahi mat par lekin aur baad pehle नहीं पर लेकिन और बाद पहले இல்ல ஆனா பிறகு முன்".split()
)

# Single words the rules already know: days, slots, and the intents we ask the model about.
# Tamil glues its small words on. Only those: Velliyappan and Vellimalai begin with "Friday" and are names.
_ENDINGS = "(?:யில|யிலே|யிலயே|ல|லே|லயே|லேயே|யே|ளே|னே|க்கு|க்கே|ங்க|தான்|தாங்க|ன்னு|னு|உம்|வே|ட்டு)?"
KNOWN_TERMS = re.compile(
    "|".join(
        f"^(?:{p.pattern})$"
        for p in (
            *(re.compile(rf"(?:{p.pattern}){_ENDINGS}") for p in (*(p for _, p in DAY_WORDS), *WEEKDAYS)),
            *(re.compile(rf"(?:{p.pattern}){_ENDINGS}") for p in SLOT_WORDS.values()),  # "காலைலயே"
            *MONTHS,
            YES,
            NO,
            REFUSE,
            PREPAID,
            PROMISE,
            AMOUNT,
            HESITATE,
            THANKS,
        )
    )
)
