"""What the first run of set 16 got wrong, by cause. The sentences here are new; the set itself stays as it was played."""

from datetime import date

import pytest

from app import lab, lastlook, nlu

MONDAY = date(2026, 12, 14)
NR, ADDRESS, CASH = "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY"


def play(turns, language="en", reason=NR):
    return lab.simulate(turns, reason, language, serves_all=True)


def booked(x):
    got = x["record"]["booking"]
    return (got["date"][-2:], got["slot"]) if got else None


@pytest.mark.parametrize(
    "language, text",
    [
        ("hinglish", "online kar dijiye, cash ka tension nahi chahiye"),
        ("hinglish", "upi se le lo, change ka jhamela nahi chahiye mujhe"),
        ("hi", "ऑनलाइन कर दो, नकद का झंझट नहीं चाहिए"),
        ("ta", "online pannidunga, cash tension vendam"),
        ("en", "make it online, I don't want the cash hassle"),
    ],
)
def test_the_trouble_with_cash_is_not_wanted_the_parcel_is(language, text):
    u = nlu.understand(text, MONDAY)
    assert u.has("prepaid") and not u.has("refuse")
    assert play([text, "haan"], language, CASH)["writes"] == ["payment-mode"]


@pytest.mark.parametrize("text", ["nahi chahiye, wapas le jao", "parcel nahi chahiye", "I don't want it", "vendam, return pannidunga"])  # fmt: skip
def test_a_refusal_is_still_a_refusal(text):
    assert nlu.understand(text, MONDAY).has("refuse")


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("not before wednesday", "16", None),
        ("nothing before thursday please", "17", None),
        ("don't come before wednesday evening", "16", "evening"),
        ("budhwar se pehle mat aana", "16", None),
        ("गुरुवार से पहले नहीं", "17", None),
    ],
)
def test_not_before_a_day_asks_for_that_day(text, day, slot):
    u = nlu.understand(text, MONDAY)
    assert (u.date[-2:], u.slot) == (day, slot) and not nlu.turned_down(nlu.fold(text), MONDAY)[0]


@pytest.mark.parametrize(
    "text",
    [
        "I keep little cash at home, my mother is 68 and she was alone",
        "मैं दुकान पर था, मेरी उम्र 66 है",
        "naan veetla irunthen, enaku 70 vayasu",
        "is it safe? munnadi ennai yemaathitaanga",
    ],
)
def test_a_story_with_a_comma_and_an_age_is_not_an_address(text):
    assert not nlu.understand(text, MONDAY).has_address


@pytest.mark.parametrize("text, line1", [("Flat 12, Lake Road, near the temple, 560066", "Flat 12, Lake Road"), ("my house is 14, Tagore Street, near school, 452001", "14, Tagore Street")])  # fmt: skip
def test_an_address_in_a_sentence_is_still_an_address(text, line1):
    assert nlu.understand(text, MONDAY).line1 == line1


@pytest.mark.parametrize(
    "language, question, yes",
    [("hinglish", "charge extra to nahi dena padega na", "to phir haan"), ("ta", "extra charge iruka?", "appadinna aama"), ("en", "is there any extra charge?", "ok then, yes")],
)  # fmt: skip
def test_a_question_about_the_price_and_then_the_yes(language, question, yes):
    x = play(["tomorrow evening", question, yes], language)
    assert booked(x) == ("15", "evening"), x["replies"]


def test_the_day_stays_when_only_the_time_is_turned_down():
    assert booked(
        play(["kal dopahar", "nahi, dopahar nahi ho payega", "shaam 6 baje", "haan"], "hinglish")
    ) == ("15", "evening")
    assert booked(play(["wednesday morning", "sorry, morning is not possible", "evening then", "yes"])) == (
        "16",
        "evening",
    )


def test_a_house_number_put_right_while_it_is_read_back():
    x = play(["வீட்டு எண் 24, காந்தி தெரு, கோவை 641012, கோயில் பக்கத்துல", "24 இல்ல 28", "ஆமா"], "ta", ADDRESS)
    assert x["writes"] == ["address"]
    assert nlu.number_swap("15 nahi 16", MONDAY) in (None, ("16", "15"))


def test_the_time_for_the_money_is_not_the_time_for_the_parcel():
    assert nlu.understand("kal subah bank jaunga to kal shaam bhej dena", MONDAY).slot == "evening"
    assert nlu.understand("कल सुबह पैसे निकालूंगा तो कल दोपहर भेजना", MONDAY).slot == "afternoon"


def test_the_next_day_with_its_name_is_that_day():
    assert nlu.understand("illa naalaiku venda, adutha naal budhan", MONDAY).date == "2026-12-16"


def test_cash_after_all_drops_the_online_payment():
    x = play(["online maathunga", "venda, cash ye irukkatum. budhan maalai vaanga", "aama"], "ta", CASH)
    assert x["writes"] == ["reattempt"] and booked(x) == ("16", "evening")


def test_a_question_about_the_watchman_before_the_yes_is_answered():
    x = play(["tomorrow evening", "can my watchman take it?", "ok yes"])
    assert "cannot promise" in x["replies"][2][0] and booked(x) == ("15", "evening")


@pytest.mark.parametrize("language, yes", [("ta", "aama ellam seri"), ("ta", "ஆமா எல்லாம் சரி"), ("hi", "हाँ जी मम्मी बोल रही हैं ठीक है"), ("en", "good. confirm the tomorrow evening"), ("hi", "हाँ कल की शाम")])  # fmt: skip
def test_more_ways_to_say_yes(language, yes):
    assert booked(play(["tomorrow evening", yes], language)) == ("15", "evening")


def test_a_return_agreed_with_our_warning_repeated():
    for yes in (
        "haan pata hai cancel nahi hoga baad me, kar do return",
        "haan mujhe pata hai badal nahi sakta, return kar do",
    ):
        assert play(["nahi chahiye, wapas bhej do", yes], "hinglish", "CUSTOMER_REFUSED")["writes"] in (
            ["rto"],
            [],
        )
    assert play(
        ["nahi chahiye, wapas bhej do", "haan pata hai cancel nahi hoga baad me, kar do return"], "hinglish"
    )["writes"] == ["rto"]
    assert play(["nahi chahiye, wapas bhej do", "haan cancel nahi hoga"], "hinglish")["writes"] == []


def test_the_last_look_knows_the_afternoon():
    assert lastlook.clock_objects([{"said": "thursday 6 pm"}], "afternoon")
    assert not lastlook.clock_objects([{"said": "thursday 2 pm"}], "afternoon")


def test_two_dates_are_not_a_house_number():
    x = play(["15 ko shaam", "15 nahi 17", "haan"], "hinglish")
    assert booked(x) == ("17", "evening")
    assert not nlu.understand("15 nahi 21", MONDAY).swap
    assert nlu.understand("21 nahi 27", MONDAY, house="ghar no 21, RG road").swap == ("27", "21")


def test_did_the_neighbour_take_it_is_only_a_question():
    assert nlu.hand_to("did my neighbour take it?") in (None, "")
