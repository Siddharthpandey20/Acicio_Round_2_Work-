"""Defects a fresh audit of the live system found, each played as the whole conversation."""

import pytest

from app import lab, nlu

ADDRESS, AWAY, REFUSED = "ADDRESS_ISSUE", "CUSTOMER_NOT_REACHABLE", "CUSTOMER_REFUSED"


def play(reason: str, lang: str, *turns: str) -> dict:
    return lab.simulate(list(turns), reason, lang)


def sent(x: dict, kind: str) -> dict:
    """What the simulated TMS holds after the conversation."""
    assert kind in x["writes"], x["replies"]
    return x["shipment"]["address"] if kind == "address" else x["shipment"]["reattempts"][-1]


def last(x: dict, n: int = -1) -> str:
    return "\n".join(x["replies"][n])


def test_an_address_sent_in_pieces_keeps_its_locality():
    turns = ["B-204 Silver Oak", "Andheri West", "opp Metro station", "400053", "yes correct"]
    x = play(ADDRESS, "en", *turns)
    assert "B-204 Silver Oak, Andheri West" in last(x, -2) and "Metro station" in last(x, -2)
    assert sent(x, "address")["line1"].startswith("B-204 Silver Oak, Andheri West")


def test_two_localities_and_no_house_number_are_kept_too():
    assert nlu.merge_line1("Rose Villa", "Andheri West") == "Rose Villa, Andheri West"


@pytest.mark.parametrize("reason", [AWAY, REFUSED])
def test_yes_after_never_ordered_leads_to_the_return_question(reason):
    x = play(reason, "en", "I never ordered this.", "Yes, correct")
    assert x["writes"] == [] and "cannot be undone" in last(x)
    assert "rto" in play(reason, "en", "I never ordered this.", "Yes, correct", "yes")["writes"]


@pytest.mark.parametrize(
    "lang, text, yes, shown",
    [
        ("en", "please leave it with the security guard tomorrow evening", "yes", "the security guard"),
        ("hinglish", "main bahar hoon, padosi ko de dena kal shaam", "haan", "padosi"),
        ("hi", "कल शाम पड़ोसी को दे दीजिए", "हाँ", "पड़ोसी"),
        ("ta", "நாளை மாலை பக்கத்து வீட்டில் கொடுங்க", "ஆமாம்", "பக்கத்து வீட்டில்"),
    ],
)
def test_who_may_take_the_parcel_is_shown_and_sent(lang, text, yes, shown):
    x = play(AWAY, lang, text, yes)
    assert shown in last(x, -2)
    assert "hand it to" in x["shipment"]["notes"][-1]


@pytest.mark.parametrize(
    "text, who",
    [
        ("don't give it to the neighbour", ""),
        ("guard ko mat dena", ""),
        ("he left it with the neighbour", None),
        ("my neighbour ordered it, give me a call", None),
        ("flat 4 near security office", None),
    ],
)
def test_a_neighbour_is_not_always_the_receiver(text, who):
    assert nlu.hand_to(text) == who


def test_joined_words_keep_the_day():
    x = play(AWAY, "hinglish", "klko sham me bhjdo", "haan")
    assert sent(x, "reattempt")["date"] == "2026-12-15"


def test_the_evaluator_may_send_spaces_and_very_long_text():
    from app.api_eval import MessageRequest, StartRequest

    assert StartRequest(awb=" DLV123 ", tms_api_key="k").awb == "DLV123"
    cut = MessageRequest(text="a " * 5000 + "STOP").text
    assert len(cut) <= 4000 and cut.endswith("STOP")
    with pytest.raises(ValueError):
        StartRequest(awb="DLV 123", tms_api_key="k")


def test_the_handover_wish_does_not_hide_the_call_wish():
    x = play(AWAY, "en", "call before coming, tomorrow evening", "leave it with the guard", "yes")
    note = x["shipment"]["notes"][-1]
    assert "call before coming and hand it to the security guard" in note
