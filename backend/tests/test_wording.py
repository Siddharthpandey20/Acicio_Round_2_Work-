"""Wording that unseen set 6 showed us, and the neighbours of it that must not change."""

from datetime import date

import pytest

from app import engine, lab, nlu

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
