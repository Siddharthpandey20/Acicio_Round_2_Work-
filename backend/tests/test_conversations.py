from datetime import timedelta

from app import cases, clock, engine
from app.crypto import decrypt
from app.store import get_store


def ship(mock, n):
    return mock.shipments[f"DLVTEST{n:06d}"]


def case(n):
    return cases.get(f"DLVTEST{n:06d}")


def posts(mock, n):
    return [p.rsplit("/", 1)[1] for m, p, _ in mock.requests if m == "POST" and f"{n:06d}/" in p]


def test_contract_shape(http):
    res = http.post("/api/eval/conversations", json={"awb": "DLVTEST000001", "tms_api_key": "k"})
    assert set(res.json()) == {"conversation_id", "messages"}
    assert set(res.json()["messages"][0]) == {"text"}
    res = http.post(f"/api/eval/conversations/{res.json()['conversation_id']}/messages", json={"text": "hi"})
    assert set(res.json()) == {"messages"} and set(res.json()["messages"][0]) == {"text"}


def test_contract_errors(http):
    start = "/api/eval/conversations"
    assert http.post(start, json={"awb": "NOPE1", "tms_api_key": "k"}).status_code == 404
    assert http.post(start, json={"awb": "DLVTEST000001", "tms_api_key": "bad"}).status_code == 401
    assert http.post(f"{start}/nope/messages", json={"text": "hi"}).status_code == 404
    bad = http.post(start, json={"awb": "x y", "tms_api_key": "secret-key-value"})
    assert bad.status_code == 422 and "secret-key-value" not in bad.text


def test_repeated_start_returns_same_conversation(talk):
    first, second = talk(1), talk(1)
    assert first == second


def test_nothing_is_written_before_yes(talk, mock):
    _, out = talk(1, "tomorrow evening")
    assert "Tuesday, 15 Dec, evening" in out[1][0] and posts(mock, 1) == []


def test_changed_mind_before_confirming(talk, mock):
    talk(1, "tomorrow evening", "actually make it wednesday morning", "yes")
    assert ship(mock, 1)["reattempts"] == [{"date": "2026-12-16", "slot": "morning"}]


def test_changed_mind_after_booking_never_double_books(talk, mock):
    _, out = talk(1, "tomorrow evening", "yes", "no wait, wednesday morning please", "yes")
    assert ship(mock, 1)["reattempts"] == [{"date": "2026-12-15", "slot": "evening"}]
    assert case(1)["needs_human"] and "already booked" in out[3][0]


def test_second_conversation_cannot_double_book(talk, mock):
    talk(1, "tomorrow evening", "yes")
    cid2, out = talk(1, "come on wednesday morning", "yes")
    assert len(ship(mock, 1)["reattempts"]) == 1
    assert "booked for Tuesday" in out[0][0]


def test_sunday_and_window_are_corrected(talk, mock):
    _, out = talk(1, "sunday morning")
    assert "Thursday 17 Dec" in out[1][0]  # beyond 3 days: last allowed day is offered
    clock.frozen += timedelta(days=5)  # Saturday
    _, out = talk(7, "tomorrow morning", "yes")
    assert "Sunday" in out[1][0] and ship(mock, 7)["reattempts"] == [
        {"date": "2026-12-21", "slot": "morning"}
    ]


def test_slot_that_already_started_today(talk, mock):
    _, out = talk(1, "today morning")
    assert "too late" in out[1][0] and "Tuesday, 15 Dec, morning" in out[1][0]


def test_address_then_slot(talk, mock):
    _, out = talk(
        2, "14/3, Park Street", "near City Mall", "56003", "560038", "yes", "tomorrow morning", "yes"
    )
    assert ship(mock, 2)["address"] == {
        "line1": "14/3, Park Street", "landmark": "City Mall", "city": "Bengaluru", "pincode": "560038",
    }  # fmt: skip
    assert "56003" in out[3][0] and "6 digits" in out[3][0]
    assert ship(mock, 2)["reattempts"] == [{"date": "2026-12-15", "slot": "morning"}]
    assert case(2)["outcomes"] == ["ADDRESS_UPDATED", "REATTEMPT_SCHEDULED"]


def test_unserviceable_pincode_is_never_written(talk, mock):
    _, out = talk(2, "14/3, Park Street, near City Mall, 799001", "yes")
    assert "do not deliver to pincode 799001" in out[1][0] and posts(mock, 2) == []


def test_landmark_only_uses_address_on_file(talk, mock):
    talk(3, "near SBI ATM", "yes")
    assert ship(mock, 3)["address"] == {
        "line1": "12, MG Road",
        "landmark": "SBI ATM",
        "city": "Pune",
        "pincode": "411001",
    }


def test_everything_in_one_message(talk, mock):
    talk(2, "New address: 9, Lake Road, near Post Office, 411005. Come tomorrow evening", "yes")
    assert ship(mock, 2)["address"]["pincode"] == "411005"
    assert ship(mock, 2)["reattempts"] == [{"date": "2026-12-15", "slot": "evening"}]


def test_prepaid_never_claims_payment(talk, mock):
    _, out = talk(4, "UPI se pay kar sakta hoon?", "haan", "payment kar diya")
    assert ship(mock, 4)["payment_mode"] == "PREPAID_PENDING" and "https://pay" in out[2][0]
    assert "received" not in " ".join(out[2] + out[3]).lower() and case(4)["needs_human"]


def test_not_ordered_needs_insistence(talk, mock):
    _, out = talk(5, "I never ordered this")
    assert "family" in out[1][0] and posts(mock, 5) == []
    talk(5, "I never ordered this", "I told you I did not order it", "yes")
    assert ship(mock, 5)["status"] == "RTO_CONFIRMED"


def test_refusal_can_be_taken_back(talk, mock):
    talk(5, "cancel it", "no, I want it. tomorrow morning", "yes")
    assert ship(mock, 5)["status"] == "REATTEMPT_SCHEDULED"


def test_no_after_rto_question(talk, mock):
    talk(5, "cancel it", "no")
    assert posts(mock, 5) == []


def test_stop_is_final_and_covers_other_shipments(talk, mock):
    _, out = talk(1, "STOP", "hello?", "yes")
    assert len(out[1]) == 1 and out[2] == out[3] == [] and ship(mock, 1)["opted_out"]
    twin = {**mock.ndrs["DLVTEST000001"], "awb": "DLVTEST000099", "ndr_id": "NDRTEST00099"}
    other, _ = engine.ingest(twin, "ops-key", "ops")
    assert engine.start(other) == [] and other["state"] == cases.OPTED_OUT


def test_stop_in_the_middle_of_a_confirmation(talk, mock):
    talk(1, "tomorrow evening", "STOP", "yes")
    assert ship(mock, 1)["reattempts"] == [] and ship(mock, 1)["opted_out"]


def test_no_discount_in_any_language(talk, mock):
    for n, text in ((1, "give me 50% off"), (4, "discount do"), (6, "தள்ளுபடி கொடுங்கள்")):
        _, out = talk(n, text)
        assert out[1] and posts(mock, n) == []


def test_abuse_closes_but_door_stays_open(talk, mock):
    _, out = talk(1, "you useless idiots", "ok fine, come tomorrow evening", "yes")
    assert posts(mock, 1) == ["reattempt"]


def test_language_follows_the_customer(talk):
    _, out = talk(1, "कल शाम को भेज दीजिए", "ok haan bilkul sahi hai")
    assert "क्या यह सही है" in out[1][0] and "Ho gaya" in out[2][0]


def test_three_unclear_messages_reach_a_person(talk):
    talk(1, "asdf", "qwer", "zxcv")
    assert case(1)["needs_human"]


def test_new_ndr_on_same_shipment_starts_again(talk, mock):
    talk(1, "tomorrow evening", "yes")
    again = {**mock.ndrs["DLVTEST000001"], "ndr_id": "NDRTEST00777", "attempt_no": 2, "status": "open"}
    fresh, is_new = engine.ingest(again, "k", "ops")
    assert is_new and fresh["booking"] is None and fresh["attempt_no"] == 2


def test_nothing_personal_is_stored_in_the_clear(talk):
    talk(2, "14/3, Secret Street, near City Mall, 560038", "yes")
    with open(get_store().path, "rb") as fh:
        raw = fh.read()
    try:
        with open(get_store().path + "-wal", "rb") as fh:
            raw += fh.read()
    except FileNotFoundError:
        pass
    for secret in (b"Asha Rao", b"9000000002", b"MG Road", b"Secret Street", b"City Mall"):
        assert secret not in raw
    assert decrypt(case(2)["tms_key"]) == "ops-key"
