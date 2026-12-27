"""Typing as it really is: typos, no commas, stretched words, greetings and pictures around a yes. Every sentence is new.

`scripts/noise.py` does the same to all known conversations. A message we no longer understand may be asked again.
"""

from datetime import date

import pytest

from app import lab, lastlook, nlu

MONDAY = date(2026, 12, 14)
NR, ADDRESS, CASH = "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY"


def booked(turns, language="en", reason=NR):
    x = lab.simulate(turns, reason, language, serves_all=True)
    got = x["record"]["booking"]
    return (got["date"][-2:], got["slot"]) if got else None, x


@pytest.mark.parametrize(
    "text, slot",
    [
        ("I get home by 8pm so anytime after 8pm tomorrow", "evening"),
        ("tomorrow after 9pm", "evening"),
        ("around 10 p.m. tomorrow", "evening"),
        ("tomorrow after 9:30 pm", "evening"),
        ("tomorrow by 10 am", "morning"),
        ("tomorrow before 12 pm", "morning"),
        ("tomorrow after 5", "evening"),
    ],
)
def test_am_and_pm_count_after_every_little_word(text, slot):
    assert nlu.understand(text, MONDAY).slot == slot


def test_the_last_look_compares_the_clock():
    chat = [{"said": "tomorrow, only after 9 pm"}, {"said": "yes"}]
    assert lastlook.clock_objects(chat, "morning") and not lastlook.clock_objects(chat, "evening")
    assert not lastlook.clock_objects([{"said": "busy till 8 pm today, tomorrow morning"}], "morning")
    assert lastlook.clock_objects([{"said": "tomorrow 9 am"}], "evening")
    assert not lastlook.clock_objects([{"said": "tomorrow 6"}], "morning")


@pytest.mark.parametrize(
    "language, text, when",
    [
        ("hinglish", "kal bank jana hai parso subah bhej dena", ("16", "morning")),
        ("hinglish", "kal nahi parso shaam ko bhej do", ("16", "evening")),
        ("hinglish", "kal bhej do subah nahi shaam", ("15", "evening")),
        ("en", "we have a function tomorrow day after morning is good", ("16", "morning")),
        ("en", "not tomorrow wednesday evening please", ("16", "evening")),
        ("en", "thursday morning not evening", ("17", "morning")),
        ("hi", "कल डॉक्टर के पास जाना है परसों दोपहर में भेज दीजिए", ("16", "afternoon")),
        ("ta", "நாளைக்கு கல்யாணம் இருக்கு புதன்கிழமை காலைல வாங்க", ("16", "morning")),
    ],
)  # fmt: skip
def test_two_thoughts_without_a_comma(language, text, when):
    assert booked([text, "yes"], language)[0] == when


@pytest.mark.parametrize(
    "yes",
    ["Hello sir, yes please", "arre haan bhaiya", "yes 🙏🙂", "vanakkam anna, aama", "नमस्ते जी, हाँ", "yesss pleaseee", "yes taht's right", "go aehad", "yes plesae"],
)  # fmt: skip
def test_a_yes_with_a_greeting_a_smile_or_a_typo(yes):
    assert booked(["tomorrow evening", yes])[0] == ("15", "evening")


@pytest.mark.parametrize(
    "no", ["hello, who is this?", "yes, nto tomorrow", "yes but wiat", "yes 🤔", "hello sir, no"]
)
def test_what_is_not_a_yes_stays_not_a_yes(no):
    assert booked(["tomorrow evening", no])[0] is None


@pytest.mark.parametrize(
    "typed, meant", [("wed bfeore noon", ("16", "morning")), ("tomorrow atfer 5", ("15", "evening")), ("wendesday sbuah", ("16", "morning"))]
)  # fmt: skip
def test_typos_in_the_words_that_carry_the_time(typed, meant):
    u = nlu.understand(typed, MONDAY)
    assert (u.date[-2:], u.slot) == meant


def test_a_typo_that_fits_two_days_is_asked():
    assert nlu.understand("tursday morning", MONDAY).date is None


@pytest.mark.parametrize("word", ["mat", "subha", "form", "won", "suman", "raju", "nagar"])
def test_real_words_and_names_are_not_repaired(word):
    assert nlu.unswap(word) == word


@pytest.mark.parametrize(
    "language, text, line1",
    [
        ("en", "new place is B-1204, Prestige Lakeside, Whitefield, near Forum mall, 560066", "B-1204, Prestige Lakeside, Whitefield"),
        ("en", "we shifted to flat 7, Green Park road, near metro station, 560066", "flat 7, Green Park road"),
        ("hi", "पता बदल गया है, अब मकान नंबर 45, शास्त्री नगर, मंदिर के पास, 452001", "मकान नंबर 45, शास्त्री नगर"),
        ("ta", "புது வீடு 12/3 அண்ணா நகர் 2வது தெரு, பள்ளி பக்கத்தில், 625001", "12/3 அண்ணா நகர் 2வது தெரு"),
        ("en", "Gupta Niwas, 45 MG Road, near bank, 452001", "Gupta Niwas, 45 MG Road"),
        ("en", "Sunrise Apartments 45, MG Road, near bank, 452001", "Sunrise Apartments 45, MG Road"),
    ],
)  # fmt: skip
def test_the_courier_reads_the_address_and_nothing_else(language, text, line1):
    assert nlu.understand(text, MONDAY, "address").line1 == line1


def test_a_misspelled_house_label_is_not_a_landmark():
    x = booked(
        ["pin 226010", "Gomti nagar, Vikas Khand road", "huse 205", "near Lohia park", "yes"], reason=ADDRESS
    )[1]
    assert all("Landmark: huse" not in t for r in x["replies"] for t in r)


@pytest.mark.parametrize(
    "language, text",
    [("ta", "வேண்டாம் வீட்டுக்கே வாங்க"), ("ta", "venam veetuke vaanga"), ("en", "no need, just come home"), ("ta", "innaiku venam vaanga budhan")],
)  # fmt: skip
def test_come_home_is_never_a_return(language, text):
    x = booked([text, "சரி" if language == "ta" else "ok", "yes"], language)[1]
    assert "rto" not in x["writes"] and not nlu.understand(text, MONDAY).has("refuse")


@pytest.mark.parametrize(
    "text", ["வேண்டாம் வராதீங்க", "nahi chahiye, ghar mat aana", "do not come home, send it back"]
)
def test_a_refusal_with_the_word_home_is_still_a_refusal(text):
    assert not nlu.understand(text, MONDAY).has("wants")


def test_yes_and_online_answers_a_time_and_a_payment_read_together():
    turns = ["kal subah aana", "online bhi kar sakta hu kya", "haan online kar do"]
    assert set(booked(turns, "hinglish", CASH)[1]["writes"]) == {"payment-mode", "reattempt"}
    assert booked(["kal subah aana", "online kar do"], "hinglish", CASH)[1]["writes"] == []


def test_the_same_question_is_not_asked_a_third_time():
    turns = ["kal subah aana", "online payment", "online payment", "online payment"]
    x = booked(turns, "hinglish", CASH)[1]
    assert x["record"]["needs_human"] and x["writes"] == []


@pytest.mark.parametrize(
    "question", ["will the courier call me before coming?", "can he leave it with the security guard?", "can you deliver to my neighbour Mrs Rao in 302 if I'm out?"]
)  # fmt: skip
def test_a_wish_after_the_booking_is_noted_and_not_promised(question):
    when, x = booked(["tomorrow evening", "yes", question])
    assert (
        when == ("15", "evening") and "cannot promise" in x["replies"][-1][0] and x["writes"] == ["reattempt"]
    )


def test_card_at_the_door_is_answered():
    x = booked(["tomorrow evening", "yes", "can i pay by card to the delivery boy?"])[1]
    assert "only confirm cash" in x["replies"][-1][0]


@pytest.mark.parametrize("text", ["आज के बाद मुझे तंग मत करना", "aaj ke baad mujhe pareshan mat karna"])
def test_do_not_bother_me_after_today_is_a_stop(text):
    assert booked([text], "hi")[1]["writes"] == ["opt-out"]


def test_do_not_bother_me_is_asked_about():
    x = booked(["tang mat karo yaar", "kal shaam bhej do", "haan"], "hinglish")
    assert "STOP" in x[1]["replies"][1][0] and x[0] == ("15", "evening")


@pytest.mark.parametrize("text", ["तुम लोग बेकार हो, परेशान मत करो।", "tum log bekaar ho, pareshan mat karo"])
def test_an_insult_with_do_not_bother_me_is_closed_politely(text):
    x = booked([text], "hi")[1]
    assert x["writes"] == [] and "STOP" not in x["replies"][1][0].split("\n")[0]
