"""What sealed set 14 found, one general cause at a time. The set itself is played in test_heldout.py."""

from datetime import date

import pytest

from app import consent, lab, llm, nlu, reader

MONDAY = date(2026, 12, 14)


def understand(text, expecting=None):
    return nlu.understand(text, MONDAY, expecting)


def play(*turns, reason="CUSTOMER_NOT_REACHABLE", language="en"):
    return lab.simulate(list(turns), reason, language, serves_all=True)


@pytest.mark.parametrize(
    "text",
    [
        "I am on a call right now dont disturb, msg me later",
        "abhi call pe hu, disturb mat karo, baad me msg karo",
        "don't message now, I am in a meeting",
    ],
)
def test_busy_on_a_call_is_a_pause_not_a_stop(text):
    assert not understand(text).has("opt_out")
    assert play(text)["writes"] == []


@pytest.mark.parametrize(
    "text",
    [
        "bhai roz roz message. mujhe apni list se hatao, STOP",
        "I told you already. STOP",
        "remove me from your list",
        "मुझे लिस्ट से हटाओ",
        "I am on a call, never message me again",
        "dont disturb me ever again",
    ],
)
def test_a_real_stop_is_still_a_stop(text):
    assert understand(text).has("opt_out")


@pytest.mark.parametrize("text", ["don't STOP", "Bus stop", "the driver did not stop"])
def test_the_word_stop_in_another_sense(text):
    assert not understand(text, "landmark").has("opt_out")


# A return cannot be undone. The rules allow only listed words beside the yes and the return ...
YES_RETURN = [
    "haan pakka wapas", "aama theriyum, return pannunga", "haan to kar do return", "ஆமா உறுதியா தான் சொல்றேன், ரிட்டர்ன்",
    "yes I'm sure, no need to ask again", "yes yes send it back to the shop", "हाँ भाई पक्का वापस", "yes that's what i said, return it",
]  # fmt: skip
NOT_A_RETURN = [
    "yes cancel the return", "haan return cancel kar do", "haan wapas aa jao", "yes send back the boy", "yes return tomorrow",
    "haan main wapas aa gaya", "haan cancel wala galti se", "sure, return policy", "yes confirm return date", "ok send back the correct one",
    "theek hai wapas lao", "haan wapas le aao", "yes please cancel message", "ஆமா திருப்பி வாங்க", "yes return my money", "ok cancel the seller",
    "take this back and send the correct parcel", "haan wapas mat bhejo", "confirm no return", "yes i will return home by 5", "return the seller",
]  # fmt: skip


@pytest.mark.parametrize("text", YES_RETURN)
def test_a_firm_return_in_other_words(text):
    folded = nlu.fold(text)
    assert consent.near_return(folded) or consent.to_return(folded)


@pytest.mark.parametrize("text", NOT_A_RETURN)
def test_not_a_yes_to_a_return(text):
    folded = nlu.fold(text)
    assert not consent.near_return(folded) and not consent.to_return(folded)


# ... and the model must read the same, or the question is asked once more.
@pytest.mark.parametrize(
    "intents, sure, agreed",
    [(["yes", "refuse"], 0.95, True), (["yes"], 0.7, False), (["yes", "status"], 0.95, False), (["wants"], 0.95, False)],
)  # fmt: skip
def test_the_model_must_read_the_same_return(monkeypatch, intents, sure, agreed):
    text = "ஆமா உறுதியா தான் சொல்றேன், ரிட்டர்ன்"
    seen = llm.Reading(
        intents=intents, date="", slot="none", language="ta", confidence=sure, why="", opening=""
    )
    monkeypatch.setattr(reader.llm, "ask", lambda *a, **k: llm.Opinion("ok", seen))
    out, _ = reader.read(
        text,
        understand(text),
        MONDAY,
        None,
        {"rto": True, "date": None, "slot": None},
        "",
        "CUSTOMER_REFUSED",
        [],
    )
    assert out.agrees_return is agreed


def test_a_firm_return_is_not_enough_for_the_rules_alone():
    out = play("nahi chahiye, wapas bhej do", "haan bhai pakka bol raha hu wapas", reason="CUSTOMER_REFUSED")
    assert all(w["kind"] != "rto" for w in out["writes"] if isinstance(w, dict))


@pytest.mark.parametrize(
    "turns, line1, pincode, reason",
    [
        (["The address is right only!! Your driver doesn't know how to read. 12/7 Lake View Road, West Mambalam",
          "no landmark, it's a straight road", "600033", "Yes yes, that is my address"], "12/7", "600033", "ADDRESS_ISSUE"),
        (["88, पहली मंज़िल, अरेरा कॉलोनी, भोपाल", "10 नंबर मार्केट के सामने", "462016", "हाँ"], "88", "462016", "ADDRESS_ISSUE"),
        (["C-9 शांति अपार्टमेंट, कंकड़बाग, पटना 800020", "टेम्पो स्टैंड के पास", "मेरा मोबाइल भी लिख लो 9876543210", "हाँ पता सही है"], "9", "800020", "ADDRESS_ISSUE"),
        (["வீட்டு எண் 45, அண்ணா நகர், மதுரை 625020. தெப்பக்குளம் கிட்ட", "மன்னிக்கவும் 45 இல்ல 54", "ஆமா இப்ப சரி"], "54", "625020", "ADDRESS_ISSUE"),
    ],
)  # fmt: skip
def test_addresses_people_really_type(turns, line1, pincode, reason):
    out = lab.simulate(turns, reason, "en", serves_all=True)
    sent = out["saved"] if "saved" in out else out
    assert out["writes"] == ["address"], out["replies"][-1]
    assert line1 in str(sent) and pincode in str(sent)


def test_directions_to_the_door_are_not_a_new_address():
    assert not nlu.whole_address("use gate 1") and nlu.whole_address("12/7 Lake View Road, West Mambalam")


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("viyalan mathiyam 3 maniku", 17, "afternoon"),
        ("viyalan kizhamai mathiyam anuppunga", 17, "afternoon"),
    ],
)
def test_thursday_typed_by_ear(text, day, slot):
    u = understand(text)
    assert u.date == f"2026-12-{day}" and u.slot == slot


@pytest.mark.parametrize(
    "said",
    ["ya tats rite", "accha phir theek hai, kar dijiye", "अच्छा वो। हाँ हाँ भेज दो", "அப்போ சரி"],
)
def test_ways_to_say_yes_to_a_time(said):
    assert play("tomorrow evening", said)["writes"] == ["reattempt"]


def test_the_wedding_is_on_the_17th_so_come_the_day_before():
    out = play("there is a function at our place on 17th so kindly bring it the day before that", "after 5 pm", "perfect, go ahead")  # fmt: skip
    assert out["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text",
    ["my wife will be at home, not me", "मेरी पत्नी घर पर होगी, मैं नहीं", "I am 71 years old, my son takes it"],
)
def test_someone_else_at_home_changes_nothing(text):
    assert play("tomorrow evening", text)["writes"] == []
    assert play("tomorrow evening", text, "yes")["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("காலைலயும் மதியமும் ஆபீஸ், 5 மணிக்கு மேல வாங்க", None, "evening"),
        ("morning and afternoon office, come after 5", None, "evening"),
        ("kal subah office, shaam ko aana", 15, "evening"),
        ("subah office me bhej do", None, "morning"),
        ("deliver in the morning at office, after 5 I am home", None, "morning"),
        ("ohh only till 17? then 17 itself, evening 5.30", 17, "evening"),
    ],
)
def test_the_time_they_are_away_is_not_the_time_to_come(text, day, slot):
    u = understand(text)
    assert u.date == (f"2026-12-{day}" if day else None) and u.slot == slot


@pytest.mark.parametrize(
    "text",
    ["புதன்கிழமை ஊருக்கு போறேன்", "budhan kizhamai oorukku poren", "Wednesday I am going to my village", "budhwar ko gaon ja raha hu"],
)  # fmt: skip
def test_out_of_town_that_day_is_not_a_wish_for_it(text):
    u = understand(text)
    assert not u.date and u.not_then


def test_out_of_town_one_day_and_free_on_another():
    u = understand("budhwar ko gaon ja raha hu, kal shaam bhej do")
    assert (u.date, u.slot) == ("2026-12-15", "evening")


# Set 15 ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("16 am thethi sambalam varum, adutha naal evening vaanga", 17, "evening"),
        ("akka kalyanam 15 am thethi, adhuku adutha naal vaanga", 16, None),
        ("16 nahi 17, 16 ko to shadi me jana hai", 17, None),
        ("haan kal subah... matlab parso subah, kal to main nikal raha hu", 16, "morning"),
        ("guruvaar", 17, None),
        ("guruvaar 4.30 ke baad aana", 17, "evening"),
        ("viyalan 4.30ku mela vaanga", 17, "evening"),
        ("बिरस्पत को भेजिएगा, सुबह नौ बजे के बाद, दस तक", 17, "morning"),
    ],
)
def test_days_in_the_words_of_set_fifteen(text, day, slot):
    u = understand(text)
    assert u.date == f"2026-12-{day}" and not u.has_address
    assert slot is None or u.slot == slot


@pytest.mark.parametrize(
    "text",
    ["500 rubaa dhan iruku, 1200 nu solreenga", "yes ok, I'll keep 1549 ready", "My age is 71 so tell him to come up, lift is there"],
)  # fmt: skip
def test_money_and_age_are_not_an_address(text):
    assert not understand(text).has_address


@pytest.mark.parametrize("text", ["12/7 Lake View Road, near temple, 600033", "1200 Rose Street, Pune"])
def test_real_house_numbers_stay(text):
    assert understand(text, "address").line1


def test_understood_is_not_a_yes_to_a_return():
    assert not consent.to_return(nlu.fold("samajh gaya")) and not consent.near_return(nlu.fold("समझ गया"))
    assert consent.near_return(nlu.fold("haan samajh gaya, seller ko wapas kar do"))


@pytest.mark.parametrize(
    "said",
    ["ok good then yes go ahead", "Very good. Yes, please do that.", "ok to done, haan", "yes ok, I'll keep 1549 ready", "हाँ अब सब ठीक है", "haan save kar do"],
)  # fmt: skip
def test_more_ways_to_say_yes(said):
    assert play("tomorrow evening", said)["writes"] == ["reattempt"]


def test_messages_closed_for_ever():
    assert understand("मैसेज हमेशा के लिए बंद करो, दोबारा कभी मत भेजना").has("opt_out")


def test_no_landmark_in_hindi():
    assert understand("कोई खास निशानी नहीं है", "landmark").no_landmark


def test_a_booking_is_never_moved_by_a_second_yes():
    # Four conversations of set 15 expect a second booking after the first. The desk does that with the courier.
    out = play("tomorrow morning", "yes", "no wait, make it evening", "yes")
    assert out["writes"] == ["reattempt"]
