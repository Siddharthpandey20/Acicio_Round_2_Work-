"""What the first run of set 17 missed, by cause. The sentences here are new; the set itself stays as it was played."""

from datetime import date

import pytest

from app import lab, nlu

MONDAY = date(2026, 12, 14)


def play(turns, language="hinglish", reason="CUSTOMER_NOT_REACHABLE"):
    x = lab.simulate(turns, reason, language, serves_all=True)
    got = x["record"]["booking"]
    return x["writes"], (got["date"][-2:], got["slot"]) if got else None


@pytest.mark.parametrize("text, day", [("guruvaar shaam", "17"), ("mangalvaar ko subah", "15"), ("budhvar dopahar", "16"), ("veervaar ko shaam", "17")])  # fmt: skip
def test_weekdays_with_a_v(text, day):
    assert nlu.understand(text, MONDAY).date[-2:] == day


def test_a_floor_and_an_age_are_not_an_address():
    text = "Wednesday 11 am. I am 69 and live on the 4th floor, no lift"
    assert not nlu.understand(text, MONDAY).has_address
    assert play([text, "Yes, correct"], "en")[1] == ("16", "morning")
    assert nlu.understand("Flat 402, 4th floor, Lake Road, near school, 560066", MONDAY).line1.startswith(
        "Flat 402"
    )


@pytest.mark.parametrize(
    "ask, yes, when",
    [
        ("16 ko shaam", "haan ji 16 hi sahi hai", ("16", "evening")),
        ("16 ko shaam", "ஆமா 16 தான்", ("16", "evening")),
        ("16 ko shaam", "haan 17 hi", None),
        ("kal shaam", "haan, aur is baar pakka aana", ("15", "evening")),
    ],
)
def test_a_yes_that_names_the_day_again(ask, yes, when):
    assert play([ask, yes])[1] == when


def test_does_the_second_visit_cost_anything():
    assert play(["kal subah", "dobara aane ke paise to nahi loge?", "theek hai, haan"])[1] == (
        "15",
        "morning",
    )


def test_a_return_with_our_warning_in_their_words():
    assert play(["nahi chahiye, wapas bhej do", "haan pata hai wapas nahi aayega, bhej do wapas"])[0] == [
        "rto"
    ]


def test_a_wish_to_pay_online_is_heard_while_the_time_is_still_open():
    x = lab.simulate(
        ["parso paise milenge", "online kar sakte ho kya", "shaam", "haan"],
        "COD_NOT_READY",
        "hinglish",
        serves_all=True,
    )
    assert "Online payment ho sakta hai" in x["replies"][2][0] and "Kaunsa time" in x["replies"][2][0]
    assert set(x["writes"]) == {"payment-mode", "reattempt"}
