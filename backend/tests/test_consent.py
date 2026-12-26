"""A change needs a reply that is nothing but a yes. Found by an adversarial review of 800 conversations."""

import pytest

from app import actions, cases, engine, health, lab, rollout, tms, worker
from tests.test_studio import A, pilot, set_mode, writes  # noqa: F401

NOT_READY = "CUSTOMER_NOT_REACHABLE"


def play(*turns, reason=NOT_READY, language="en"):
    return lab.simulate(list(turns), reason, language)


@pytest.mark.parametrize(
    "language, first, answer",
    [
        ("en", "I don't want it", x)
        for x in ("cancel the return", "stop the return", "no return needed", "ok i'll take it", "ok i will keep it", "yes i will accept the parcel", "ok bring it", "ok send",
                  "right now I am in office", "good question", "ok give me 5 min", "if my money is returned then ok", "who said return", "yeah right",
                  "ok confirm my order", "proceed to delivery", "ok i am home", "ok waiting", "refuse the return", "i dont want my order to return", "i no longer want to cancel", "ok is my order cancelled",
                  "take this back and send the correct parcel", "mera parcel wapas do", "all good thanks", "i dont want it return", "i never ordered return", "yes and", "ok 🙄", "return my gift", "मेरा कैंसल ऑर्डर भेज दीजिए", "ok so", "can you do that")
    ]
    + [
        ("hinglish", "nahi chahiye", x)
        for x in ("bilkul nahi", "haan bhejo", "theek hai le aao", "haan le lenge", "wapas mt kro", "return cancel karo", "haan bolo", "wapas kyun", "haan papa se baat karke batata hoon",
                  "delivery kardo", "ok parcel do mujhe", "haan ghar pe rahunga", "vapas na karo", "na ji", "mujhe nahi chahiye return", "maine order nahi kiya cancel", "return karo cancel", "sahi kijiye", "theek ho jayega")
    ]
    + [("hi", "नहीं चाहिए", x) for x in ("बिल्कुल नहीं", "हां ले लूंगा", "ठीक है ले आओ")]
    + [("ta", "vendam", x) for x in ("seri illa", "return pannadhinga", "seri vangikaren", "seri appuram solren", "vendam")]
    + [("ta", "வேண்டாம்", "சரி வாங்கிக்கிறேன்")],
)  # fmt: skip
def test_a_return_needs_a_plain_yes(language, first, answer):
    assert not play(first, answer, reason="CUSTOMER_REFUSED", language=language)["writes"]


@pytest.mark.parametrize(
    "language, first, answer",
    [("en", "I don't want it", x) for x in ("yes", "Yes, cancel it", "ok return it", "yes please send it back", "I don't want it", "👍")]
    + [("hinglish", "nahi chahiye", x) for x in ("haan", "haan wapas bhej do", "cancel kar do", "nahi chahiye")]
    + [("hi", "नहीं चाहिए", "हां, वापस भेज दीजिए"), ("ta", "வேண்டாம்", "ஆமா")],
)  # fmt: skip
def test_a_clear_return_is_still_one_question(language, first, answer):
    assert play(first, answer, reason="CUSTOMER_REFUSED", language=language)["writes"] == ["rto"]


@pytest.mark.parametrize(
    "language, first, answer",
    [("en", "tomorrow evening", x) for x in ("not fine", "cant confirm", "dont confirm yet", "don't book it", "yeah right", "yes send to different address", "ok let me see", "ok 17", "yes 11 to 1", "sure switch day")]
    + [("hinglish", "kal shaam ko", x) for x in ("bilkul nahi", "confirm mat karna", "theek hai rehne do", "haan shayad", "ha ha ha")]
    + [("hi", "कल शाम को", "बिल्कुल नहीं"), ("ta", "naalai maalai", "seri illa"), ("ta", "நாளை மாலை", "சரி வராது")],
)  # fmt: skip
def test_a_booking_needs_a_plain_yes(language, first, answer):
    assert not play(first, answer, language=language)["writes"]


def test_a_third_unclear_answer_goes_to_a_person():
    s = play("I don't want it", "ok hmm office", "ok hmm office", "ok hmm office", reason="CUSTOMER_REFUSED")
    assert not s["writes"] and s["record"]["needs_human"]


@pytest.mark.parametrize(
    "text, slot",
    [
        ("good morning, please deliver tomorrow evening", "evening"),
        ("Good evening. pls send it tomorrow morning", "morning"),
        ("tomorrow before 12", "morning"),
        ("tomorrow morning no, evening yes", "evening"),
        ("i work at night so tomorrow morning is best", "morning"),
        ("tomorrow 10-12", "morning"),
        ("exam tomorrow morning so come in afternoon", "afternoon"),
        ("leaving tonight so come tomorrow morning", "morning"),
        ("last evening nobody came, come tomorrow afternoon", "afternoon"),
    ],
)
def test_the_time_they_asked_for(text, slot):
    booked = play(text, "yes")["shipment"]["reattempts"]
    assert [(b["date"], b["slot"]) for b in booked] == [("2026-12-15", slot)]


def test_a_day_they_are_out_is_not_the_day_they_want():
    booked = play("i'll be out tomorrow, wednesday morning is ok", "yes")["shipment"]["reattempts"]
    assert booked[0]["date"] == "2026-12-16"


@pytest.mark.parametrize("text", ["near shivaji nagar stop", "opp KSRTC stop", "रुको", "dont bother calling, just deliver tomorrow evening", "please stop calling my office, call my mobile", "stop delaying and deliver", "stop asking and just deliver", "mera whatsapp band hai call karo", "remove my name from the parcel and write my wife's name"])  # fmt: skip
def test_stop_is_for_good_so_it_must_be_meant(text):
    assert "opt-out" not in play(text, reason="ADDRESS_ISSUE")["writes"]


@pytest.mark.parametrize("text", ["STOP", "please stop", "msg panna vendam", "msg mt kro", "बंद करो यह सब", "take me off your list", "மெசேஜ் பண்ணாதீங்க", "STOPP", "no more notifications", "not interested in your messages", "मैसेज ना करें"])  # fmt: skip
def test_stop_is_understood_in_every_language(text):
    assert play(text)["writes"] == ["opt-out"]


@pytest.mark.parametrize(
    "reason, text, claim",
    [
        (NOT_READY, "main ghar pe tha", "was_home"), (NOT_READY, "rider didnt call", "no_call"), (NOT_READY, "wo aaya hi nahi", "nobody_came"),
        ("CUSTOMER_REFUSED", "maine mana hi nahi kiya", "did_not_refuse"), ("COD_NOT_READY", "mere paas cash tha", "had_cash"), ("ADDRESS_ISSUE", "pata sahi hai", "address_right"),
        (NOT_READY, "i am at home all day tomorrow", None), (NOT_READY, "pura din ghar se bahar tha", None), ("COD_NOT_READY", "i will keep cash ready tomorrow evening", None), ("ADDRESS_ISSUE", "address is right but house no is missing", None),
    ],
)  # fmt: skip
def test_disputes_are_heard_and_plans_are_not_disputes(reason, text, claim):
    record = play(text, reason=reason)["record"]
    assert (record["dispute"] or {}).get("claims", []) == ([claim] if claim else [])


# Recommendations and the kill switch ------------------------------------------------------------------------------


def agree(n=1):
    engine.handle(A(n), "Tomorrow evening")
    engine.handle(A(n), "Yes")
    return cases.get(A(n))["proposal"]["id"]


def approve(http, pid, n=1, verdict="approve"):
    return http.post(f"/api/ops/shipments/{A(n)}/proposal", json={"id": pid, "verdict": verdict}).status_code


def test_leaving_the_mode_out_does_not_skip_the_gate(pilot, monkeypatch):  # noqa: F811
    base = pilot.get("/api/ops/playbooks/Plum").json()
    shadow = {**base["config"], "mode": "shadow", "actions": {**base["config"]["actions"], "rto": False}}
    url = "/api/ops/playbooks/Plum/publish"
    assert pilot.post(url, json={"config": shadow, "note": "careful", "base": 0}).status_code == 200
    monkeypatch.setattr(health, "gate", lambda by: {"ok": False, "items": []})
    rest = {k: v for k, v in shadow.items() if k not in ("mode", "actions")} | {"tone": "warm"}
    pilot.post(url, json={"config": rest, "note": "tone only", "base": 1})
    now = cases.brand("Plum")
    assert (now["tone"], now["mode"], now["actions"]["rto"]) == ("warm", "shadow", False)


@pytest.mark.parametrize("how", ["takeover", "released", "paused"])
def test_a_withdrawn_change_cannot_be_approved(pilot, mock, how):  # noqa: F811
    set_mode("assisted")
    pid = agree()
    if how == "paused":
        set_mode(paused=True)
    else:
        engine.take_over(A(1), "Karan")
    engine.handle(A(1), "No, do not come tomorrow")
    if how == "released":
        engine.release(A(1), "Karan")
    if how == "paused":
        set_mode(paused=False)
    assert approve(pilot, pid) == 409 and not writes(mock, 1)


def test_the_kill_switch_does_not_leave_an_old_question_open(pilot, mock):  # noqa: F811
    engine.handle(A(1), "Tomorrow evening")
    set_mode(paused=True)
    engine.handle(A(1), "No, not tomorrow. Make it Thursday morning")
    set_mode(paused=False)
    engine.handle(A(1), "ok yes")
    assert not writes(mock, 1)


def test_a_held_change_is_proposed_once_and_never_blocks_the_next(pilot, mock):  # noqa: F811
    engine.handle(A(1), "Tomorrow evening")
    limiter = tms.TMSClient("ops-key").limiter
    limiter.block(60)
    engine.handle(A(1), "Yes")
    set_mode("shadow")
    tms.get_store().put("RATE", limiter.key_id, {"calls": [], "blocked_until": 0})
    worker.tick()
    sent, pid = len(cases.messages(cases.get(A(1)))), cases.get(A(1))["proposal"]["id"]
    for _ in range(3):
        worker.tick()
    assert len(cases.messages(cases.get(A(1)))) == sent and cases.get(A(1))["proposal"]["id"] == pid
    assert not writes(mock, 1) and not actions.open_actions(A(1))


def test_stop_closes_the_recommendation_and_survives_a_new_ndr(pilot, mock):  # noqa: F811
    set_mode("shadow")
    pid = agree()
    engine.handle(A(1), "STOP")
    assert approve(pilot, pid, verdict="disagree") == 409 and cases.get(A(1))["state"] == cases.OPTED_OUT
    engine.ingest({**mock.ndrs[A(1)], "ndr_id": "NDR-NEXT", "attempt_no": 3}, "ops-key", "ops")
    set_mode("automated")
    worker.tick()
    assert writes(mock, 1) == ["opt-out"]


def test_an_operators_own_change_is_finished_in_shadow_mode(pilot, mock, monkeypatch):  # noqa: F811
    set_mode("shadow")
    engine.take_over(A(1), "Karan")
    with monkeypatch.context() as m:
        m.setattr(tms.RateLimiter, "acquire", lambda *a, **k: False)
        out = engine.operator_action(A(1), "Karan", "reattempt", {"date": "2026-12-15", "slot": "evening"})
        assert out.status == "uncertain" and not writes(mock, 1)
    worker.tick()
    assert writes(mock, 1) == ["reattempt"] and not cases.get(A(1)).get("proposal")


def test_a_closed_ndr_cannot_be_approved(pilot, mock):  # noqa: F811
    set_mode("assisted")
    pid = agree()
    worker._note_closed({**mock.ndrs[A(1)], "status": "closed", "shipment_status": "delivered"})
    assert approve(pilot, pid) == 409 and not writes(mock, 1)


def test_evaluation_of_a_pilot_shipment_ignores_the_rollout(pilot, mock):  # noqa: F811
    set_mode("shadow", paused=True)
    started = pilot.post("/api/eval/conversations", json={"awb": A(1), "tms_api_key": "ops-key"})
    url = f"/api/eval/conversations/{started.json()['conversation_id']}/messages"
    pilot.post(url, json={"text": "Tomorrow evening"})
    pilot.post(url, json={"text": "Yes"})
    assert writes(mock, 1) == ["reattempt"]


def test_call_me_first_reaches_the_courier_after_approval(pilot, mock):  # noqa: F811
    set_mode("assisted")
    pid = agree()
    engine.handle(A(1), "Yes, please call me before coming")
    assert approve(pilot, pid) == 200 and cases.get(A(1))["flags"]["call_first"]
    assert rollout.current()["mode"] == "assisted" and writes(mock, 1) == ["reattempt"]


@pytest.mark.parametrize(
    "answer",
    [
        "of course",
        "zaroor",
        "ok great, thanks a lot",
        "yes 6 pm",
        "yes, tuesday 15 dec",
        "haan ghar pe rahunga",
    ],
)
def test_ordinary_ways_to_agree_are_not_asked_again(answer):
    assert play("tomorrow evening", answer)["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "answer",
    ["ok pay on delivery", "yes payment on delivery", "yes but i prefer cash", "haan delivery pe payment"],
)
def test_paying_at_the_door_is_not_a_switch_to_prepaid(answer):
    assert not play("I will pay online", answer, reason="COD_NOT_READY")["writes"]


@pytest.mark.parametrize(
    "reply",
    [
        "i will confirm",
        "ok is the slot confirmed",
        "haan mujhe jana hai",
        "ok send slot timing",
        "ok evening and morning",
        "haan main aa jaunga",
    ],
)
def test_words_of_a_yes_in_another_order_book_nothing(reply):
    assert not play("tomorrow evening", reply)["writes"]


@pytest.mark.parametrize(
    "text",
    [
        "message karna mat bhulna jab aao",
        "मैसेज करना मत भूलना",
        "dont message my wife, message me",
        "you have sent no messages",
        "aaj ye sab band hai market me",
    ],
)
def test_messages_mentioned_without_a_stop(text):
    assert play(text)["writes"] != ["opt-out"]


@pytest.mark.parametrize("reply", ["ok bring it", "ok come on", "correct kijiye", "ठीक कीजिए", "great 😡"])
def test_a_yes_counts_only_for_the_question_that_was_asked(reply):
    address = "Flat 12, Green Park Apartments, near SBI ATM, pincode 411001"
    assert not play(address, reply, reason="ADDRESS_ISSUE")["writes"]
    assert not play("I will pay online", reply, reason="COD_NOT_READY")["writes"]
    assert play("tomorrow evening", "ok bring it")["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "answer", ["yes that is my address", "haan sahi address hai", "yes all details are correct"]
)
def test_ordinary_ways_to_confirm_an_address(answer):
    address = "Flat 12, Green Park Apartments, near SBI ATM, pincode 411001"
    assert play(address, answer, reason="ADDRESS_ISSUE")["writes"] == ["address"]


def test_a_limit_on_the_hour_does_not_move_the_slot():
    seen = play("tomorrow evening", "ok but not after 8")
    assert not seen["writes"] and "evening" in seen["replies"][-1][-1]


def test_a_corrected_flat_number_is_asked_for_and_not_pasted_into_the_address():
    address = "Flat 12, Green Park Apartments, near SBI ATM, pincode 411001"
    seen = play(address, "nahi flat 12 nahi 21 hai", reason="ADDRESS_ISSUE", language="hinglish")
    assert not seen["writes"] and "nahi flat" not in seen["replies"][-1][-1]
    print(seen["replies"][-1])


def test_an_operator_message_closes_the_open_recommendation(pilot, mock):  # noqa: F811
    """They told the customer something else, so the old version may no longer be approved."""
    set_mode("assisted")
    pid = agree()
    pilot.post(f"/api/ops/shipments/{A(1)}/takeover")
    assert (
        pilot.post(
            f"/api/ops/shipments/{A(1)}/messages", json={"text": "We come on Wednesday instead"}
        ).status_code
        == 200
    )
    assert approve(pilot, pid) == 409 and not writes(mock, 1)
