"""Is this reply a plain yes, and nothing else?

The whole reply has to be made of complete agreeing phrases, in order. A list of allowed words is not enough:
"I don't want my order to return" and "OK, is my order cancelled" are built from the same words as a yes.
Whatever does not fit is not refused, it is asked again. A return cannot be undone, so its grammar is the shorter one.
"""

import re

from . import nlu

_YES = r"""yes+|yea|yeah|yep|yup|yas|ys|y|ok+|okay|okey|okie|oky|k|correct|right|sure(?: thing)?|confirm(?:ed)?|done|perfect|fine|great|cool|super|alright|all right|absolutely
|definitely|of course|agreed|noted|proceed|go ahead|haa+n?|ha|han|hn|hanji|haanji|hnji|ji|sahi|theek|thik|tik|bilkul|pakka|zaroor|zarur|jaroor|badhiya|chalega|ya+|final
|aama+|ama|aamaam|aamam|aamanga|amanga|seri|sari|seringa|kandippa|done hai|1000? ?(?:%|percent)(?: sure)?|yes it is|i (?:confirm|agree|understand|know)|i am sure|i'?m sure
|हां|हा|जी|सही|ठीक|बिल्कुल|बिलकुल|हांजी|पक्का|ओके|चलेगा|कन्फर्म|जरूर|बढिया|ஆம்|ஆமா|ஆமாம்|ஆமாங்க|சரி|சரிங்க|ஓகே|கன்ஃபர்ம்|கன்பார்ம்|கண்டிப்பா|கண்டிப்பாக|நல்லது"""
_FITS = r"""(?:it is|it's|its|that is|that's|thats|this is|that time is|this time is) (?:correct|right|fine|ok|okay|perfect|confirmed)
|(?:ekdum |bilkul |yahi |ye |yeh )?(?:sahi|theek|thik|tik|ok|pakka|final|confirm|fine|correct) (?:hai|h|he|rahega)|(?:एकदम |बिल्कुल |यही |यह |ये )?(?:सही|ठीक|पक्का) (?:है|रहेगा)|ekdum sahi|एकदम सही
|sariya iru\w+|சரியா(?:க)? இருக்கு|சரிதான்|சரி தான்"""
_POLITE = r"""please|pls|plz|sir|madam|ma'?am|mam|bro|bhai|bhaiya|bhaiyya|sar|thanks|thank you|thank u|thx|so much|a lot|very much|dhanyavad|dhanyawad|shukriya|da
|धन्यवाद|शुक्रिया|कृपया|प्लीज|सर|நன்றி|தயவுசெய்து|சார்"""
_DO = r"""do it|do that|do so|do the needful|go ahead with (?:it|this|that)|(?:ho|हो) (?:jayega|jaega|जाएगा|जायेगा)|(?:kar|kr) ?(?:do|dijiye|dijie|dijiyega|dena|dein)|karo|kardo|krdo|kariye|kijiye
|(?:samajh|समझ) (?:gaya|gayi|गया|गई)|pannunga|panunga|pannidunga|pannalam|panlam|कर (?:दो|दीजिए|दीजिये|दीजिएगा|देना|दें)|करो|करें|कीजिए|பண்ணுங்க|பண்ணுங்கள்|பண்ணிடுங்க|பண்ணலாம்|செய்யுங்கள்|செய்யவும்|செய்யலாம்"""
# Said to a booking, an address or a payment link. To "shall I send it back?" most of these mean the opposite.
_WHO = (
    r"i|we|someone|somebody|my (?:mother|father|wife|husband|mom|mum|dad|son|daughter|brother|sister|family)"
)
_BOOK = rf"""good|sounds good|looks good|all good|all ok|sounds good to me|fine by me|fine with me|works for me|(?:that|this|it) works(?: for me)?|(?:i am|i'm) (?:ok|okay|fine) with (?:it|this|that)
|book|book it|book the slot|(?:i )?(?:do )?want it|need it|not a problem(?: at all)?|go for it|good for me|milte hain|i'll be waiting(?: for you)?|waiting for you|make sure (?:he|you) comes?|(?:yahi |wahi )?(?:time|slot|din) (?:sahi|theek|thik|ok) (?:hai|rahega)|confirm (?:it|this|the booking|the slot|my slot)|proceed with (?:it|this)|(?:book|confirm) (?:kar ?do|karo|kar dijiye|pannunga|pannidunga)|(?:बुक|कन्फर्म) कर (?:दो|दीजिए|दीजिये)
|(?:you can |u can )?(?:deliver|bring|send|come)(?: it| the parcel)?|see you(?: then)?|bhej ?do|bhejo|bhej dijiye|bhej dena|aa jao|aa jana|aa jaiye|aa jaiyega|aana|aao|aaiye|le aao|le aana
|भेज (?:दो|दीजिए|दीजिये|देना)|भेजो|आ (?:जाओ|जाना|जाइए|जाइएगा)|आना|आइए|ले आओ|vaanga|vanga|anuppunga|வாங்க|வாருங்கள்|அனுப்புங்க|அனுப்புங்கள்|கொண்டு வாங்க
|(?:{_WHO}) (?:will|shall) be (?:at )?(?:home|there|available)(?: only)?|(?:i'll|we'll) be (?:at )?(?:home|there|available)(?: only)?
|(?:main |mai |hum |mummy |papa )?ghar (?:pe|par|pr) (?:hi )?(?:rahunga|rahungi|rahenge|rahengi|milunga|milungi|hoon|hu)|mil jaunga|mil jaungi|(?:मैं |हम )?घर पर (?:ही )?(?:रहूंगा|रहूंगी|रहेंगे|मिलूंगा)|(?:naan )?veetla iru\w*pen|(?:நான் )?வீட்டில் (?:தான் )?இருப்பேன்
|(?:the |my )?(?:address|time|timing|slot|day|details) (?:is|are) (?:correct|right|fine|ok|okay|perfect)|(?:address|pata|time|slot) (?:bilkul )?(?:sahi|theek|thik|ok) (?:hai|h)|(?:पता|समय|टाइम) (?:बिल्कुल )?(?:सही|ठीक) है|முகவரி சரி
|(?:please )?(?:send|share) (?:me )?(?:the )?(?:payment )?link|(?:payment )?link (?:bhejo|bhej do|bhej dijiye|bhejiye)|लिंक (?:भेजो|भेज दो|भेज दीजिए)|லிங்க் அனுப்புங்க(?:ள்)?"""
_WHEN = r"on|at|by|in the|only|ko|ke time|hi|me|mein|tak|को|में|ही|is (?:fine|ok|okay|good|perfect|correct)"
_IT = r"it|this|that|this order|the order|my order|order|this parcel|the parcel|parcel|the product"
_NOT_NEXT = r"(?! (?:the |my |this |that )?(?:return|rto|cancel|refus|reject|nahi|nahin|nhi|mat|mt|na|not|vendam|venam)\w*)"
_BACK = rf"""cancel(?: (?:{_IT}|the delivery|delivery))?{_NOT_NEXT}|return(?: (?:{_IT}))?(?: back)?(?: to (?:the )?seller)?{_NOT_NEXT}|(?:send|take) (?:it|this|the parcel|the order|my order|this order) back(?: to (?:the )?seller)?|take back
|(?:proceed|go ahead) with (?:the )?(?:return|cancellation)|(?:order )?(?:cancel|cancle|return) (?:kar ?do|kr ?do|karo|kardo|kar dijiye|kar dena|kijiye|pannunga|pannidunga|hi karna hai|karna hai)
|(?:wapas|wapis|waapas|vapas|vapis) (?:le jao|le jaiye|le jana|bhejo|bhej ?do|bhej dijiye|bhej dena|kar ?do|kar dijiye|karo)|lauta (?:do|dijiye|dena)
|(?:order |ऑर्डर )?(?:कैंसल|कैंसिल|रद्द|रिटर्न) (?:कर (?:दो|दीजिए|दीजिये|देना|दें)|करो|करें|कीजिए)|(?:वापस|वापिस) (?:भेजो|भेज (?:दो|दीजिए|दीजिये|देना|दें)|ले (?:जाओ|जाइए|जाना)|कर (?:दो|दीजिए))|(?:le jao|le jaiye|bhej do|kar do) (?:wapas|wapis|vapas|vapis)|vendam|venam|வேண்டாம்|लौटा (?:दो|दीजिए|दीजिये)
|(?:thiruppi|thirupi) (?:anuppunga|anupunga|anuppidunga)|திருப்பி (?:அனுப்புங்கள்|அனுப்புங்க|அனுப்பவும்|அனுப்பிடுங்க|அனுப்பி விடுங்கள்|அனுப்பி விடுங்க)
|(?:ஆர்டர் |ஆர்டரை )?(?:ரத்து|கேன்சல்|ரிட்டர்ன்) (?:செய்யுங்கள்|செய்யவும்|பண்ணுங்க|பண்ணுங்கள்|பண்ணிடுங்க|செய்து விடுங்கள்)
|(?:i )?(?:really )?(?:do not|don't|dont) (?:want|need) (?:it|this|this order|the order|this parcel|the parcel)(?: any ?more| now)?|i no longer (?:want|need) (?:it|this)
|(?:mujhe )?(?:ye |yeh |ab )?(?:pakka )?(?:hi )?(?:nahi|nahin|nhi) (?:chahiye|chaiye|chahie|lena|lena hai)|(?:मुझे )?(?:यह |ये |अब )?(?:नहीं) (?:चाहिए|चाहिये|लेना|लेना है)
|(?:i )?(?:did not|didn't|didnt|never) order(?:ed)?(?: it| this)?|(?:maine )?(?:ye |yeh )?order (?:hi )?(?:nahi|nahin|nhi) (?:kiya|kia)(?: tha| hai)?|(?:मैंने )?(?:ऑर्डर) नहीं किया(?: था| है)?"""


def _one(*parts: str) -> str:
    return "|".join(nlu.fold(p.replace("\n", "")) for p in parts)


def _whole(*parts: str) -> re.Pattern:
    return re.compile(rf"(?:(?:{_one(*parts)})(?: |$))+")


_HOURS = r"\d{1,2}(?:st|nd|rd|th)|\d{1,2}(?: \d{2})? ?(?:am|pm|baje|bje|बजे|மணி\w*)"
_AGREES = re.compile(
    rf"(?:^| )(?:{_one(_YES, _FITS, _DO, 'good|sounds good|looks good|all good|book it')})(?= |$)"
)
_TO_CHANGE = _whole(_YES, _FITS, _POLITE, _DO, _BOOK, _WHEN)
_TO_RETURN = _whole(_YES.replace("|noted", ""), _FITS, _POLITE, _DO, _BACK, "and|aur|और")
_DECIDES = re.compile(rf"(?:^| )(?:{_one(_YES, _FITS, _DO, _BACK)})(?= |$)")

# Agreeing phrases put together to mean something else: sarcasm, laughter, "please correct it".
_NOT = re.compile(
    r"[?？👎❌🚫]|^\W*(?:ha\W*){3,}$|(?<![a-z])(?:yeah,?\s+right|(?:pls|please|plz)\s+correct|(?:sahi|theek|thik|correct)\s+(?:kar|kr)\w*)(?![a-z])|(?:सही|ठीक)\s+कर|சரி\S*\s+பண்ண"
)


def _plain(folded: str) -> str:
    text = re.sub(r"[👍✅👌💯]", " yes ", folded)
    return " ".join(re.sub(r"[^\w'\u0900-\u0963\u0b80-\u0bff]+", " ", text).split())


def to_change(folded: str, scan: str) -> bool:
    """`scan` is the message without phrases already understood, such as "call me before coming"."""
    if _NOT.search(folded) or len(folded) > 160:
        return False
    if sum(bool(p.search(folded)) for p in nlu.SLOT_WORDS.values()) > 1:
        return False  # "ok, evening and morning"
    text = nlu.NO_PROBLEM.sub(" yes ", folded)
    text = nlu.CALL_FIRST.sub(" ", nlu.ON_TIME.sub(" ", text if text != folded else scan))
    for month in nlu.MONTHS:
        text = re.sub(
            rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s*)?(?:{month.pattern})(?:\s*\d{{1,2}}(?!\d))?", " ", text
        )
    text = re.sub(_HOURS, " ", _plain(text))
    for pattern in (*(p for _, p in nlu.DAY_WORDS), *nlu.WEEKDAYS, *nlu.SLOT_WORDS.values()):
        text = pattern.sub(" ", text)
    text = " ".join(text.split())
    return bool(text and _TO_CHANGE.fullmatch(text) and _AGREES.search(text))


def to_return(folded: str) -> bool:
    if _NOT.search(folded) or len(folded) > 160:
        return False
    text = _plain(folded)
    return bool(text and _TO_RETURN.fullmatch(text) and _DECIDES.search(text))
