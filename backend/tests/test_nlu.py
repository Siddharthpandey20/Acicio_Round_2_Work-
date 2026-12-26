"""Free-form messages that are not in the pilot pack, written the way people type."""

from datetime import date

import pytest

from app.nlu import detect_language, redact, understand

MON = date(2026, 12, 14)
D = {n: date(2026, 12, 14 + n).isoformat() for n in range(8)}

WHEN = [
    ("tomorrow evening after 6", D[1], "evening"),
    ("can you come on wednesday morning?", D[2], "morning"),
    ("Not tomorrow, day after tomorrow morning works", D[2], "morning"),
    ("I'm not available tomorrow morning, come in the evening", D[1], "evening"),
    ("not at home tomorrow, come wednesday evening", D[2], "evening"),
    ("17th dec, around 11 am", D[3], "morning"),
    ("16/12 4pm", D[2], "evening"),
    ("in 2 days, afternoon", D[2], "afternoon"),
    ("today itself, evening", D[0], "evening"),
    ("kal ghar pe nahi tha, parso shaam ko aana", D[2], "evening"),
    ("Main ghar pe nahi tha kal dopahar theek hai", D[1], "afternoon"),
    ("kal nahi, parso subah", D[2], "morning"),
    ("aaj shaam 5 baje bhej do", D[0], "evening"),
    ("budhvar ko dopahar mein", D[2], "afternoon"),
    ("16 tarikh ko subah 10 baje", D[2], "morning"),
    ("2 din baad shaam ko", D[2], "evening"),
    ("कल नहीं, परसों शाम को", D[2], "evening"),
    ("बुधवार सुबह आइए", D[2], "morning"),
    ("आज शाम 5 बजे के बाद", D[0], "evening"),
    ("१६ तारीख को दोपहर में", D[2], "afternoon"),
    ("நாளை மாலை 5 மணிக்கு வாங்க", D[1], "evening"),
    ("புதன்கிழமை காலை", D[2], "morning"),
    ("நாளைக்கு வேண்டாம், நாளை மறுநாள் மதியம்", D[2], "afternoon"),
    ("naalaikku kaalaila vaanga", D[1], "morning"),
    ("kal mat aana", None, None),
    ("don't deliver tomorrow", None, None),
    ("next week morning", D[7], "morning"),
    ("evening", None, "evening"),
    ("tomorrow", D[1], None),
]


@pytest.mark.parametrize("text,day,slot", WHEN)
def test_when(text, day, slot):
    u = understand(text, MON)
    assert (u.date, u.slot) == (day, slot)
    assert not u.has("refuse", "opt_out")


ADDRESS = [
    ("Flat 302 Shanti Apartments Sector 21 SBI ATM ke paas 400021", "Flat 302 Shanti Apartments Sector 21", "SBI ATM", "400021"),
    ("12B, MG Road, Indiranagar, near metro station, 560038", "12B, MG Road, Indiranagar", "metro station", "560038"),
    ("My correct address is Flat 4, Rose Villa, Lane 7, opposite City Mall, pin code 411 001", "Flat 4, Rose Villa, Lane 7", "City Mall", "411001"),
    ("Flat 9A, Lotus Tower, Sector 12. Landmark is Shiv Mandir. Pincode 226010", "Flat 9A, Lotus Tower, Sector 12", "Shiv Mandir", "226010"),
    ("House no. 45, Gandhi Nagar, behind Apollo Pharmacy, 302015", "House no. 45, Gandhi Nagar", "Apollo Pharmacy", "302015"),
    ("sahi address hai: makan 21, gali 3, Rajendra Nagar, Durga Mandir ke saamne, pincode 800016", "makan 21, gali 3, Rajendra Nagar", "Durga Mandir", "800016"),
    ("मेरा सही पता है मकान 12, गली 4, शिवाजी नगर, हनुमान मंदिर के सामने, पिनकोड ४११००५", "मकान 12, गली 4, शिवाजी नगर", "हनुमान मंदिर", "411005"),
    ("கதவு எண் 5, காந்தி தெரு, பள்ளி அருகில், பின்கோடு 641012", "கதவு எண் 5, காந்தி தெரு", "பள்ளி", "641012"),
    ("House number was missing. It is 88/2, 5th Main Road, HSR Layout, near BDA complex, 560102. Call 9876543210", "88/2, 5th Main Road, HSR Layout", "BDA complex", "560102"),
]  # fmt: skip


@pytest.mark.parametrize("text,line1,landmark,pincode", ADDRESS)
def test_address(text, line1, landmark, pincode):
    u = understand(text, MON, "address")
    assert (u.line1, u.landmark, u.pincode) == (line1, landmark, pincode)
    assert u.date is None and u.slot is None


def test_address_parts_when_asked():
    assert understand("560038", MON, "pincode").pincode == "560038"
    assert understand("it's 56003", MON, "pincode").bad_pincode == "56003"
    assert understand("Big Bazaar", MON, "landmark").landmark == "Big Bazaar"
    assert understand("there is no landmark", MON, "landmark").no_landmark
    assert understand("near the water tank", MON, "address").landmark == "water tank"
    # A phone number is not a pincode.
    assert not understand("call me on 9876543210", MON, "address").has_address


INTENT = [
    ("STOP", "opt_out"), ("stop.", "opt_out"), ("Please stop", "opt_out"), ("Stop messaging me", "opt_out"),
    ("don't message me again", "opt_out"), ("unsubscribe", "opt_out"), ("message mat bhejo", "opt_out"),
    ("मुझे मैसेज मत भेजो", "opt_out"), ("இனி மெசேஜ் அனுப்பாதீர்கள்", "opt_out"),
    ("I changed my mind, don't need it", "refuse"), ("take it back please", "refuse"), ("order cancel kar do", "refuse"),
    ("mujhe nahi chahiye yaar", "refuse"), ("इसे कैंसिल कर दो", "refuse"), ("எனக்கு வேண்டாம்", "refuse"),
    ("I haven't ordered anything", "not_ordered"), ("yeh maine nahi mangaya", "not_ordered"), ("this is not my order", "not_ordered"),
    ("can i pay by gpay", "prepaid"), ("online payment kar doon?", "prepaid"), ("क्या यूपीआई से दे सकता हूँ", "prepaid"),
    ("I already paid for this", "paid_claim"), ("I want to talk to a real person", "human"), ("kisi se baat karni hai", "human"),
    ("எனக்கு உதவி வேண்டும்", "human"), ("how much do I have to pay?", "amount"), ("kitna paisa dena hai", "amount"),
    ("who is this", "identity"), ("which order is this", "status"), ("kuch discount milega kya", "promise"),
    ("give me my refund", "promise"), ("paise nahi hai abhi", "no_cash"), ("கூரியர் எப்போது வரும்?", "status"), ("stop wasting my time idiots", "abuse"), ("my address is wrong", "change_address"),
    ("पता बदलना है", "change_address"), ("who won the match", "off_topic"), ("Yes please deliver it", "wants"),
]  # fmt: skip


@pytest.mark.parametrize("text,intent", INTENT)
def test_intent(text, intent):
    assert understand(text, MON).has(intent), understand(text, MON).intents


@pytest.mark.parametrize(
    "text", ["stop wasting my time", "don't stop the delivery", "bus stop ke paas", "परेशान मत करो"]
)
def test_not_opt_out(text):
    assert not understand(text, MON).has("opt_out")


YES = ["yes", "Yes, correct", "ok done", "haan ji", "theek hai", "हाँ", "जी हाँ सही है", "ठीक है", "ஆம்", "சரி", "ஆமா சரி", "👍 ok", "yep go ahead", "ha bhai"]  # fmt: skip
NO = [
    "no",
    "No, that's wrong",
    "nahi",
    "galat hai",
    "नहीं",
    "यह गलत है",
    "இல்லை",
    "தவறு",
    "not correct",
    "yeh sahi nahi hai",
]


@pytest.mark.parametrize("text", YES)
def test_yes(text):
    u = understand(text, MON)
    assert u.has("yes") and not u.has("no")


@pytest.mark.parametrize("text", NO)
def test_no(text):
    u = understand(text, MON)
    assert u.has("no") and not u.has("yes")


@pytest.mark.parametrize(
    "text,lang",
    [("Please deliver tomorrow", "en"), ("kal bhej dena bhai", "hinglish"), ("कल भेज दीजिए", "hi"), ("நாளை வாருங்கள்", "ta"),
     ("naalaikku vaanga", "ta"), ("STOP", None), ("400021", None), ("ok", None), ("theek hai", "hinglish")],
)  # fmt: skip
def test_language(text, lang):
    assert detect_language(text) == lang


def test_redaction_removes_personal_data():
    text = "I am Kavya Sharma, 98765 43210, k.sharma@mail.com, order for 108, Civil Lines 400013"
    out = redact(text, ["Kavya Sharma", "108, Civil Lines"])
    for secret in ("Kavya", "Sharma", "98765", "43210", "mail.com", "Civil", "400013"):
        assert secret not in out


@pytest.mark.parametrize(
    "text",
    [
        "Tomorrow evening will be difficult for me", "evening is going to be tough", "Not tomorrow", "kal shaam mushkil hoga",
        "कल शाम मुश्किल होगा", "நாளை மாலை கஷ்டம்", "மாலையில் வீட்டில் இருக்க மாட்டேன்", "tomorrow is a bit hectic",
    ],
)  # fmt: skip
def test_a_time_turned_down_is_not_a_request_for_it(text):
    u = understand(text, MON)
    assert u.not_then and not (u.date or u.slot) and not u.has("yes", "refuse")


@pytest.mark.parametrize(
    "text",
    ["It is difficult to find, come tomorrow evening", "kal shaam ko aana", "I was busy today", "evening"],
)
def test_a_time_asked_for_is_not_turned_down(text):
    assert not understand(text, MON).not_then


@pytest.mark.parametrize(
    "text", ["what is the weather today", "aaj mausam kaisa hai", "आज मौसम कैसा है", "இன்னைக்கு வானிலை எப்படி"]
)
def test_small_talk_with_a_day_in_it_is_not_a_booking(text):
    u = understand(text, MON, "en")
    assert u.has("off_topic") and not u.date


def test_a_delivery_day_next_to_small_talk_still_counts():
    assert understand("please come today, weather is fine", MON, "en").date
