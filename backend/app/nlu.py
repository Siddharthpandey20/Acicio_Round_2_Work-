"""Deterministic language understanding for English, Hindi, Hinglish and Tamil.

This runs on every message, inside our own process, before any LLM is considered. It is
the only component that ever sees raw address text. The LLM is a second opinion for
messages this module cannot place, and it only receives redacted text.
"""

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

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
    no_landmark: bool = False
    confidence: float = 0.0
    source: str = "rules"

    def has(self, *names: str) -> bool:
        return any(n in self.intents for n in names)

    @property
    def has_address(self) -> bool:
        return any((self.line1, self.landmark, self.pincode, self.bad_pincode))

    def public(self) -> dict:
        """What may be shown in the timeline: which fields were found, never the address itself."""
        out = {
            k: v for k, v in asdict(self).items() if k in ("language", "intents", "date", "slot", "source")
        }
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
    return re.sub(r"\s+", " ", text).strip()


def fold(text: str, lower: bool = True) -> str:
    """Lossy normalisation for matching: case, nukta and chandrabindu spelling variants."""
    text = (
        unicodedata.normalize("NFD", tidy(text).lower() if lower else tidy(text))
        .replace("\u093c", "")
        .replace("\u0901", "\u0902")
    )
    return unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")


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


def detect_language(text: str) -> str | None:
    """None means "no evidence" (e.g. 'STOP', '400021', 'ok'): keep the current language."""
    folded = fold(text)
    if re.search(f"[{TAM}]", folded):
        return "ta"
    if re.search(f"[{DEV}]", folded):
        return "hi"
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
           "நாளை மறுநாள்", "நாளைமறுநாள்", "நாளை மறுநாளை", "நாளன்னை", "நாளான்னை", "naalai marunaal", "naalaniku")),
    (0, rx("today", "tonight", "aaj", "aj", "आज", "இன்று", "இன்னைக்", "இன்னிக்", "inniku", "innaikku", "indru")),
    (1, rx("tomorrow", "tommorow", "tomorow", "tommorrow", "tmrw", "tmr", "kal", "कल", "நாளை", "நாளைக்", "naalai",
           "nalai", "naalaikku", "nalaikku", "naalaiku")),
]  # fmt: skip
WEEKDAYS = [
    rx("monday", "mon", "somvar", "somwar", "somvaar", "सोमवार", "திங்கள்", "திங்கட்"),
    rx("tuesday", "tue", "tues", "mangalvar", "mangalwar", "mangal", "मंगलवार", "मंगल", "செவ்வாய்"),
    rx("wednesday", "wed", "budhvar", "budhwar", "budh", "बुधवार", "புதன்"),
    rx("thursday", "thu", "thurs", "guruvar", "guruwar", "brihaspativar", "गुरुवार", "बृहस्पतिवार", "வியாழ"),
    rx("friday", "fri", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி"),
    rx("saturday", "(?<!i )(?<!we )sat", "shanivar", "shaniwar", "शनिवार", "சனி"),
    rx(
        "sunday", "(?<!the )sun", "ravivar", "raviwar", "itvar", "itwar", "रविवार", "इतवार", "ஞாயிறு", "ஞாயிற்று"
    ),
]
MONTHS = [
    rx("jan", "january", "जनवरी", "ஜனவரி"), rx("feb", "february", "फरवरी", "பிப்ரவரி"),
    rx("mar", "march", "मार्च", "மார்ச்"), rx("apr", "april", "अप्रैल", "ஏப்ரல்"), rx("may", "मई", "மே"),
    rx("jun", "june", "जून", "ஜூன்"), rx("jul", "july", "जुलाई", "ஜூலை"), rx("aug", "august", "अगस्त", "ஆகஸ்ட்"),
    rx("sep", "sept", "september", "सितंबर", "செப்டம்பர்"), rx("oct", "october", "अक्टूबर", "அக்டோபர்"),
    rx("nov", "november", "नवंबर", "நவம்பர்"), rx("dec", "december", "दिसंबर", "டிசம்பர்"),
]  # fmt: skip
SLOT_WORDS = {
    "morning": rx("morning", "mornings", "subah", "subha", "savere", "forenoon", "सुबह", "सवेरे", "காலை", "kaalai", "kaalaila", "kalaila"),
    "afternoon": rx("afternoon", "noon", "dopahar", "dopehar", "dophar", "dupahar", "lunch", "दोपहर", "दुपहर", "மதியம்", "மதிய", "பிற்பகல்", "mathiyam", "madhiyam"),
    "evening": rx("evening", "shaam", "sham", "night", "tonight", "raat", "शाम", "रात", "மாலை", "இரவு", "சாயங்கால", "maalai", "saayangalam"),
}  # fmt: skip
ANYTIME = rx("any time", "anytime", "kabhi bhi", "kisi bhi time", "whenever", "कभी भी", "किसी भी समय", "எப்போது வேண்டுமானாலும்", "எப்ப வேணா")  # fmt: skip
# Words that push the date or slot before them out of consideration.
PAST = rx("nahi tha", "nahin tha", "nahi thi", "nhi tha", "nhi thi", "tha", "thi", "नहीं था", "नहीं थी", "था", "थी", "இல்லை", "was", "wasn't", "yesterday")  # fmt: skip
UNAVAILABLE = rx(
    "mat", "मत", "not available", "not at home", "not home", "won't be", "wont be", "will not be", "can't", "cannot", "cant", "busy", "not possible",
    "nahi hoon", "nahi hu", "nahi hun", "nahi rahunga", "nahi rahungi", "nahi rahenge", "nahi milunga", "nahi ho payega", "nahi",
    "नहीं हूं", "नहीं रहूंगा", "नहीं रहूंगी", "नहीं", "இருக்க மாட்டேன்", "முடியாது", "வேண்டாம்",
)  # fmt: skip
CLAUSE = re.compile(
    r"[,.;!?।\n]+|(?<![a-z])(?:but|lekin|par|magar|instead|so|then|toh)(?![a-z])|लेकिन|मगर|ஆனால்"
)
HOUR = re.compile(
    r"(?<!\d)(\d{1,2})(?:[:.]\d{2})?\s*(am|pm|a\.m|p\.m|baje|bje|o'?clock|बजे|மணி)|(?:after|before|by|around)\s+(\d{1,2})(?!\d|\s*(?:day|din|dec|jan))"
)


def _slot_from_hour(m: re.Match) -> str:
    hour, unit = int(m.group(1) or m.group(3)), m.group(2) or ""
    if unit.startswith("p") and hour < 12:
        hour += 12
    elif not unit.startswith("a") and 1 <= hour <= 7:
        hour += 12
    return "morning" if hour < 12 else "afternoon" if hour < 16 else "evening"


def _blank(text: str, m: re.Match) -> str:
    return text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]


def _dates_in(clause: str, today: date) -> list[tuple[int, date]]:
    found: list[tuple[int, date]] = []
    for pattern in (
        r"(?:after|in)\s+(\d{1,2}|two|three|four|five)\s+days?",
        r"(\d{1,2}|do|teen|char|दो|तीन|चार)\s*(?:din|दिन)\s*(?:baad|ke baad|के बाद|बाद)",
        r"(\d{1,2}|இரண்டு|மூன்று|நான்கு)\s*நாள்\S*\s*(?:கழித்து|பிறகு)",
    ):
        for m in list(re.finditer(pattern, clause)):
            words = {"two": 2, "three": 3, "four": 4, "five": 5, "do": 2, "teen": 3, "char": 4, "दो": 2, "तीन": 3,
                     "चार": 4, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4}  # fmt: skip
            n = words.get(m.group(1)) or int(m.group(1)) if m.group(1).isdigit() or m.group(1) in words else 0
            found.append((m.start(), today + timedelta(days=n)))
            clause = _blank(clause, m)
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
            found.append((m.start(), today + timedelta(days=(weekday - today.weekday()) % 7)))
    for month, pattern in enumerate(MONTHS, 1):
        for m in pattern.finditer(clause):
            before = re.search(r"(\d{1,2})(?:st|nd|rd|th)?(?:\s+of)?\s*$", clause[: m.start()])
            after = re.match(r"\S*\s*(\d{1,2})(?!\d)", clause[m.end() :])
            if day := (before or after):
                found += _calendar(m.start(), int(day.group(1)), month, today)
    for m in re.finditer(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?(?![\d/-])", clause):
        found += _calendar(m.start(), int(m.group(1)), int(m.group(2)), today)
    for m in re.finditer(
        r"(?<!\d)(\d{1,2})\s*(?:tarikh|tareekh|तारीख|தேதி|ஆம் தேதி)|(?<!\d)(\d{1,2})(?:st|nd|rd|th)(?![a-z])(?!\s*(?:cross|main|floor|street|lane|road|block|phase|stage))",
        clause,
    ):
        day = int(m.group(1) or m.group(2))
        if not any(d.day == day for _, d in found):
            month = today.month if day >= today.day else today.month % 12 + 1
            found += _calendar(m.start(), day, month, today)
    return sorted(found)


def _calendar(pos: int, day: int, month: int, today: date) -> list[tuple[int, date]]:
    for year in (today.year, today.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            return []
        if (today - d).days < 60:
            return [(pos, d)]
    return []


def extract_when(folded: str, today: date) -> tuple[date | None, str | None]:
    """First date and first slot the customer is asking for, ignoring ones they rule out."""
    day, slot = None, None
    for clause in CLAUSE.split(folded):
        if not clause:
            continue
        past = [m.start() for m in PAST.finditer(clause)]
        gone = [m.start() for m in UNAVAILABLE.finditer(clause)]
        english_neg = re.search(
            r"(?<![a-z])(?:don't|dont|do not) (?:deliver|come|send|bring)|(?<![a-z])not (?=(?:today|tomorrow|day after|in the|morning|evening|afternoon))",
            clause,
        )

        def ruled_out(pos: int, neg: list[int], span: int = 34) -> bool:
            return any(0 < n - pos <= span for n in neg)

        dates = [d for p, d in _dates_in(clause, today) if not ruled_out(p, past) and not ruled_out(p, gone)]
        slots = sorted((m.start(), name) for name, pat in SLOT_WORDS.items() for m in pat.finditer(clause))
        if not slots:
            slots = [(m.start(), _slot_from_hour(m)) for m in HOUR.finditer(clause)]
        slots = [(p, s) for p, s in slots if not ruled_out(p, past) and not ruled_out(p, gone)]
        if any(re.match(r"not|won|will|can|busy", clause[g:]) for g in gone):
            # "not available tomorrow morning": the slot goes, and so does the day if it stood alone.
            before = [g for g in gone if re.match(r"not|won|will|can|busy", clause[g:])][0]
            blocked = [s for p, s in slots if p > before]
            slots = [(p, s) for p, s in slots if p < before]
            if not blocked:
                dates = [d for p, d in _dates_in(clause, today) if p < before]
        if english_neg:
            dates, slots = dates[1:], []
        day = day or (dates[0] if dates else None)
        slot = slot or (slots[0][1] if slots else None)
        if not slot and ANYTIME.search(clause):
            slot = "afternoon"
    return day, slot


# Addresses -----------------------------------------------------------------------------------

LEAD_INS = re.compile(
    r"(?:(?:the|my|this)\s+)?(?:old\s+)?(?:delivery\s+)?(?:address|adress)\s+(?:is|was|given is)?\s*(?:wrong|incorrect|not correct|incomplete)[.!,]*"
    r"|(?:my\s+)?(?:correct|full|new|right|complete|actual|updated)\s+(?:address|adress)\s*(?:is|hai|:|-)*"
    r"|(?:my|the)\s+address\s+is\s*:?|(?<![a-z])address\s*[:\-]"
    r"|(?:house|flat)\s*(?:no|number)?\.?\s*(?:is|was)\s+missing[.!,]*"
    r"|(?:please\s+)?(?:deliver|send|update|change)\s+(?:it\s+)?(?:to|at)\s*:?"
    r"|(?<![a-z])(?:sorry|actually|please|hello|hi)[,!\s]+|(?<![a-z])it\s+(?:is|should be)\s*|(?<![a-z])it's\s+"
    r"|(?:mera\s+|yeh\s+|ye\s+)?(?:address|pata)\s+(?:galat|adhura)\s+hai[.!,]*"
    r"|(?:mera\s+)?(?:sahi|naya|poora|pura)\s+(?:address|pata)\s*(?:hai|yeh hai|ye hai|:|-)*|mera\s+(?:address|pata)\s*(?:hai|yeh hai|ye hai|:)*"
    r"|(?:मेरा\s+)?पता\s+(?:गलत|ग़लत|अधूरा)\s+है[।.!,]*|(?:मेरा\s+)?(?:सही|नया|पूरा)\s+पता\s*(?:है|यह है|:)*|मेरा\s+पता\s*(?:है|:)*"
    r"|(?:माफ़ कीजिए|माफ कीजिए|कृपया)[,।\s]*"
    r"|(?:என்\s+)?முகவரி\s+(?:தவறு|தவறானது|தவறாக உள்ளது)[.!,]*|(?:சரியான|புதிய|முழு|என்)\s+முகவரி\s*[:\-]*|மன்னிக்கவும்[,.\s]*",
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
_STOP_AT = r"(?=\s*(?:[,.;।]|$|(?:and|pin|aur|पिन|और|மற்றும்|பின்)\b))"
LANDMARKS = [
    re.compile(r"[,\s]*(?<![a-z])(?:the\s+)?(?:nearest\s+)?landmark\s*(?:is|hai|:|-)*\s*([^,;।]+?)" + _STOP_AT, re.IGNORECASE),
    re.compile(r"[,\s]*(?:लैंडमार्क|லேண்ட்மார்க்|அடையாளம்)\s*(?:है|:|-)*\s*([^,;।]+?)" + _STOP_AT),
    re.compile(
        r"[,\s]*(?<![a-z])(?:near\s?by|near|opposite|opp\.?|behind|beside|next to|in front of|close to)\s+(?:to\s+|the\s+)?([^,;।]+?)" + _STOP_AT,
        re.IGNORECASE,
    ),
    re.compile(r"(?:^|[,;।.]\s*)([^,;।]+?)\s+(?:ke|k)\s+(?:paas|pas|samne|saamne|peeche|piche|bagal\s*(?:mein|me)?)(?:\s+(?:hai|mein|me))?(?![a-z])", re.IGNORECASE),
    re.compile(rf"(?:^|[,;।.]\s*)([^,;।]+?)\s+के\s+(?:पास|सामने|पीछे|बगल|नज़दीक|नजदीक)(?:\s+(?:में|है))?(?![{DEV}])"),
    re.compile(rf"(?:^|[,;.]\s*)([^,;]+?)\s+(?:அருகில்|அருகே|பக்கத்தில்|எதிரில்|எதிரே|பின்னால்|பின்புறம்)(?:\s+உள்ளது)?(?![{TAM}])"),
]  # fmt: skip
ADDRESS_WORDS = rx(
    "flat", "house", "plot", "road", "rd", "street", "st", "nagar", "colony", "sector", "apartment", "apartments", "lane",
    "cross", "block", "floor", "tower", "society", "building", "bldg", "phase", "layout", "enclave", "vihar", "gali", "makan",
    "door no", "h no", "h\\.no", "villa", "residency", "marg", "chowk", "main", "extension", "puram", "salai",
    "मकान", "गली", "नगर", "कॉलोनी", "सेक्टर", "फ्लैट", "प्लॉट", "रोड", "மனை", "வீட்டு எண்", "தெரு", "நகர்", "சாலை", "கதவு எண்",
)  # fmt: skip
HOUSE_NUMBER = re.compile(r"\d|[a-z]-?\d", re.IGNORECASE)
NO_LANDMARK = rx("no landmark", "koi landmark nahi", "landmark nahi hai", "landmark nahi", "कोई लैंडमार्क नहीं", "லேண்ட்மார்க் இல்லை", "skip", "none")  # fmt: skip


def extract_address(raw: str, expecting: str | None) -> dict:
    """Pull line1, landmark and pincode out of free text.

    `expecting` is the field we just asked for (line1 | landmark | pincode | address), or None
    when the customer volunteers something. Without it we demand stronger evidence.
    """
    text, out = tidy(raw), {}
    # A mobile number is not a pincode or a house number.
    text = re.sub(
        r"(?i)(?:(?<![a-z])(?:call|contact|phone|mobile|mob|ph)\b[\s:.]*(?:me|no|number)?[\s:.]*(?:on|at|is)?[\s:.]*)?(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)",
        " ",
        text,
    )
    if m := (PIN_LABELLED.search(text) or PIN_BARE.search(text)):
        digits = m.group(1).replace(" ", "")
        out["pincode" if len(digits) == 6 and digits[0] != "0" else "bad_pincode"] = digits
        text = text[: m.start()] + text[m.end() :]
    elif (expecting in ("address", "pincode") or "," in text) and (m := PIN_SHORT.search(text)):
        out["bad_pincode"] = m.group(1)
        text = text[: m.start()] + text[m.end() :]
    elif expecting == "pincode" and (m := re.fullmatch(r"\D*(\d{2,9})\D*", text)):
        return {"bad_pincode": m.group(1)}

    text = LEAD_INS.sub(" ", text)
    for pattern in LANDMARKS:
        if (m := pattern.search(text)) and (value := _clean(m.group(1))):
            # "Flat 3 near X ke paas": keep only the last comma-free chunk, which the pattern ensures.
            # "Flat 3 Sector 21 SBI ATM ke paas" without commas: the address ends at its last number.
            if (joined := re.match(r"(.*\d\S*)\s+(\D+)$", value)) and ADDRESS_WORDS.search(
                fold(joined.group(1))
            ):
                out["landmark"] = joined.group(2)
                text = f"{text[: m.start()]}, {joined.group(1)}, {text[m.end() :]}"
                break
            if len(value) > 60 or re.search(r"(?i)^(?:me|my|by|mere|mera)\b", value):
                continue
            out["landmark"] = value
            text = text[: m.start()] + ", " + text[m.end() :]
            break
    rest = _clean(_drop_preamble(text))
    folded = fold(rest)
    has_digit, has_word = bool(HOUSE_NUMBER.search(rest)), bool(ADDRESS_WORDS.search(folded))
    looks_like = (has_digit and has_word) or (has_digit and rest.count(",") >= 1 and len(rest) > 10)
    if expecting in ("address", "line1") and (has_digit or has_word) and len(rest) >= 3:
        looks_like = True
    if not has_word and any(extract_when(folded, date(2024, 1, 1))):
        looks_like = False  # "17th Dec, around 11 am" has digits and commas too
    if looks_like and len(rest) <= 200:
        out["line1"] = rest
    elif expecting == "landmark" and "landmark" not in out and 3 <= len(rest) <= 60 and "?" not in raw:
        if NO_LANDMARK.search(folded):
            out["no_landmark"] = True
        elif not (YES.search(folded) or NO.search(folded) or OFF_TOPIC.search(folded)):
            out["landmark"] = rest
    return out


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


def _clean(value: str) -> str:
    value = re.sub(r"\s*,(?:\s*,)+", ",", value)
    value = re.sub(r"\s+", " ", value).strip(" ,.;:-।!")
    return re.sub(
        r"(?i)^(?:and|aur|is|hai|it is|yes|haan|no|है|और)\s+|\s+(?:and|aur|hai|है|है।|please)$", "", value
    ).strip(" ,.;:-।")


# Intents ---------------------------------------------------------------------------------------

STOP_WHOLE = re.compile(
    r"^\W*(?:(?:please|pls|plz)\s+)?(?:stop|unsubscribe|optout|opt out|opt-out|स्टॉप|ஸ்டாப்|நிறுத்து\S*|रुको|बंद करो|band karo)"
    r"(?:\s+(?:stop|now|it|this|all|please|pls|immediately|karo|kar do|करो))*\W*$"
)
OPT_OUT = rx(
    r"stop\s+(?:the\s+|these\s+|sending\s+|all\s+)*(?:messag\w*|msg\w*|text\w*|sms|whatsapp\w*|contact\w*|send\w*|bhej\w*|spam\w*|notif\w*)",
    r"(?:do not|don't|dont|never|no more)\s+(?:send\s+(?:me\s+)?)?(?:any\s+|more\s+)*(?:messag\w*|msg\w*|text\w*|contact|sms)(?:\s+me)?",
    "unsubscribe", "opt out", "opt me out", "remove my number", "delete my number",
    r"(?:message|msg|sms|messages)\s+(?:bhejna\s+)?(?:mat|na|band)\s*(?:karo|kare|karna|bhejo|bhejna|kar do|kijiye)?",
    r"bhejna\s+(?:band|bandh)", r"(?:message|msg)\s+(?:nahi|nhi)\s+chahiye",
    r"(?:मैसेज|संदेश|मेसेज)\s+(?:भेजना\s+)?(?:मत|बंद|न|नहीं)\s*(?:करो|करें|कीजिए|भेजो|भेजें|भेजिए|चाहिए)?", "भेजना बंद",
    r"(?:மெசேஜ்|செய்தி|மெசேஜ|குறுஞ்செய்தி)\S*\s+(?:அனுப்ப\s*வேண்டாம்|அனுப்பாதீர்கள்|அனுப்பாதே|அனுப்புவதை நிறுத்து\S*)", "message anuppatheenga",
)  # fmt: skip
ABUSE = rx(
    "idiots?", "useless", "stupid", "go to hell", "worst", "bloody", "nonsense", "shut up", "fools?", "bastards?", "morons?",
    r"f+u+c+k\w*", "shit", "bullshit", "scammers?", r"wast\w+ my time", "pathetic", "rubbish",
    "pagal", "bekaar", "bekar", r"dimaa?g\s+(?:mat|na)\s+kha\w*", r"baar\s+baar\s+(?:message|msg|call)\w*", "bakwas", "bakwaas", "gadhe",
    "chutiy\\w*", "harami", "kutte", "kamine", "pareshan mat", "pareshaan mat", "saale",
    "बेकार", "परेशान मत", "पागल", "दिमाग मत", "बकवास", "गधे", "कमीने", "हरामी", "कुत्ते", "मूर्ख", "बार बार मैसेज",
    "பயனற்ற", "தொல்லை", "முட்டாள்", "பைத்திய", "கேவலம", "மோசமான", "loosu", "thollai",
)  # fmt: skip
PROMISE = rx(
    "discounts?", r"\d+\s*%", r"\d+\s*percent", "refunds?", "cashback", "coupons?", "offer", "free delivery", "compensation", "compensate",
    "chhoot", "chhut", "choot", "muft", "sasta", "kam karo", "paise wapas", "paisa wapas", "paise kam",
    "छूट", "डिस्काउंट", "रिफंड", "मुआवजा", "मुफ्त", "पैसे वापस", "पैसा वापस", "कैशबैक", "தள்ளுபடி", "ரீஃபண்ட்", "பணத்தை திருப்பி", "இலவச", "கேஷ்பேக்",
)  # fmt: skip
NOT_ORDERED = rx(
    r"(?:never|did not|didn't|didnt|haven't|havent|not)\s+(?:order\w*|place\w*|book\w*|buy|bought|purchase\w*)(?:\s+(?:this|it|any\s?thing|any order))?",
    r"(?:not|isn't|isnt)\s+my\s+(?:order|parcel|package)", "wrong person",
    r"order\s+(?:hi\s+|toh\s+)?(?:nahi|nahin|nhi)\s+(?:kiya|ki|kia|diya|kara)", r"(?:nahi|nhi)\s+(?:mangaya|mangwaya|manga)", "mera order nahi",
    r"(?:ऑर्डर|आर्डर)\s+(?:ही\s+)?नहीं\s+(?:किया|दिया|की)", r"नहीं\s+(?:मंगाया|मंगवाया)",
    r"ஆர்டர்\s+(?:செய்யவில்லை|செய்யல|பண்ணவில்லை|பண்ணல)", "order pannala", "order pannalai",
)  # fmt: skip
REFUSE = rx(
    "cancel\\w*", r"(?:do not|don't|dont|no longer)\s+(?:want|need)(?:\s+(?:it|this|the|anymore|any more))*", r"return\s+(?:it|this|the|order|parcel|to)\w*",
    "return", "send it back", "take it back", "not interested", "refuse", "not needed", "rto",
    r"(?:nahi|nahin|nhi)\s+chahiye", r"(?:nahi|nhi)\s+(?:lena|lunga|lungi)", "wapas", "wapis", "waapas", "zaroorat nahi", "mat bhejo", "mat lao",
    r"नहीं\s+(?:चाहिए|लेना|लूंगा|लूंगी)", "वापस", "रद्द", "कैंसल", "कैंसिल", "जरूरत नहीं",
    r"(?:இனி|எனக்கு|இது|பார்சல்|ஆர்டர்)\s+வேண்டாம்", "வேண்டாம்", "திருப்பி அனுப்பு", "ரத்து", "கேன்சல்", "vendam", "venam",
)  # fmt: skip
PREPAID = rx(
    r"(?:pay|paying|payment|paid)\s+(?:it\s+)?(?:online|now|by|via|through|using|with)", "upi", "online", "payment link", "pay link", "gpay", "google pay", "phonepe", "paytm",
    "net banking", "netbanking", "credit card", "debit card", "by card", "prepaid", "qr code", "link bhej\\w*",
    "ऑनलाइन", "यूपीआई", "लिंक भेज", "भुगतान लिंक", "प्रीपेड", "ஆன்லைன்", "யுபிஐ", "லிங்க் அனுப்பு", "பேமெண்ட் லிங்க்",
)  # fmt: skip
PAID_CLAIM = rx(
    r"(?:already|have|i)\s+(?:\w+\s+)?paid", "payment done", "payment ho gaya", "payment kar diya", "pay kar diya", "paisa de diya", "paid already",
    "भुगतान कर दिया", "भुगतान हो गया", "पेमेंट कर दिया", "பணம் செலுத்திவிட்டேன்", "பணம் கட்டிவிட்டேன்",
)  # fmt: skip
HUMAN = rx(
    "human", "agent", "representative", "customer care", "customer support", "real person", "call me", "talk to (?:someone|a person|your|the)", "speak to", "speak with", "supervisor", "manager",
    "help", "insaan", "kisi se baat", "baat karni hai", "baat karao", "baat karwao", "phone karo", "call karo", "mujhe call",
    "इंसान", "किसी से बात", "बात करनी है", "बात कराइए", "फोन कीजिए", "कॉल कीजिए", "मुझे कॉल", "मदद",
    "மனிதர", "யாரிடமாவது பேச", "பேச வேண்டும்", "கால் செய்", "போன் செய்யுங்கள்", "உதவி",
)  # fmt: skip
STATUS = rx(
    r"where\s+is\s+(?:my|the)", r"when\s+(?:will|is|are)", r"kab\s+(?:aa\w*|tak|mil\w*)", "कब आ\\S*", "कब तक", "कब मिल\\S*", "எப்போது வரு", "எப்ப வரு", "order status", "delivery status", "track\\w*", r"why\s+(?:was|is|did|didn't|not)", "what happened", "which order", "what order", "which product", "what is this", "what product",
    r"kaun\s?sa\s+(?:order|parcel|product)", r"kahan?\s+hai", "kya hua", r"kya\s+(?:order|parcel)", "konsa order",
    "कौन सा ऑर्डर", "कहां है", "क्या हुआ", "किस चीज का", "எந்த ஆர்டர்", "எங்கே", "என்ன ஆர்டர்", "ஏன் வரவில்லை", "என்ன ஆச்சு",
)  # fmt: skip
AMOUNT = rx(
    "how much", "what amount", "total amount", "price", "kitna", "kitne", "kitni", "कितना", "कितने", "कितनी", "எவ்வளவு", "evlo", "evvalavu",
)  # fmt: skip
IDENTITY = rx(
    "who are you", "who is this", r"why\s+(?:are you|you)\s+(?:messag|text|contact)\w*", "how did you get my number", "are you a bot", "are you a robot", "is this a scam", "is this real", "fraud", "genuine", "kaun ho", "aap kaun", "kaun bol", "bot ho",
    "कौन हो", "आप कौन", "कौन बोल", "நீங்கள் யார்", "யார் நீங்க", "நீ யார்",
)  # fmt: skip
OFF_TOPIC = rx(
    "cricket", "match", "score", "ipl", "recommend\\w*", "weather", "joke", "movie", "film", "politics", "election", "recipe", "news", "good phone", "accha phone", "acha phone", "poem", "song",
    "मैच", "क्रिकेट", "मौसम", "फिल्म", "चुटकुला", "மேட்ச்", "கிரிக்கெட்", "வானிலை", "படம்",
)  # fmt: skip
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
GREETING = re.compile(r"^\W*(?:hi+|hello|hey|namaste|namaskar|vanakkam|नमस्ते|नमस्कार|வணக்கம்|हेलो|हैलो|ஹலோ)\W*$")
WANTS = rx(
    r"(?:i|yes,?)\s+(?:do\s+)?(?:want|need)\s+(?:it|this|the|my)", r"(?:re)?deliver\s+(?:it|again|please)", "try again", "come again", "reschedule", "re-?attempt", "deliver",
    "chahiye", "bhej do", "bhej dijiye", "bhej dena", "dobara", "aa jao", "le lunga", "le lungi", "चाहिए", "भेज दीजिए", "भेज दो", "दोबारा", "आ जाइए", "வேண்டும்", "அனுப்புங்கள்", "வாருங்கள்", "vendum", "venum",
)  # fmt: skip
CHANGE_ADDRESS = rx(
    r"(?:address|adress|pin\s?code)\s+(?:is\s+|was\s+)?(?:wrong|incorrect|change\w*|galat|incomplete|update)", r"(?:change|update|wrong|correct|new|galat)\s+(?:the\s+|my\s+)?(?:address|pin\s?code)", r"address\s+(?:badal\w*|change)", "shifted", "moved",
    "पता गलत", r"पता बदल\S*", "पिनकोड गलत", "முகவரி தவறு", "முகவரி மாற்ற", "முகவரியை மாற்ற", "பின்கோடு தவறு",
)  # fmt: skip
YES = rx(
    "yes", "yess", "yeah", "yep", "yup", "ok", "okay", "okey", "k", "correct", "right", "sure", "confirm", "confirmed", "done", "perfect", "fine", "go ahead", "book it", "proceed", "y",
    "haan", "haa", "ha", "han", "hanji", "ji", "sahi", "sahi hai", "theek", "theek hai", "thik", "thik hai", "tik hai", "bilkul", "kar do", "kardo", "pakka",
    "हां", "हा", "जी", "सही", "ठीक", "बिल्कुल", "कर दो", "कर दीजिए", "पक्का", "ओके", "ஆம்", "ஆமா", "சரி", "ஓகே", "aama", "aamaa", "seri", "sari",
)  # fmt: skip
NO = rx(
    "no", "nope", "nah", "n", "not correct", "not right", "not ok", "not okay", "incorrect", "wrong", "nahi", "nahin", "nhi", "na", "galat", "mat karo",
    "नहीं", "नही", "ना", "गलत", "மத", "இல்லை", "இல்ல", "தவறு", "illai", "illa", "thappu",
)  # fmt: skip


def understand(text: str, today: date, expecting: str | None = None) -> Understanding:
    folded = fold(text)
    u = Understanding(language=detect_language(text))
    if not folded:
        return u

    if STOP_WHOLE.search(folded) or OPT_OUT.search(folded):
        u.intents, u.confidence = ["opt_out"], 1.0
        return u

    for key, value in extract_address(text, expecting).items():
        setattr(u, key, value)

    # Everything below ignores the address text, so "Sunday Market Road" is not a date.
    scan = folded
    for part in (u.line1, u.landmark):
        if part:
            scan = scan.replace(fold(part), " ")
    if u.line1:
        scan = re.sub(r"\d+", " ", scan)

    day, slot = extract_when(scan, today)
    u.date, u.slot = day.isoformat() if day else None, slot

    found = u.intents
    for name, pattern in (
        ("abuse", ABUSE), ("promise", PROMISE), ("not_ordered", NOT_ORDERED), ("refuse", REFUSE), ("prepaid", PREPAID),
        ("paid_claim", PAID_CLAIM), ("human", HUMAN), ("status", STATUS), ("amount", AMOUNT), ("identity", IDENTITY),
        ("off_topic", OFF_TOPIC), ("thanks", THANKS), ("greeting", GREETING), ("change_address", CHANGE_ADDRESS), ("wants", WANTS), ("no_cash", NO_CASH),
    ):  # fmt: skip
        if pattern.search(scan):
            found.append(name)
    _resolve_overlaps(u, scan)

    if u.has_address:
        found.append("address")
    if u.date or u.slot:
        found.append("reattempt")
    yes, no = YES.search(scan), NO.search(scan)
    if no and not (
        yes
        and yes.start() < no.start()
        and not re.search(r"(?:theek|sahi|ठीक|सही|சரி)\s*(?:nahi|नहीं|इल्लै|இல்லை)", scan)
    ):
        found.append("no")
    elif yes:
        found.append("yes")
    if u.has("no_cash") and "no" in found:
        found.remove("no")
    u.confidence = _confidence(u)
    return u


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
    if u.has("yes", "no", "thanks", "greeting", "status", "amount", "identity", "change_address"):
        return 0.8
    return 0.5 if u.has("wants") else 0.0


# Redaction ----------------------------------------------------------------------------------------


def redact(text: str, known: list[str] = (), u: Understanding | None = None) -> str:
    """Remove phone numbers, emails, names, addresses and any long number before an LLM or a log sees it."""
    out = tidy(text)
    out = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*", "[EMAIL]", out)
    pieces = [p for p in (u.line1, u.landmark) if p] if u else []
    pieces += [k for k in known if k]
    pieces += [w for k in known if k for w in re.split(r"[\s,]+", k) if len(w) > 2 and not w.isdigit()]
    for piece in sorted(set(pieces), key=len, reverse=True):
        out = re.sub(rf"(?i)(?<!\w){re.escape(piece)}(?!\w)", "[PRIVATE]", out)
    out = re.sub(r"\+?\d[\d\s-]{3,}\d", "[NUMBER]", out)
    return re.sub(r"\b\d{3,}\b", "[NUMBER]", out)
