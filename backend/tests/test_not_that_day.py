"""Found by probing on 27 December: a no to a day was offered as a return, and a cash wish after an online one was lost."""

from datetime import date

import pytest

from app import lab, nlu

TODAY = date(2026, 12, 14)  # the lab's Monday


def play(turns, reason="CUSTOMER_NOT_REACHABLE", language="en"):
    return lab.simulate(turns, reason, language, serves_all=True)


@pytest.mark.parametrize(
    "language, text, yes",
    [
        ("ta", "நாளைக்கு வேண்டாம்", "சரி"),
        ("ta", "இன்னைக்கு வேணாம்", "ஆமா"),
        ("ta", "nalaiku vendam", "seri"),
        ("ta", "காலையில வேண்டாம்", "சரி"),
        ("ta", "கால் வேண்டாம்", "சரி"),
        ("hinglish", "kal nahi chahiye", "haan"),
        ("hi", "आज नहीं चाहिए", "हाँ"),
        ("en", "I don't want it tomorrow", "yes"),
        ("en", "dont want it in the morning", "ok"),
    ],
)
def test_a_no_to_a_time_is_not_a_no_to_the_parcel(language, text, yes):
    assert "refuse" not in nlu.understand(text, TODAY).intents
    assert play([text, yes], language=language)["writes"] == []


def test_the_day_they_turned_down_is_not_offered_again():
    assert "Monday 14 Dec" not in play(["I don't want it today"])["replies"][-1][-1]
    assert "Tuesday 15 Dec" not in play(["i dont want it tomorrow"])["replies"][-1][-1]


@pytest.mark.parametrize(
    "language, text, yes",
    [
        ("ta", "எனக்கு இந்த பார்சல் வேண்டாம்", "ஆமா"),
        ("ta", "நாளைக்கு வேண்டாம், பார்சலே வேண்டாம்", "ஆமா"),
        ("hinglish", "mujhe ye order hi nahi chahiye", "haan"),
        ("en", "i dont want it anymore", "yes"),
    ],
)
def test_a_no_to_the_parcel_still_is_one(language, text, yes):
    assert play([text, yes], "CUSTOMER_REFUSED", language)["writes"] == ["rto"]


@pytest.mark.parametrize(
    "text",
    [
        "is online payment possible? no wait i will pay cash",
        "can i pay online? actually cash is fine",
        "upi se kar du? chalo cash hi de dunga",
        "ऑनलाइन हो सकता है? नहीं रहने दो, कैश दूंगा",
        "online payment? illa cash kudukaren",
    ],
)
def test_cash_after_taking_online_back_stays_cash(text):
    assert "prepaid" not in nlu.understand(text, TODAY).intents
    assert "payment-mode" not in play([text, "tomorrow morning", "yes"], "COD_NOT_READY")["writes"]


@pytest.mark.parametrize(
    "text",
    ["cash nahi hai online kar do", "online karo, no i cant pay cash", "i will pay cash, no wait, online please", "no cash, i will pay online"],
)  # fmt: skip
def test_online_after_all_stays_online(text):
    assert "prepaid" in nlu.understand(text, TODAY).intents


@pytest.mark.parametrize(
    "text", ["when will he return?", "will the delivery boy return today", "can he return tomorrow"]
)
def test_the_rider_coming_back_is_not_a_return(text):
    assert "refuse" not in nlu.understand(text, TODAY).intents
    assert play([text, "yes"])["writes"] == []


@pytest.mark.parametrize("text", ["return it", "he can return it", "will he return it to the seller"])
def test_a_return_is_still_a_return(text):
    assert "refuse" in nlu.understand(text, TODAY).intents


@pytest.mark.parametrize("text", ["mat bhejo message", "mat bhejna msg", "मत भेजो मैसेज"])
def test_no_messages_please_is_a_stop_in_any_word_order(text):
    assert play([text], language="hinglish")["writes"] == ["opt-out"]


@pytest.mark.parametrize(
    "text",
    [
        "wapas bhejne ki zaroorat nahi",
        "वापस भेजने की ज़रूरत नहीं",
        "refuse nahi kiya maine",
        "courier wala bola refuse kiya, jhooth",
        "pehle nahi chahiye tha ab chahiye",
        "வேண்டாம்னு சொல்லல",
        "return pannidathinga",
        "is my order cancelled?",
        "order cancel toh nahi hua na?",
        "ரத்து ஆகிடுச்சா",
        "carry bag nahi chahiye",
        "extra charge nahi chahiye",
    ],
)
def test_talk_about_returns_and_other_things_not_wanted_offers_no_return(text):
    assert "refuse" not in nlu.understand(text, TODAY).intents
    assert play([text, "yes"], "CUSTOMER_REFUSED")["writes"] == []


@pytest.mark.parametrize(
    "text",
    ["cancel it", "wapas le jao", "cancel my order please", "venda cancel pannunga", "नहीं चाहिए वापस ले जाओ", "nahi chahiye bhai", "return kar do"],
)  # fmt: skip
def test_people_who_do_not_want_it_are_still_understood(text):
    assert "refuse" in nlu.understand(text, TODAY).intents
