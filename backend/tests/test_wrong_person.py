"""Messages the audit of 27 December found the agent did not handle, played through the public API."""

import pytest

from app import cases, nlu, reader
from tests.conftest import clock


def case_of(cid):
    return cases.by_conversation(cid)


@pytest.mark.parametrize(
    "text",
    ["wrong number, I am not Rahul", "you have the wrong person", "galat number hai bhai", "गलत नंबर है", "ராங் நம்பர்", "is naam ka koi yahan nahi hai"],
)  # fmt: skip
def test_a_stranger_can_never_decide_about_the_parcel(talk, mock, text):
    cid, out = talk(5, text, "yes", "return it", "yes", "cancel")
    case = case_of(cid)
    assert case["outcomes"] == [] and case["pending"] is None
    assert case["needs_human"]["action"] == "Ask the seller for the right number"
    assert len(set(out[1])) == 1 and "?" not in out[1][0]


def test_a_wrong_digit_in_an_address_is_not_a_wrong_person(talk):
    cid, _ = talk(3, "Flat 12, Rose Street, near Shiv temple, 560001", "wrong number, it is 21 not 12")
    assert case_of(cid)["needs_human"] is None


def test_a_customer_who_corrects_themselves_is_served(talk):
    cid, _ = talk(1, "wrong number", "sorry my mistake, deliver tomorrow evening", "yes")
    assert case_of(cid)["booking"]["slot"] == "evening"


@pytest.mark.parametrize(
    "text",
    ["I already received this parcel yesterday", "parcel toh mil gaya kal hi", "पार्सल मिल चुका है", "பார்சல் வந்துருச்சு"],
)  # fmt: skip
def test_a_parcel_that_already_arrived_goes_to_the_desk_and_books_nothing(talk, text):
    cid, _ = talk(1, text)
    case = case_of(cid)
    assert case["needs_human"]["action"] == "Check the delivery record" and case["pending"] is None


@pytest.mark.parametrize("text", ["parcel nahi mila", "parcel kab milega", "did you say it is delivered already?", "mujhe parcel nahi mila abhi tak"])  # fmt: skip
def test_a_parcel_that_did_not_arrive_is_not_received(text):
    assert not nlu.understand(text, clock.now_ist().date()).has("received")


@pytest.mark.parametrize(
    "text",
    ["mera number hata do, dobara message kiya toh complaint karunga", "delete my number", "मेरा नंबर हटा दो", "என் நம்பரை எடுத்துடுங்க"],
)  # fmt: skip
def test_take_my_number_off_is_stop(talk, text):
    cid, out = talk(1, text, "tomorrow evening")
    assert cases.opted_out(case_of(cid)) and out[-1] == []


@pytest.mark.parametrize("text", ["mera number hata ke naya number daalo", "मेरा नंबर हटा कर नया डालो", "change my number"])  # fmt: skip
def test_changing_a_number_is_not_stop(text):
    assert not nlu.understand(text, clock.now_ist().date()).has("opt_out")


@pytest.mark.parametrize(
    "text",
    ["deliver to my office Star Tower fifth floor instead", "send it to third lane, blue gate", "we shifted to Lotus Apartments"],
)  # fmt: skip
def test_a_new_place_without_a_number_is_asked_for_and_kept_from_the_model(talk, text):
    cid, out = talk(1, text)
    assert case_of(cid)["state"] == cases.COLLECTING_ADDRESS and "pincode" in out[1][0]
    assert reader.may_hold_address(nlu.fold(text), nlu.understand(text, clock.now_ist().date()), None)


@pytest.mark.parametrize(
    ("text", "line1"),
    [
        ("the correct address is C/O Ramesh Gupta, 3rd floor, 45/2 MG Road, Andheri East, Mumbai 400069", "C/O Ramesh Gupta, 3rd floor, 45/2 MG Road, Andheri East, Mumbai"),
        ("My pin is 400050, 22 Rose Street, near Apollo pharmacy", "22 Rose Street"),
        ("My Home Towers, Flat 12, 500081", "My Home Towers, Flat 12"),
    ],
)  # fmt: skip
def test_no_left_over_words_in_the_address(text, line1):
    assert nlu.understand(text, clock.now_ist().date(), "address").line1 == line1


def test_a_corrected_address_that_opens_with_the_street_replaces_the_first():
    assert nlu.merge_line1("मकान 9, गली 3", "गली 3, मकान 21") == "गली 3, मकान 21"
    assert nlu.merge_line1("makan 9, gali 3", "gali 5, makan 21") == "gali 5, makan 21"
    assert nlu.merge_line1("Flat 21", "Rose Street") == "Flat 21, Rose Street"


def test_pay_at_the_door_and_the_link(talk):
    _, out = talk(4, "can the courier take card or QR at the door?")
    assert "cash" in out[1][0] and "online" in out[1][0]
    cid, out = talk(1, "i want to pay online", "yes", "do you have the link?")
    if case_of(cid).get("payment_link"):
        assert case_of(cid)["payment_link"] in out[-1][0]


def test_free_delivery_is_not_promised_and_the_day_is_still_taken(talk):
    cid, out = talk(1, "make delivery free and i will accept tomorrow evening", "yes")
    assert "cannot offer" in out[1][0] and case_of(cid)["booking"]["slot"] == "evening"


def test_away_for_every_day_we_can_book(talk):
    _, out = talk(1, "I am away till thursday, come after that")
    assert "3 days ahead" in out[1][0]


@pytest.mark.parametrize(
    "yes",
    ["yes and call me before coming", "haan aur aane se pehle call karna", "ok but call me before you come", "हां और आने से पहले कॉल करना", "ஆமா, வர முன்னாடி கால் பண்ணுங்க"],
)  # fmt: skip
def test_a_yes_with_a_wish_for_the_courier_is_a_yes(talk, yes):
    cid, _ = talk(1, "tomorrow evening", yes)
    assert case_of(cid)["booking"]["slot"] == "evening"


@pytest.mark.parametrize("reply", ["yes but call me first", "ok but call me first and then decide", "no, call me before coming", "yes and call my wife, she will decide"])  # fmt: skip
def test_a_yes_that_depends_on_a_call_is_not(talk, reply):
    cid, _ = talk(1, "tomorrow evening", reply)
    assert case_of(cid)["booking"] is None
