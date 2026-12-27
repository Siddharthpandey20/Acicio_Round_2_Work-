"""The desk's own rules: who has a case, what is still owed to the customer, and one status for every count."""

import re
from datetime import timedelta

import pytest

from app import cases, clock, engine, rollout
from tests.conftest import sign_in

A = "DLVTEST{:06d}".format
OPS = "/api/ops/shipments/"
TABS = ("desk", "waiting", "tms", "resolved", "returned", "closed")


@pytest.fixture
def desk(mock, http):
    for n in mock.ndrs.values():
        engine.start(engine.ingest(n, "k", "ops")[0])
    return http


def ask_for_a_person(n=1):
    engine.handle(A(n), "I want to talk to a person")
    return cases.get(A(n))["needs_human"]


# Handing back ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("ask", [True, False])
def test_an_unanswered_request_survives_the_hand_back(desk, ask):
    asked = ask_for_a_person()
    desk.post(OPS + A(1) + "/takeover")
    row = desk.post(OPS + A(1) + "/release", json={"ask": ask}).json()
    assert row["needs_human"] == asked and row["takeover"] is None and row["status"] == "desk"
    assert desk.get("/api/ops/shipments?view=desk").json()["total"] == 1
    assert row["timeline"][-1]["title"] == "Fatima returned it to the desk queue"


def test_a_reply_closes_the_request(desk):
    ask_for_a_person()
    desk.post(OPS + A(1) + "/takeover")
    desk.post(OPS + A(1) + "/messages", json={"text": "Hello, Fatima here"})
    row = desk.post(OPS + A(1) + "/release", json={}).json()
    assert row["needs_human"] is None and row["unread"] == 0 and row["status"] == "talking"


def test_a_tms_change_closes_the_request(desk):
    ask_for_a_person()
    desk.post(OPS + A(1) + "/takeover")
    change = {"kind": "reattempt", "payload": {"date": "2026-12-15", "slot": "evening"}}
    assert desk.post(OPS + A(1) + "/actions", json=change).json()["result"] == "accepted"
    row = desk.post(OPS + A(1) + "/release", json={}).json()
    assert row["needs_human"] is None and row["status"] == "booked"


def test_handled_needs_a_note_and_the_note_hides_numbers(desk):
    ask_for_a_person()
    desk.post(OPS + A(1) + "/takeover")
    assert desk.post(OPS + A(1) + "/release", json={"handled": True, "note": " "}).status_code == 422
    assert cases.get(A(1))["takeover"]
    body = {"handled": True, "note": "Called on 98765 43210, wants no change"}
    row = desk.post(OPS + A(1) + "/release", json=body).json()
    last = row["timeline"][-1]
    assert row["needs_human"] is None and last["title"] == "Fatima marked it as handled"
    assert last["data"]["detail"] == "Called on [NUMBER], wants no change"


def test_a_message_during_the_takeover_is_not_lost(desk):
    desk.post(OPS + A(1) + "/takeover")
    engine.handle(A(1), "hello?")
    row = desk.post(OPS + A(1) + "/release", json={}).json()
    assert (
        row["status"] == "desk" and row["needs_human"]["reason"] == "Customer wrote and nobody has answered"
    )


def test_an_operator_can_leave_a_case_for_a_colleague(desk):
    desk.post(OPS + A(1) + "/takeover")
    desk.post(OPS + A(1) + "/messages", json={"text": "I will check with the hub"})
    row = desk.post(OPS + A(1) + "/release", json={"desk": True}).json()
    assert row["status"] == "desk" and row["takeover"] is None


# Taking over from a colleague ----------------------------------------------------------------------------------


def test_taking_over_from_a_colleague_names_both(desk):
    asked = ask_for_a_person()
    desk.post(OPS + A(1) + "/takeover")
    karan = sign_in("Karan")
    assert karan.post(OPS + A(1) + "/takeover").status_code == 409
    assert karan.post(OPS + A(1) + "/takeover", json={"from": "Meera"}).status_code == 409
    row = karan.post(OPS + A(1) + "/takeover", json={"from": "Fatima"}).json()
    assert row["takeover"]["by"] == "Karan" and row["needs_human"] == asked
    assert row["timeline"][-1]["title"] == "Karan took over from Fatima"
    assert desk.post(OPS + A(1) + "/messages", json={"text": "hi"}).status_code == 409
    assert karan.post(OPS + A(1) + "/messages", json={"text": "hi"}).status_code == 200


def test_an_old_summary_stays_outdated_after_a_change_of_operator(desk, mock):
    engine.handle(A(1), "tomorrow evening")
    desk.post(OPS + A(1) + "/takeover")
    desk.post(OPS + A(1) + "/messages", json={"text": "Are you at home on weekdays?"})
    karan = sign_in("Karan")
    karan.post(OPS + A(1) + "/takeover", json={"from": "Fatima"})
    karan.post(OPS + A(1) + "/release", json={})
    engine.handle(A(1), "yes")
    assert mock.shipments[A(1)]["next_attempt"] is None


def test_the_queue_filters_by_owner(desk):
    desk.post(OPS + A(1) + "/takeover")
    sign_in("Karan").post(OPS + A(2) + "/takeover")

    def found(owner):
        page = desk.get("/api/ops/shipments", params={"view": "all", "owner": owner}).json()
        assert page["owners"] == ["Fatima", "Karan"]
        return {r["awb"] for r in page["rows"]}

    assert found("@me") == {A(1)} and found("Karan") == {A(2)}
    assert found("@none") == {A(n) for n in range(3, 8)}


def test_the_reason_stays_after_a_takeover(desk):
    ask_for_a_person()
    before = desk.get(OPS + A(1)).json()["next_action"]
    row = desk.post(OPS + A(1) + "/takeover").json()
    assert row["next_action"] == before and row["needs_human"]


# One status, one count -------------------------------------------------------------------------------------------


def test_every_shipment_is_in_one_tab_and_all_pages_agree(desk, mock):
    for text in ("tomorrow evening", "yes"):
        engine.handle(A(1), text)
    for text in ("Flat 12, Lily Residency, Station Road, 411001", "opposite the post office", "yes"):
        engine.handle(A(2), text)
    for text in ("I don't want it", "yes, return it"):
        engine.handle(A(5), text)
    engine.handle(A(4), "STOP")
    for text in ("tomorrow evening", "yes", "I want to talk to a person"):
        engine.handle(A(6), text)

    def row(n):
        return desk.get(OPS + A(n)).json()

    assert row(2)["outcomes"] == ["ADDRESS_UPDATED"] and row(2)["status"] == "changed" and not row(2)["done"]
    assert row(6)["booking"] and row(6)["status"] == "desk"
    queue = desk.get("/api/ops/shipments?view=all").json()
    n = queue["counts"]
    assert sum(n[t] for t in TABS) == n["all"] == queue["total"] == 7
    assert (n["desk"], n["resolved"], n["returned"], n["closed"], n["waiting"]) == (1, 1, 1, 1, 3)
    listed = [r["awb"] for t in TABS for r in desk.get(f"/api/ops/shipments?view={t}").json()["rows"]]
    assert len(listed) == len(set(listed)) == 7
    o = desk.get("/api/ops/overview").json()
    book = desk.get("/api/ops/intelligence").json()["ledger"]
    line = {x["key"]: x["count"] for x in book["lines"]}
    assert n["desk"] == o["needs_human"] == line["desk"]
    assert n["resolved"] == o["fixed"] == book["resolved"] == line["booked"]
    assert n["open"] == o["open"] == book["unresolved"]["count"] == 4
    assert o["accepted"] == n["changed"] == 3 and line["changed"] == 1


def test_only_the_tms_can_call_a_shipment_delivered(desk):
    for text in ("tomorrow evening", "yes"):
        engine.handle(A(1), text)
    assert desk.get("/api/ops/overview").json()["delivered"] == 0
    for n in (1, 3):
        case = cases.get(A(n))
        case["tms_status"] = "delivered"
        cases.save(case)
    row = desk.get(OPS + A(1)).json()
    assert row["status"] == "delivered" and cases.tab(cases.get(A(1))) == "resolved"
    assert cases.tab(cases.get(A(3))) == "closed"  # delivered without a slot from us
    assert desk.get("/api/ops/overview").json()["fixed"] == 1


def test_the_queue_opens_on_what_needs_a_person(desk):
    assert desk.get("/api/ops/shipments").json()["view"] == "waiting"
    ask_for_a_person()
    page = desk.get("/api/ops/shipments").json()
    assert page["view"] == "desk" and page["total"] == 1


def test_an_untouched_shipment_is_the_agents_work(desk):
    rows = {r["awb"]: r for r in desk.get("/api/ops/shipments?view=waiting").json()["rows"]}
    assert rows[A(2)]["status"] == "no_reply" and rows[A(2)]["next_action"] == "Agent waits for address"
    assert rows[A(1)]["next_action"] == "Agent waits for a reply"


def test_the_step_filter_takes_a_status_or_a_step_or_a_list(desk):
    def found(step):
        return {
            r["awb"]
            for r in desk.get(f"/api/ops/shipments?view=all&per_page=100&state={step}").json()["rows"]
        }

    everyone = found("")
    assert found("no_reply") == everyone
    ask_for_a_person()
    step = cases.get(A(1))["state"]
    assert found("no_reply") == everyone - {A(1)}
    assert found("desk") == {A(1)} == found(step)
    assert found(f"no_reply,{step}") == everyone


def test_waiting_means_a_customer_without_an_answer(desk):
    assert all(r["waiting_since"] is None for r in desk.get("/api/ops/shipments?view=all").json()["rows"])
    ask_for_a_person(3)
    rows = desk.get("/api/ops/shipments?view=all&sort=waiting").json()["rows"]
    assert rows[0]["awb"] == A(3) and rows[0]["waiting_since"] == cases.get(A(3))["last_customer_at"]
    assert all(r["waiting_since"] is None for r in rows[1:])


def test_a_dispute_stays_visible_after_the_booking(desk):
    for text in ("Your rider never called me!", "tomorrow evening", "yes"):
        engine.handle(A(1), text)
    row = desk.get(OPS + A(1)).json()
    assert row["status"] == "booked" and row["dispute_open"] and row["next_action"] == "Decide the dispute"
    assert row["priority"]["score"] == sum(r["points"] for r in row["priority"]["reasons"]) == 15
    assert row["dispute"]["message_id"] in {m["id"] for m in row["messages"]}
    assert desk.get("/api/ops/shipments").json()["counts"]["disputed"] == 1
    assert desk.get("/api/ops/overview").json()["disputes_open"] == 1
    desk.post(OPS + A(1) + "/dispute", json={"verdict": "not_established", "note": "No call log"})
    assert desk.get("/api/ops/overview").json()["disputes_open"] == 0


# Pincode ------------------------------------------------------------------------------------------------------------


def test_pincode_line_shows_only_what_the_tms_answered(desk):
    assert desk.get(OPS + A(2)).json()["pincode_check"] is None
    engine.handle(A(2), "Flat 7, Palm Court, Lake Road, 41100")  # five digits, never sent to the TMS
    assert desk.get(OPS + A(2)).json()["pincode_check"] is None
    engine.handle(A(2), "999999")
    no = desk.get(OPS + A(2)).json()["pincode_check"]
    assert (no["pincode"], no["serviceable"]) == ("999999", False)
    engine.handle(A(2), "411001")
    yes = desk.get(OPS + A(2)).json()["pincode_check"]
    assert (yes["pincode"], yes["serviceable"]) == ("411001", True) and yes["at"]


def test_an_operators_pincode_check_is_recorded_too(desk):
    desk.post(OPS + A(1) + "/takeover")
    change = {"kind": "address", "payload": {"line1": "9, Hill View", "pincode": "999999"}}
    assert desk.post(OPS + A(1) + "/actions", json=change).status_code == 409
    assert desk.get(OPS + A(1)).json()["pincode_check"]["serviceable"] is False


# The phone number ------------------------------------------------------------------------------------------------------


def test_only_the_holder_sees_the_number_and_no_other_answer_holds_it(desk, caplog):
    number = "9000000001"
    ask_for_a_person()
    assert desk.post(OPS + A(1) + "/phone").status_code == 409
    desk.post(OPS + A(1) + "/takeover")
    assert sign_in("Karan").post(OPS + A(1) + "/phone").status_code == 409
    shown = desk.post(OPS + A(1) + "/phone")
    assert shown.json() == {"phone": number} and shown.headers["cache-control"] == "no-store"
    row = desk.get(OPS + A(1))
    assert row.json()["timeline"][-1]["title"] == "Fatima opened the customer's phone number"
    chat = "/api/chat/" + row.json()["conversation_id"]
    others = ("/api/ops/shipments?view=all", OPS + A(1) + "/evidence", "/api/ops/intelligence", chat)
    assert all(number not in desk.get(url).text for url in others)
    assert number not in row.text and number not in caplog.text


def test_the_number_stays_closed_after_stop(desk):
    desk.post(OPS + A(1) + "/takeover")
    engine.handle(A(1), "STOP")
    assert desk.post(OPS + A(1) + "/phone").status_code == 409


def test_every_page_can_tell_that_the_agent_is_stopped(desk):
    assert desk.get("/api/ops/overview").json()["stopped"] is None
    rollout.change("Karan", "Wrong booking", None, True)
    stopped = desk.get("/api/ops/overview").json()["stopped"]
    assert (stopped["by"], stopped["note"]) == ("Karan", "Wrong booking") and stopped["at"]


# Calls, the hub, and money ------------------------------------------------------------------------------------


def take(desk, n=1):
    assert desk.post(OPS + A(n) + "/takeover").status_code == 200


def later(**delta):
    return (clock.utcnow() + timedelta(**delta)).isoformat()


def test_an_unanswered_call_comes_back_at_the_time_the_operator_chose(desk):
    ask_for_a_person()
    take(desk)
    body = {
        "desk": True,
        "outcome": "no_answer",
        "call_again_at": later(hours=2),
        "note": "Rang out, 98765 43210",
    }
    row = desk.post(OPS + A(1) + "/release", json=body).json()
    assert (
        row["status"] == "desk"
        and re.fullmatch(r"Call again \d+ \w{3}, \d+:\d\d [ap]m", row["next_action"])
        and row["priority"]["score"] == 1
    )
    assert row["desk_note"]["by"] == "Fatima" and "98765" not in row["desk_note"]["text"]
    case = cases.get(A(1))
    case["call_again_at"] = later(minutes=-1)
    assert cases.priority(case)["score"] >= 40  # its time has come


def test_a_customer_who_writes_ends_the_wait_for_the_call(desk):
    ask_for_a_person()
    take(desk)
    desk.post(OPS + A(1) + "/release", json={"desk": True, "call_again_at": later(hours=2)})
    engine.handle(A(1), "I am free now, call me")
    assert cases.get(A(1))["call_again_at"] is None


@pytest.mark.parametrize("body", [{"call_again_at": "x"}, {"desk": True, "days": 5}, {"days": 1}])
def test_a_call_can_only_be_planned_for_the_next_days_and_from_the_desk(desk, body):
    ask_for_a_person()
    take(desk)
    if days := body.pop("days", 0):
        body["call_again_at"] = later(days=days)
    assert desk.post(OPS + A(1) + "/release", json=body).status_code == 422


def test_a_run_moved_with_the_hub_is_what_the_customer_hears_from_then_on(desk, mock):
    engine.handle(A(1), "tomorrow evening")
    engine.handle(A(1), "yes")
    engine.handle(A(1), "can you come on wednesday morning instead?")
    take(desk)
    move = {"handled": True, "note": "Told the hub", "moved_to": {"date": "2026-12-16", "slot": "morning"}}
    row = desk.post(OPS + A(1) + "/release", json=move).json()
    assert row["hub_booking"]["date"] == "2026-12-16" and row["booking"]["date"] == "2026-12-15"
    assert "Wednesday, 16 Dec, morning" in row["messages"][-1]["text"]
    said = engine.handle(A(1), "when is my delivery coming?")[-1]["text"]
    assert "Wednesday, 16 Dec, morning" in said and "15 Dec" not in said
    assert (
        sum(m == "POST" and p.endswith("/reattempt") for m, p, _ in mock.requests) == 1
    )  # never a second booking


def test_only_a_booked_run_can_be_moved(desk):
    ask_for_a_person()
    take(desk)
    move = {"handled": True, "note": "Told the hub", "moved_to": {"date": "2026-12-16", "slot": "morning"}}
    assert desk.post(OPS + A(1) + "/release", json=move).status_code == 409
    assert cases.get(A(1))["takeover"] and cases.get(A(1)).get("hub_booking") is None


def test_the_payment_reference_we_asked_for_reaches_the_desk(desk):
    engine.handle(A(4), "I already paid by UPI yesterday")
    take(desk, 4)
    desk.post(OPS + A(4) + "/messages", json={"text": "Please send the UPI reference number"})
    row = desk.post(OPS + A(4) + "/release", json={}).json()
    assert row["status"] == "desk"
    engine.handle(A(4), "UTR 412345678901")
    row = desk.get(OPS + A(4)).json()
    assert row["status"] == "desk" and row["needs_human"]["action"] == "Check payment" and row["unread"]


@pytest.mark.parametrize(
    ("text", "sent"),
    [
        ("We will give you a refund of 200 rupees", False),
        ("Take it tomorrow and get 10% off", False),
        ("I will make delivery free for you", False),
        ("आपको छूट मिल जाएगी", False),
        ("தள்ளுபடி தருகிறோம்", False),
        ("I cannot offer a discount, sorry. Shall we come tomorrow?", True),
        ("Refund nahi mil sakta, kal aa jayein?", True),
        ("The rider will come tomorrow evening", True),
    ],
)
def test_an_operator_cannot_promise_money_either(desk, text, sent):
    take(desk)
    res = desk.post(OPS + A(1) + "/messages", json={"text": text})
    assert res.status_code == (200 if sent else 409)
    assert (cases.messages(cases.get(A(1)))[-1]["text"] == text) == sent


def test_a_caller_is_found_by_their_number_in_any_spelling(desk):
    phone = cases.private(cases.get(A(1)))["phone"]
    digits = "".join(c for c in phone if c.isdigit())[-10:]
    for typed in (digits, f"+91 {digits[:5]} {digits[5:]}", f"0{digits}"):
        rows = desk.post("/api/ops/shipments/find", json={"phone": typed}).json()["rows"]
        assert A(1) in [r["awb"] for r in rows]
    assert desk.post("/api/ops/shipments/find", json={"phone": "1234567890"}).json()["rows"] == []


def test_a_parcel_of_another_list_is_named_instead_of_nothing_found(desk, mock):
    awb = "DLVEVAL000001"
    engine.ingest({**next(iter(mock.ndrs.values())), "awb": awb}, "judge-key", "eval")
    kept = next(c["awb"] for c in cases.all_cases() if c["source"] == "eval")
    found = desk.get("/api/ops/shipments", params={"q": kept}).json()
    assert found["rows"] == [] and found["elsewhere"] == [{"awb": kept, "source": "eval"}]


def test_finished_cases_still_count_in_why_the_desk_was_needed(desk):
    ask_for_a_person()
    take(desk)
    desk.post(OPS + A(1) + "/release", json={"handled": True, "note": "Spoke to them"})
    assert desk.get("/api/ops/overview").json()["desk_reasons"][0]["count"] == 1
