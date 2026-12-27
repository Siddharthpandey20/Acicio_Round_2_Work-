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
