"""Wording that unseen set 6 showed us, and the neighbours of it that must not change."""

from datetime import date

import pytest

from app import engine, lab, llm, nlu, reader

MONDAY = date(2026, 12, 14)
HOME = "CUSTOMER_NOT_REACHABLE"


def when(text: str) -> tuple:
    u = nlu.understand(text, MONDAY)
    return u.date and int(u.date[-2:]), u.slot


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("I fetch the kids at 3 pm, tomorrow come after 4", 15, "evening"),
        ("kal aa jana 6 ke baad", 15, "evening"),
        ("kal 2 se 4 me bhej do", 15, "afternoon"),
        ("the guy came this morning, come tomorrow evening", 15, "evening"),
        ("any time this evening", 14, "evening"),
        ("exam on the 16th, same day after 4", 16, "evening"),
        ("sorry I was asleep\nwednesday after 5", 16, "evening"),
        ("day after tomorrow morning", 16, "morning"),
        ("परसों तड़के नहीं, 10-11 बजे", 16, "morning"),
    ],
)
def test_the_hour_named_with_the_day_counts(text, day, slot):
    assert when(text) == (day, slot)


@pytest.mark.parametrize(
    "text", ["2 se 3 din baad batata hu", "my friend Shyam is at home", "2 se 4 log ghar pe hain"]
)
def test_numbers_and_names_are_not_a_time(text):
    assert when(text)[1] is None


@pytest.mark.parametrize(
    "answer", ["kindly proceed yes", "haan beta khush raho", "yes go", "that would be great, yes", "ஆமா ராசா"]
)
def test_a_yes_with_kind_words_is_a_yes(answer):
    assert lab.simulate(["tomorrow evening", answer], HOME, "en")["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "answer", ["mm", "khush raho", "yes go away", "go home", "bahut late", "it will be good if you cancel"]
)
def test_kind_words_alone_are_not_a_yes(answer):
    assert not lab.simulate(["tomorrow evening", answer], HOME, "en")["writes"]


@pytest.mark.parametrize("answer", ["mm", "go", "that's it", "online"])
def test_a_return_still_needs_a_plain_yes(answer):
    assert not lab.simulate(["I don't want it", answer], "CUSTOMER_REFUSED", "en")["writes"]


def test_the_city_follows_the_new_pincode():
    x = lab.simulate(
        ["Shop 9, Sadar Bazar Road, near clock tower, Hosur 635109", "yes"],
        "ADDRESS_ISSUE",
        "en",
        serves_all=True,
    )
    assert x["shipment"]["address"]["city"] == "Hosur"
    case = {"city": "Pune", "private": None}
    assert engine._city({"pincode": "248001", "line1": "Shop 9"}, case | lab_case()) == "Dehradun"


def lab_case() -> dict:
    from app import cases

    return {"private": cases.seal({"address": {"pincode": "411001"}})}


def test_the_street_after_a_question_for_the_pincode_is_not_a_pincode():
    u = nlu.understand("77, Tagore Marg, near the crossing", MONDAY, "pincode")
    assert u.line1.startswith("77") and not u.bad_pincode
    assert nlu.understand("4000", MONDAY, "pincode").bad_pincode == "4000"


@pytest.mark.parametrize(
    "text, model, day, slot",
    [
        ("subah mat aana, beech me aana 1-2 baje. parson", (16, "morning"), 16, "afternoon"),
        ("not tomorrow, wednesday or thursday evening", (15, "evening"), 16, "evening"),
        ("not in the morning, wednesday after 5", (16, "morning"), 16, "evening"),
    ],
)
def test_the_model_cannot_bring_back_what_the_customer_turned_down(text, model, day, slot):
    said = llm.Reading(
        language="en", intents=["reattempt"], date=f"2026-12-{model[0]}", slot=model[1], confidence=0.95, why="", opening=""
    )  # fmt: skip
    out = reader.agree(nlu.understand(text, MONDAY), said, nlu.fold(text), MONDAY, None)
    assert (int(out.date[-2:]), out.slot) == (day, slot)


def reading(intents: list[str], day="", slot="none") -> llm.Reading:
    return llm.Reading(
        language="en", intents=intents, date=day, slot=slot, confidence=0.95, why="", opening=""
    )


def test_an_hour_is_not_a_day_the_model_may_fill_in():
    text = "please come before 5 pm"
    out = reader.agree(nlu.understand(text, MONDAY), reading(["reattempt"], "2026-12-14", "afternoon"), text, MONDAY, None)  # fmt: skip
    assert out.date is None


def test_yes_now_its_correct_is_a_yes_even_if_the_model_hears_address():
    text = "yes now its correct"
    asked = {"rto": False, "date": None, "slot": None}
    out = reader.agree(nlu.understand(text, MONDAY), reading(["yes", "change_address"]), text, MONDAY, asked)
    assert out.intents == ["yes"]


def test_an_address_they_turned_down_does_not_come_back(monkeypatch):
    """Rules hear a refusal, the model hears "deliver". We ask which, and forget the address they said no to."""
    real = nlu.understand

    def torn(text, *a, **k):
        u = real(text, *a, **k)
        if "old address" in text:
            u.intents = ["torn"]
        return u

    monkeypatch.setattr(nlu, "understand", torn)
    x = lab.simulate(
        [
            "Flat 7, Lake View Road, near post office, 411045",
            "no no, the old address",
            "tomorrow afternoon",
            "yes",
        ],
        "ADDRESS_ISSUE",
        "en",
    )
    assert "address" not in x["writes"]


# Two readers for a yes in unusual words ------------------------------------------------------------------


UNUSUAL = [
    "yes brother super service", "haan aane do bhai", "ஆமா அப்படியே ஆகட்டும்", "जी, कल्याण हो",
]  # fmt: skip
NOT_A_PLAIN_YES = [
    "yes but later", "yes if my wife is home", "haan lekin gate band hai", "ok only after 7", "haan puch ke batata hu", "yes, who is this",
    "seri paathutu solren", "சரி, வந்ததும் சொல்றேன்", "ஆமா போடாதீங்க", "हाँ पिछली बार जैसे", "ठीक है सोचकर बताता हूँ", "yes yes come like last time",
    "aama aama pona thadava maari", "haan ji wahi rakho na please", "haan wapas bhej do", "yes the number is wrong", "ok I am busy", "haan galat hai",
]  # fmt: skip


def read_yes(monkeypatch, text: str, answer: llm.Reading | None, asked=None):
    opinion = llm.Opinion("ok" if answer else "timeout", answer)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: opinion)
    asked = asked or {"rto": False, "date": "2026-12-15", "slot": "evening"}
    return reader.read(text, nlu.understand(text, MONDAY), MONDAY, None, asked, "Is this correct?", "", [])[0]


@pytest.mark.parametrize("text", UNUSUAL)
def test_an_unusual_yes_needs_both_readers(monkeypatch, text):
    assert not nlu.understand(text, MONDAY).agrees
    assert "slot" in read_yes(monkeypatch, text, reading(["yes"])).agrees
    assert not read_yes(monkeypatch, text, None).agrees  # the model did not answer
    assert not read_yes(monkeypatch, text, reading(["yes", "hesitate"])).agrees
    assert not read_yes(monkeypatch, text, reading(["yes", "change_address"])).agrees
    unsure = reading(["yes"]).model_copy(update={"confidence": 0.8})
    assert not read_yes(monkeypatch, text, unsure).agrees


@pytest.mark.parametrize("text", NOT_A_PLAIN_YES)
def test_the_model_alone_cannot_turn_this_into_a_yes(monkeypatch, text):
    assert not read_yes(monkeypatch, text, reading(["yes"])).agrees


def test_an_unusual_yes_never_returns_a_parcel(monkeypatch):
    out = read_yes(monkeypatch, "yes brother super service", reading(["yes"]), {"rto": True})
    assert not out.agrees_return and not out.agrees


def test_an_unusual_yes_with_another_time_is_not_a_yes_to_this_one(monkeypatch):
    out = read_yes(monkeypatch, "yes brother morning super", reading(["yes", "reattempt"], slot="morning"))
    assert not out.agrees or out.slot == "morning"


@pytest.mark.parametrize(
    "text",
    ["I don't know how to pay online", "online karna mujhe nahi aata", "ऑनलाइन करना मुझे आता नहीं", "ஆன்லைன் பண்ண தெரியாது"],
)  # fmt: skip
def test_cannot_pay_online_is_not_a_wish_to(text):
    u = nlu.understand(text, MONDAY)
    assert u.has("keep_cash") and not u.has("prepaid")


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("kal raat tak pahuchunga. budhwar shaam thik rahega", 16, "evening"),
        ("guruvar ko bhejiye, subah pooja hoti hai to 4 baje ke baad", 17, "evening"),
        ("मंगलवार रात को पहुँचूँगा, बुधवार दोपहर में दे दीजिएगा", 16, "afternoon"),
        ("நாளைக்கு காலைல தான் வந்து சேருவேன். நாளைக்கு சாயந்திரம் குடுத்துடுங்க", 15, "evening"),
        ("बुधवार सुबह 11 बजे आइए और घंटी की जगह फोन कर लीजिएगा", 16, "morning"),
    ],
)
def test_when_they_arrive_or_pray_is_not_the_delivery_time(text, day, slot):
    u = nlu.understand(text, MONDAY)
    assert (u.date, u.slot) == (f"2026-12-{day}", slot) and not u.has_address


# Root causes from unseen set 8. The sentences are new; the kinds of mistake are the ones found.


@pytest.mark.parametrize(
    "text",
    ["ஆமா பதினஞ்சு தான்", "haan pandrah ko", "yes the fifteenth", "yes fifteen it is", "हां सोलह को", "ஆமா பதினாறு", "yes five o clock"],
)  # fmt: skip
def test_a_number_in_words_is_never_a_yes_to_another_day(monkeypatch, text):
    out = read_yes(monkeypatch, text, reading(["yes"]))
    assert not out.agrees or out.date or out.slot


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("இன்னைக்கு 14 தானே? அப்போ ரெண்டு நாள் கழிச்சு காலைல", 16, "morning"),
        ("aaj 14 hai na? to parso shaam ko", 16, "evening"),
        ("kal subah das-gyarah baje", 15, "morning"),
        ("नौ-दस बजे कल", 15, "morning"),
        ("कल चार के बाद वाला", 15, "evening"),
        ("काल्ह साँझ के", 15, "evening"),
        ("परसों भोरे", 16, "morning"),
        ("நாளைக்கு வெள்ளனவே", 15, "morning"),
        ("naalaiku 4 ku mela", 15, "evening"),
        ("kal 12 baje se pehle", 15, "morning"),
        ("Tomorrow, but not morning and not evening", 15, "afternoon"),
        ("கலைல 10 மனிக்கு நாளைகு", 15, "morning"),
        ("aaj aur kal chhod ke, budh ko dopahar me", 16, "afternoon"),
    ],
)
def test_times_as_people_say_them(text, day, slot):
    u = nlu.understand(text, MONDAY)
    assert (u.date, u.slot) == (f"2026-12-{day}", slot) and not u.has_address


@pytest.mark.parametrize(
    "text", ["विहान जी के यहाँ से", "मेरी दुकान नौ नंबर गली में है", "do dost aayenge", "ek kaam karo"]
)
def test_ordinary_words_are_not_times(text):
    u = nlu.understand(text, MONDAY)
    assert u.date is None and not (u.slot and "विहान" not in text)


@pytest.mark.parametrize(
    "text, swap",
    [
        ("arre 21/3 nahi, 12/3", ("12/3", "21/3")),
        ("not 21/3, it's 12/3", ("12/3", "21/3")),
        ("15/12 nahi, 16/12", None),  # two delivery days
    ],
)
def test_a_corrected_house_number_with_a_slash(text, swap):
    assert nlu.understand(text, MONDAY).swap == swap


def test_a_house_number_is_not_a_landmark():
    u = nlu.understand("எண் 27", MONDAY, "landmark")
    assert u.landmark is None and "27" in u.line1
    assert nlu.understand("லேண்ட்மார்க் எதுவும் கிடையாது", MONDAY, "landmark").no_landmark


@pytest.mark.parametrize(
    "text",
    [
        "I don't want to hear from you guys again",
        "mera number apni list se hata do",
        "मेरा नंबर अपने सिस्टम से हटा दीजिए",
    ],
)
def test_never_contact_me_again_in_other_words(text):
    assert nlu.understand(text, MONDAY).has("opt_out")


@pytest.mark.parametrize("text", ["I want to hear from the delivery boy", "mera number list me galat hai"])
def test_these_are_not_opt_outs(text):
    assert not nlu.understand(text, MONDAY).has("opt_out")


def test_days_ruled_out_are_not_offered_again():
    out = lab.simulate(["morning, but not on Tuesday"], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)
    asked = " ".join(out["replies"][-1])
    assert "Wednesday" in asked and "Tuesday" not in asked


def test_the_one_day_left_is_read_back_before_it_is_booked():
    first = "any day except Tuesday and Thursday, and I can't do today. mornings only"
    assert lab.simulate([first], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)["writes"] == []
    out = lab.simulate([first, "yes"], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)
    assert out["shipment"]["reattempts"][0]["date"] == "2026-12-16"


@pytest.mark.parametrize("text", ["yes 16", "aama 16", "haan 16"])
def test_yes_with_another_date_does_not_book_the_first(text):
    out = lab.simulate(["today evening", text], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)
    assert out["shipment"]["reattempts"] == []


def test_yes_with_the_same_date_books_it():
    out = lab.simulate(["today evening", "yes 14"], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)
    assert out["shipment"]["reattempts"][0]["date"] == "2026-12-14"


@pytest.mark.parametrize("answer, saved", [("yes 14", True), ("yes 4", False)])
def test_a_number_confirms_only_the_whole_house_number(answer, saved):
    turns = ["14 MG Road, near the temple, 560038", answer]
    out = lab.simulate(turns, "ADDRESS_ISSUE", "en", serves_all=True)
    assert ("address" in out["writes"]) is saved


# Root causes from unseen set 9, again with new sentences.


def booked(turns, reason="CUSTOMER_NOT_REACHABLE", language="en"):
    out = lab.simulate(turns, reason, language, serves_all=True)
    return [(r["date"][-2:], r["slot"]) for r in out["shipment"]["reattempts"]], out


@pytest.mark.parametrize(
    "text, slot",
    [
        ("my father is home till 11, come tomorrow", "morning"),
        ("bhabhi ghar pe rahegi 12 baje tak, kal bhej dena", "morning"),
        ("कल 12 बजे तक दे दीजिए", "morning"),
        ("நாளைக்கு 11 மணி வரைக்கும் வீட்ல இருப்போம்", "morning"),
        ("I'm in class till 11, send it tomorrow", None),
    ],
)
def test_home_until_an_hour_means_before_it(text, slot):
    u = nlu.understand(text, MONDAY)
    assert (u.date, u.slot) == ("2026-12-15", slot)


@pytest.mark.parametrize(
    "first, pick, when",
    [
        ("tomorrow evening or Thursday morning, whatever suits you", "Thursday then", ("17", "morning")),
        ("kal dopahar ya budh shaam", "budh wala", ("16", "evening")),
        ("Wednesday morning or Thursday evening", "the evening one", ("17", "evening")),
    ],
)
def test_picking_one_of_two_offers_keeps_its_own_time(first, pick, when):
    assert booked([first, pick, "yes"])[0] == [when]


@pytest.mark.parametrize("fix", ["sorry C-52 not C-25", "arre C-25 nahi, C-52", "not C-25, it's C-52"])
def test_a_lettered_house_number_is_corrected_before_the_yes(fix):
    turns = ["C-25, Hill Road, near the church, 400050", fix, "yes now it is right"]
    out = lab.simulate(turns, "ADDRESS_ISSUE", "en", serves_all=True)
    assert out["shipment"]["address"]["line1"].startswith("C-52")


def test_a_number_nobody_understood_takes_the_old_address_off_the_table():
    turns = ["C-25, Hill Road, near the church, 400050", "hmm 52 52 na", "yes"]
    assert lab.simulate(turns, "ADDRESS_ISSUE", "en", serves_all=True)["writes"] == []


@pytest.mark.parametrize(
    "text",
    [
        "pin is five six double zero three eight",
        "पिन पांच छह शून्य शून्य तीन आठ",
        "அஞ்சு ஆறு பூஜ்யம் பூஜ்யம் மூணு எட்டு",
    ],
)
def test_a_pincode_spoken_digit_by_digit(text):
    assert nlu.understand(text, MONDAY, "pincode").pincode == "560038"


@pytest.mark.parametrize(
    "text", ["ek do din baad", "do teen char log hai ghar pe", "call me at one two three"]
)
def test_counting_words_are_not_a_pincode(text):
    assert nlu.understand(text, MONDAY).pincode is None


@pytest.mark.parametrize("text", ["COD vendam, online pannunga", "cash nahi chahiye, upi se karunga", "I don't want COD, I'll pay online"])  # fmt: skip
def test_refusing_cash_is_not_refusing_the_parcel(text):
    u = nlu.understand(text, MONDAY)
    assert u.has("prepaid") and not u.has("refuse")


@pytest.mark.parametrize("text", ["இனிமே எதுவும் அனுப்ப வேண்டாம்", "என் நம்பரை நீக்கிடுங்க"])
def test_tamil_wishes_for_no_more_messages(text):
    assert nlu.understand(text, MONDAY).has("opt_out")


def test_what_is_already_known_is_not_asked_again():
    out = lab.simulate(["tomorrow", "that'll do"], "CUSTOMER_NOT_REACHABLE", "en", serves_all=True)
    assert "15 Dec" in out["replies"][-1][0] and "16 Dec" not in out["replies"][-1][0]


@pytest.mark.parametrize("house", ["flat 12", "Flat 3B", "House 5A", "3B"])
def test_a_flat_number_is_a_house_number(house):
    u = nlu.understand(f"{house}, Lake Road, near the park, 600040", MONDAY)
    assert u.line1.startswith(house) and u.pincode == "600040"


def test_an_introduction_is_not_part_of_the_address():
    u = nlu.understand("ok main batata hun, flat 3B, Lake Road, near the park, 600040", MONDAY, "address")
    assert u.line1 == "flat 3B, Lake Road"


@pytest.mark.parametrize("house", ["flat 12", "H.No 45/2", "#18", "B-204", "14/7"])
@pytest.mark.parametrize("street", ["Sunday Market Road", "Evening Star Apartments, Hill Road", "Mangal Vihar", "2nd Cross, 5th Main"])  # fmt: skip
@pytest.mark.parametrize("end, when", [("thanks", (None, None)), (", please come tomorrow evening", ("2026-12-15", "evening"))])  # fmt: skip
def test_an_address_is_read_whole_and_nothing_else_with_it(house, street, end, when):
    text = f"my address is {house}, {street}, near SBI ATM, 560038 {end}"
    u = nlu.understand(text, MONDAY)
    assert (u.line1, u.landmark, u.pincode) == (f"{house}, {street}", "SBI ATM", "560038")
    assert (u.date, u.slot) == when
    assert street.split()[0] not in nlu.redact(text, u=u)


@pytest.mark.parametrize(
    "language, first, ask, yes",
    [
        ("en", "tomorrow evening", "is it free of charge?", "yes"),
        ("en", "tomorrow evening", "any extra charge for redelivery", "yes"),
        ("hinglish", "kal shaam", "extra paise lagenge kya?", "haan"),
        ("hi", "कल शाम", "दोबारा डिलीवरी का चार्ज लगेगा क्या?", "हाँ"),
        ("ta", "நாளைக்கு சாயங்காலம்", "extra charge irukka?", "aama"),
    ],
)
def test_a_question_about_charges_gets_an_answer(language, first, ask, yes):
    out = lab.simulate([first, ask, yes], "CUSTOMER_NOT_REACHABLE", language, serves_all=True)
    said = out["replies"][2][0]
    assert any(
        w in said for w in ("no extra charge", "extra charge nahi", "अतिरिक्त शुल्क नहीं", "கூடுதல் கட்டணம் எதுவும்")
    )
    assert "15" in said and out["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text", ["extra discount do toh lunga", "give me my money back", "I have no cash", "aur paise nahi hai"]
)
def test_wanting_money_is_not_a_question_about_charges(text):
    assert not nlu.understand(text, MONDAY).has("charge")


# Root causes from unseen set 10, again with new sentences.


@pytest.mark.parametrize(
    "language, turns, when",
    [
        ("en", ["we have guests until the 15th", "the next day then, after 5 pm", "yes"], ("16", "evening")),
        ("hinglish", ["hum log 14 ki raat ko lautenge", "to agle din dopahar me bhej do", "haan"], ("15", "afternoon")),
        ("en", ["send it on Tuesday morning", "no, the following day, same time", "yes"], ("16", "morning")),
        ("hi", ["मंगल को शादी है", "उसके अगले दिन सुबह भेज दो", "हाँ"], ("16", "morning")),
        ("ta", ["tuesday venam, adhuku adutha naal kaalaila vaanga", "aama"], ("16", "morning")),
    ],
)  # fmt: skip
def test_the_day_after_that_counts_from_the_day_they_named(language, turns, when):
    assert booked(turns, "FUTURE_DELIVERY_REQUESTED", language)[0] == [when]


def test_a_day_inside_busy_until_is_not_offered():
    out = lab.simulate(["I'm travelling, busy till the 15th"], "FUTURE_DELIVERY_REQUESTED", "en")
    assert "16 Dec" in out["replies"][-1][0] and "15 Dec" not in out["replies"][-1][0]


def test_home_until_a_day_leaves_those_days_open():
    assert nlu.turned_down("we are at home till the 16th", MONDAY)[0] == set()


@pytest.mark.parametrize(
    "text, pincode",
    [
        ("pin 411001... sorry no, 411014", "411014"),
        ("411014 not 411001", "411014"),
        ("411001 nahi, 411014", "411014"),
        ("பின் 411001, சாரி 411014", "411014"),
        ("411001 or 411014", None),
    ],
)
def test_of_two_pincodes_the_one_they_settle_on(text, pincode):
    u = nlu.understand(text, MONDAY, "pincode")
    assert u.pincode == pincode


def test_a_landmark_survives_a_corrected_pincode():
    u = nlu.understand("pin 411001, sorry 411014, near Phoenix Mall", MONDAY, "pincode")
    assert (u.pincode, u.landmark) == ("411014", "Phoenix Mall")


def test_any_time_after_that_keeps_the_hour():
    turns = ["I get home by half past five", "any time after that, today", "yes"]
    assert booked(turns)[0] == [("14", "evening")]


@pytest.mark.parametrize(
    "yes",
    ["yes, and tell him to ring the bell", "yes please ask the driver to call when he arrives", "हाँ, और घंटी ज़रूर बजाना", "aama, varumbodhu call pannunga"],
)  # fmt: skip
def test_a_yes_with_a_wish_for_the_courier_is_a_yes(yes):
    assert booked(["tomorrow evening", yes])[0] == [("15", "evening")]


@pytest.mark.parametrize(
    "no", ["yes, and tell him to come at 9", "yes, ask him to call my brother first and check"]
)
def test_a_yes_with_another_condition_is_asked_again(no):
    assert booked(["tomorrow evening", no])[0] == []


@pytest.mark.parametrize("text", ["ले जाओ", "le jao", "ஹ்ம்ம்", "भेजूं क्या"])
def test_these_are_no_yes_to_a_time(text):
    assert booked(["tomorrow evening", text])[0] == []


def test_a_house_number_said_in_a_sentence():
    u = nlu.understand("mera ghar 45 number hai, Church Road, 800020", MONDAY, "address")
    assert u.line1 == "45, Church Road"


@pytest.mark.parametrize("text", ["आज से इस नंबर पर कोई मैसेज मत भेजना", "aage se koi msg na aaye"])
def test_hindi_wishes_for_no_more_messages(text):
    assert nlu.understand(text, MONDAY).has("opt_out")


@pytest.mark.parametrize(
    "text, slot",
    [
        ("tomorrow at half past ten", "morning"),
        ("tomorrow quarter to one", "afternoon"),
        ("tomorrow, six o'clock", "evening"),
        ("tomorrow at 5 or so", "evening"),
        ("tomorrow half past 2", "afternoon"),
        ("one or two people at home tomorrow", None),
    ],
)
def test_the_clock_in_english_words(text, slot):
    u = nlu.understand(text, MONDAY)
    assert (u.date, u.slot) == ("2026-12-15", slot)


@pytest.mark.parametrize(
    "text",
    ["16 tak gaon me hu", "मैं 16 तारीख तक बाहर हूँ", "16 varai oorla irukken", "out of town until the 16th"],
)
def test_away_until_a_date_leaves_only_the_days_after_it(text):
    out = lab.simulate([text], "FUTURE_DELIVERY_REQUESTED", "en")
    said = out["replies"][-1][0]
    assert "17" in said and not any(n in said for n in ("14", "15", "16")), said


# After unseen set 11: hours in words, how long someone is home, and an address that was given up halfway.


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("tomorrow between one and three", 15, "afternoon"),
        ("kal barah se pehle", 15, "morning"),
        ("परसों ढाई बजे", 16, "afternoon"),
        ("நாளைக்கு அஞ்சரை மணிக்கு", 15, "evening"),
        ("Thursday once the kids are back, so 4.30 or so", 17, "evening"),
        ("aaj 4 baje tak ghar pe hu uske baad duty", 14, "afternoon"),
        ("we sleep in the afternoon, come tomorrow morning", 15, "morning"),
        ("it takes between two and three days", None, None),
        ("ek se pehle", None, None),
    ],
)
def test_hours_in_words_and_how_long_they_are_home(text, day, slot):
    assert when(text) == (day, slot)


@pytest.mark.parametrize(
    "yes",
    ["ya thats rite", "haan theek hai, cash ready rakhunga", "சரிப்பா அனுப்பு", "ம்ம் ஓகே அனுப்பிடுங்க",
     "हाँ बेटा भेज देना, भगवान भला करे", "हाँ लिख लीजिए"],
)  # fmt: skip
def test_more_ways_to_say_yes_to_a_time(yes):
    assert booked(["tomorrow evening", yes])[0] == [("15", "evening")]


@pytest.mark.parametrize(
    "no", ["cash ready nahi hai", "cash ready rakhunga agar kal aaya", "haan par cash ready nahi rahega", "அனுப்பாதீங்க", "write it off"]
)  # fmt: skip
def test_these_still_are_not_a_yes(no):
    assert booked(["tomorrow evening", no])[0] == []


@pytest.mark.parametrize("yes", ["haan likh lijiye", "சரிப்பா அனுப்பு", "ok cash ready rakhunga"])
def test_a_return_still_needs_its_own_yes(yes):
    assert lab.simulate(["cancel it, I do not want it", yes], HOME, "en")["writes"] == []


ADDRESS = "Flat 12, MG Road, near City Mall, Pune 411001"


def test_a_time_does_not_bring_back_the_address_they_called_wrong():
    out = lab.simulate([ADDRESS, "no that is wrong", "tomorrow evening", "yes"], "ADDRESS_ISSUE", "en")
    assert out["writes"] == [] and "full address" in out["replies"][3][0]
    out = lab.simulate([ADDRESS, "no that is wrong", "tomorrow evening", "come on Thursday"], "ADDRESS_ISSUE", "en")  # fmt: skip
    assert out["writes"] == [] and out["record"]["needs_human"]


def test_the_corrected_address_and_the_time_are_both_written():
    out = lab.simulate(
        [ADDRESS, "no that is wrong", "tomorrow evening", "Flat 21, MG Road, near City Mall, Pune 411001", "yes"],
        "ADDRESS_ISSUE", "en", serves_all=True,
    )  # fmt: skip
    assert sorted(out["writes"]) == ["address", "reattempt"]
    assert out["shipment"]["address"]["line1"].startswith("Flat 21")


@pytest.mark.parametrize("keep", ["no, keep the old address", "nahi, purana address hi rehne do", "பழைய அட்ரஸ்லயே அனுப்புங்க"])  # fmt: skip
def test_they_may_keep_the_old_address(keep):
    out = lab.simulate([ADDRESS, keep, "tomorrow evening", "yes"], "ADDRESS_ISSUE", "en", serves_all=True)
    assert out["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text", ["the old address is wrong", "purana address galat hai", "you went to the old address", "not the old address"]
)  # fmt: skip
def test_the_old_address_named_is_not_the_old_address_kept(text):
    assert not nlu.understand(text, MONDAY).old_address


# After unseen set 12, conversations of five to eight messages.


def test_the_area_on_its_own_keeps_the_house_number():
    turns = ["the address is old", "i am now at C-204 Green Valley Apartments", "sector 62 noida 201309"]
    out = lab.simulate([*turns, "no landmark", "yes"], "ADDRESS_ISSUE", "en", serves_all=True)
    line = out["shipment"]["address"]["line1"]
    assert "C-204" in line and "sector 62" in line


@pytest.mark.parametrize(
    "old, new, joined",
    [
        ("now at C-204 Green Valley", "sector 62 noida", "now at C-204 Green Valley, sector 62 noida"),
        ("Flat 12 MG Road", "Flat 21 MG Road", "Flat 21 MG Road"),
        ("Flat 12 MG Road", "21 Park Street", "21 Park Street"),
        ("12", "Rose Villa, 3rd cross", "12, Rose Villa, 3rd cross"),
        ("मकान 214, गली 6", "सेक्टर 4", "मकान 214, गली 6, सेक्टर 4"),
    ],
)
def test_joining_an_address_sent_in_parts(old, new, joined):
    assert nlu.merge_line1(old, new) == joined


@pytest.mark.parametrize(
    "text, landmark",
    [
        ("पास में हनुमान मंदिर है", "हनुमान मंदिर"),
        ("paas mein Hanuman mandir hai", "Hanuman mandir"),
        ("பக்கத்துல ஐயப்பன் கோவில் இருக்கு", "ஐயப்பன் கோவில்"),
        ("there is a medical shop nearby", "medical shop"),
        ("mere paas abhi cash nahi hai", None),
        ("paas me koi nahi hai", None),
    ],
)
def test_the_landmark_may_come_before_we_ask(text, landmark):
    assert nlu.understand(text, MONDAY, "pincode").landmark == landmark


def test_return_it_after_a_refused_discount_is_not_a_yes_to_the_time():
    turns = ["bring it tomorrow evening", "any discount possible?", "then i dont want it, return it"]
    out = lab.simulate(turns, HOME, "en")
    assert out["writes"] == [] and "seller" in out["replies"][-1][0]
    assert lab.simulate([*turns, "yes return"], HOME, "en")["writes"] == ["rto"]
    assert lab.simulate([*turns, "no, bring it"], HOME, "en")["writes"] == []


def test_back_to_the_old_address_after_the_new_one_was_read_back():
    turns = ["address change karna hai", "Plot 62, Udyog Vihar Phase 5, Gurugram", "no landmark", "122016"]
    out = lab.simulate([*turns, "chhodo, purane pate par hi bhej do, wahi sahi hai", "kal subah", "haan"], HOME, "hinglish", serves_all=True)  # fmt: skip
    assert out["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text, slot",
    [
        ("evening. no no morning, evening i have a function", "morning"),
        ("tomorrow evening, no no, not the morning", "evening"),
        ("tomorrow morning. sorry, evening", "evening"),
    ],
)
def test_the_time_they_settle_on(text, slot):
    assert when(text)[1] == slot


def test_online_again_together_with_a_time():
    turns = ["can i pay online", "ok", "yes make it online. and he can come today evening"]
    out = lab.simulate(turns, "COD_NOT_READY", "en")
    assert "already" in out["replies"][-1][0] and "Is this correct" in " ".join(out["replies"][-1])
    assert lab.simulate([*turns, "yes"], "COD_NOT_READY", "en")["writes"] == ["payment-mode", "reattempt"]


@pytest.mark.parametrize("yes", ["haan address bhi sahi hai", "हओ भेज दो", "ஆமா அதுவே போதும்"])
def test_yes_in_long_chats(yes):
    assert booked(["tomorrow evening", yes])[0] == [("15", "evening")]


@pytest.mark.parametrize("no", ["address sahi nahi hai", "time to sahi hai par address galat hai", "address sahi hai kya"])  # fmt: skip
def test_right_is_not_always_a_yes(no):
    assert booked(["tomorrow evening", no])[0] == []
