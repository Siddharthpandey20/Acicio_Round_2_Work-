from datetime import timedelta

import pytest

from app import cases, clock, engine, nlu
from app.config import settings
from tests.conftest import sign_in

OPS = "/api/ops/shipments/DLVTEST000001"


@pytest.fixture
def ready(mock, http):
    for n in mock.ndrs.values():
        engine.start(engine.ingest(n, "k", "ops")[0])
    return http


def test_queue_filters_and_masks(ready):
    body = ready.get("/api/ops/shipments").json()
    assert body["total"] == 7 and body["counts"]["open"] == 7
    assert body["rows"][0]["name_masked"] == "Asha R."
    assert "90000000" not in str(body)  # every test phone starts so; shorter could match a random id
    assert ready.get("/api/ops/shipments?reason=ADDRESS_ISSUE").json()["total"] == 2
    assert ready.get("/api/ops/shipments?q=000004").json()["total"] == 1
    assert ready.get("/api/ops/shipments?view=desk").json()["total"] == 0


def test_demo_replies_are_off_by_default_and_marked_when_on(ready, http, monkeypatch):
    url = "/api/ops/shipments/DLVTEST000001/replay"
    assert ready.post(url, json={"text": "tomorrow evening"}).status_code == 404
    monkeypatch.setattr(settings, "demo_replies", True)
    assert ready.post(url, json={"text": "tomorrow evening"}).json()["state"] == cases.CONFIRMING
    assert ready.post(url, json={"text": "yes"}).json()["state"] == cases.RESOLVED
    assert cases.get("DLVTEST000001")["source"] == "replay"
    cid = cases.get("DLVTEST000003")["conversation_id"]
    http.post(f"/api/chat/{cid}/messages", json={"text": "hello"})
    assert ready.post("/api/ops/shipments/DLVTEST000003/replay", json={"text": "x"}).status_code == 409


def test_takeover_pauses_automation(ready, mock):
    case = cases.get("DLVTEST000001")
    chat = f"/api/chat/{case['conversation_id']}/messages"
    assert ready.post(f"{OPS}/messages", json={"text": "hi"}).status_code == 409
    assert ready.post(f"{OPS}/takeover").json()["state"] == "HUMAN_TAKEOVER"
    assert sign_in("Karan").post(f"{OPS}/takeover").status_code == 409
    view = ready.post(chat, json={"text": "tomorrow evening"}).json()
    assert view["with_human"] and view["messages"][-1]["sender"] == "customer"
    assert ready.get(OPS).json()["unread"] == 1
    ready.post(f"{OPS}/messages", json={"text": "Hello, Fatima here"})
    res = ready.post(
        f"{OPS}/actions",
        json={"kind": "reattempt", "payload": {"date": "2026-12-15", "slot": "evening"}},
    )
    assert res.json()["result"] == "accepted" and len(mock.shipments["DLVTEST000001"]["reattempts"]) == 1
    res = ready.post(
        f"{OPS}/actions",
        json={"kind": "reattempt", "payload": {"date": "2026-12-16", "slot": "evening"}},
    )
    assert res.json()["result"] == "conflict"
    assert ready.post(f"{OPS}/release", json={}).json()["state"] == "RESOLVED"
    actors = {e["actor"] for e in ready.get(OPS).json()["timeline"]}
    assert {"agent", "customer", "human", "tms"} <= actors


def test_operator_cannot_message_after_stop(ready):
    case = cases.get("DLVTEST000001")
    ready.post(f"/api/chat/{case['conversation_id']}/messages", json={"text": "STOP"})
    ready.post(f"{OPS}/takeover")
    assert ready.post(f"{OPS}/messages", json={"text": "wait"}).status_code == 409


def test_operator_sunday_is_refused(ready):
    ready.post(f"{OPS}/takeover")
    res = ready.post(
        f"{OPS}/actions",
        json={"kind": "reattempt", "payload": {"date": "2026-12-20", "slot": "evening"}},
    )
    assert res.status_code == 409


def test_overview_separates_booked_from_delivered(ready):
    case = cases.get("DLVTEST000001")
    for text in ("tomorrow evening", "yes"):
        ready.post(f"/api/chat/{case['conversation_id']}/messages", json={"text": text})
    o = ready.get("/api/ops/overview").json()
    assert (o["reattempts_booked"], o["delivered"], o["fixed"], o["replied"]) == (1, 0, 1, 1)
    assert ready.get("/api/ops/overview?scope=eval").json()["total"] == 0


def test_brand_rules_limit_the_agent(ready, mock):
    rules = {"tone": "warm", "actions": {"reattempt": True, "address": True, "prepaid": False, "rto": False},
             "languages": ["en"], "reminder_minutes": 60}  # fmt: skip
    assert ready.put("/api/ops/brands/Plum", json=rules).status_code == 200
    cod, refused = cases.get("DLVTEST000004"), cases.get("DLVTEST000005")
    ready.post(f"/api/chat/{cod['conversation_id']}/messages", json={"text": "can I pay online"})
    ready.post(f"/api/chat/{refused['conversation_id']}/messages", json={"text": "cancel it"})
    assert (
        mock.shipments["DLVTEST000004"]["payment_mode"] == "COD" and cases.get("DLVTEST000005")["needs_human"]
    )


def test_slot_buttons_send_text_the_agent_understands(ready):
    for n in (1, 6, 7):
        case = cases.get(f"DLVTEST{n:06d}")
        hint = ready.get(f"/api/chat/{case['conversation_id']}").json()["hint"]
        day = hint["days"][1]
        for slot in day["slots"]:
            u = nlu.understand(f"{day['label']}, {slot['label']}", clock.now_ist().date())
            assert (u.date, u.slot) == (day["date"], slot["key"])


def test_disabled_actions_go_to_the_desk_and_warm_brands_use_the_name(mock, http):
    rules = {"tone": "warm", "actions": {"reattempt": False, "address": True, "prepaid": True, "rto": True},
             "languages": ["en"], "reminder_minutes": 60}  # fmt: skip
    case, _ = engine.ingest(mock.ndrs["DLVTEST000001"], "k", "ops")
    assert http.put("/api/ops/brands/Nobody", json=rules).status_code == 404
    http.put("/api/ops/brands/Plum", json=rules)
    assert engine.start(case)[0]["text"].startswith("Hello Asha, this is")
    engine.handle(case["awb"], "tomorrow evening")
    assert cases.get(case["awb"])["needs_human"] and not mock.shipments[case["awb"]]["reattempts"]


@pytest.mark.parametrize("tone, thanks", [("warm", True), ("formal", False)])
def test_the_tone_reaches_the_reminder_and_the_result(mock, http, tone, thanks):
    rules = {"tone": tone, "actions": {"reattempt": True, "address": True, "prepaid": True, "rto": True},
             "languages": ["en"], "reminder_minutes": 60}  # fmt: skip
    case, _ = engine.ingest(mock.ndrs["DLVTEST000001"], "k", "ops")
    assert http.put("/api/ops/brands/Plum", json=rules).status_code == 200
    engine.start(case)
    clock.frozen += timedelta(hours=2)
    assert engine.remind(case["awb"]) == "reminded"
    reminder = cases.messages(cases.get(case["awb"]))[-1]["text"]
    assert reminder.startswith("Asha, a quick reminder" if thanks else "A quick reminder")
    engine.handle(case["awb"], "tomorrow evening")
    done = engine.handle(case["awb"], "yes")[-1]["text"]
    assert done.endswith("Thank you, Asha. Take care.") is thanks


def test_only_the_operator_who_took_over_can_hand_back(ready):
    ready.post(f"{OPS}/takeover")
    assert sign_in("Karan").post(f"{OPS}/release", json={}).status_code == 409
    assert ready.post(f"{OPS}/release", json={}).status_code == 200


def test_yes_after_an_operator_talked_does_not_confirm_the_old_summary(ready, mock):
    engine.handle("DLVTEST000001", "tomorrow evening")
    ready.post(f"{OPS}/takeover")
    ready.post(f"{OPS}/messages", json={"text": "Are you at home on weekdays?"})
    ready.post(f"{OPS}/release", json={})
    engine.handle("DLVTEST000001", "yes")
    assert mock.shipments["DLVTEST000001"]["next_attempt"] is None


def test_release_can_repeat_the_open_question(ready):
    engine.handle("DLVTEST000001", "tomorrow evening")
    ready.post(f"{OPS}/takeover")
    before = len(ready.get(OPS).json()["messages"])
    messages = ready.post(f"{OPS}/release", json={"ask": True}).json()["messages"]
    assert len(messages) == before + 1 and "Tuesday, 15 Dec, evening" in messages[-1]["text"]


def test_decisions_explain_each_turn(ready):
    engine.handle("DLVTEST000001", "come on sunday morning")
    engine.handle("DLVTEST000001", "tomorrow morning")
    engine.handle("DLVTEST000001", "yes")
    done, asked, sunday = ready.get(OPS).json()["decisions"]
    assert sunday["checks"][0]["ok"] is False and sunday["checks"][0]["detail"] == "More than 3 days ahead"
    assert asked["read"]["slot"] == "morning" and asked["missing"] == ["customer's yes"]
    assert done["writes"] == [{"kind": "reattempt", "result": "accepted"}]
    assert done["decided"] == "Changed the shipment in the TMS"


def test_receipt_shows_only_what_the_tms_said(ready):
    engine.handle("DLVTEST000001", "tomorrow morning")
    engine.handle("DLVTEST000001", "yes")
    (r,) = ready.get(OPS).json()["receipts"]
    assert r["requested"] == {"date": "2026-12-15", "slot": "morning"} and r["basis"]["checked"]
    assert r["tms"]["http"] == 200 and r["tms"]["next_attempt"] == {"date": "2026-12-15", "slot": "morning"}
    assert "idempotency_key" not in r and len(r["key_hint"]) == 8


def test_priority_adds_up_from_named_facts(ready):
    engine.handle("DLVTEST000002", "I want to talk to a person")
    top = ready.get("/api/ops/shipments").json()["rows"][0]
    assert top["awb"] == "DLVTEST000002"
    p = top["priority"]
    assert p["score"] == sum(r["points"] for r in p["reasons"]) and p["level"] in ("medium", "high")
    assert any("address is fixed" in r["text"] for r in p["reasons"])
