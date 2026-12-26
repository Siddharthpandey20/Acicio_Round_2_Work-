import httpx
import pytest

from app import cases, engine, llm, nlu
from app.config import settings

OPS = "/api/ops/shipments/DLVTEST000001"
ME = {"operator": "Fatima"}


@pytest.fixture
def ready(mock, http):
    for n in mock.ndrs.values():
        engine.start(engine.ingest(n, "k", "ops")[0])
    return http


def test_queue_filters_and_masks(ready):
    body = ready.get("/api/ops/shipments").json()
    assert body["total"] == 7 and body["counts"]["open"] == 7
    assert body["rows"][0]["name_masked"] == "Asha R." and "9000" not in str(body)
    assert ready.get("/api/ops/shipments?reason=ADDRESS_ISSUE").json()["total"] == 2
    assert ready.get("/api/ops/shipments?q=000004").json()["total"] == 1
    assert ready.get("/api/ops/shipments?view=desk").json()["total"] == 0


def test_takeover_pauses_automation(ready, mock):
    case = cases.get("DLVTEST000001")
    chat = f"/api/chat/{case['conversation_id']}/messages"
    assert ready.post(f"{OPS}/messages", json={**ME, "text": "hi"}).status_code == 409
    assert ready.post(f"{OPS}/takeover", json=ME).json()["state"] == "HUMAN_TAKEOVER"
    assert ready.post(f"{OPS}/takeover", json={"operator": "Karan"}).status_code == 409
    view = ready.post(chat, json={"text": "tomorrow evening"}).json()
    assert view["with_human"] and view["messages"][-1]["sender"] == "customer"
    assert ready.get(OPS).json()["unread"] == 1
    ready.post(f"{OPS}/messages", json={**ME, "text": "Hello, Fatima here"})
    res = ready.post(
        f"{OPS}/actions",
        json={**ME, "kind": "reattempt", "payload": {"date": "2026-12-15", "slot": "evening"}},
    )
    assert res.json()["result"] == "accepted" and len(mock.shipments["DLVTEST000001"]["reattempts"]) == 1
    res = ready.post(
        f"{OPS}/actions",
        json={**ME, "kind": "reattempt", "payload": {"date": "2026-12-16", "slot": "evening"}},
    )
    assert res.json()["result"] == "conflict"
    assert ready.post(f"{OPS}/release", json=ME).json()["state"] == "RESOLVED"
    actors = {e["actor"] for e in ready.get(OPS).json()["timeline"]}
    assert {"agent", "customer", "human", "tms"} <= actors


def test_operator_cannot_message_after_stop(ready):
    case = cases.get("DLVTEST000001")
    ready.post(f"/api/chat/{case['conversation_id']}/messages", json={"text": "STOP"})
    ready.post(f"{OPS}/takeover", json=ME)
    assert ready.post(f"{OPS}/messages", json={**ME, "text": "wait"}).status_code == 409


def test_operator_sunday_is_refused(ready):
    ready.post(f"{OPS}/takeover", json=ME)
    res = ready.post(
        f"{OPS}/actions",
        json={**ME, "kind": "reattempt", "payload": {"date": "2026-12-20", "slot": "evening"}},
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


def test_passcode(ready, monkeypatch):
    monkeypatch.setattr(settings, "ops_passcode", "desk")
    assert ready.get("/api/ops/overview").status_code == 401
    assert ready.get("/api/ops/overview", headers={"X-Ops-Passcode": "desk"}).status_code == 200


def test_slot_buttons_send_text_the_agent_understands(ready):
    for n in (1, 6, 7):
        case = cases.get(f"DLVTEST{n:06d}")
        hint = ready.get(f"/api/chat/{case['conversation_id']}").json()["hint"]
        day = hint["days"][1]
        for slot in day["slots"]:
            u = nlu.understand(f"{day['label']}, {slot['label']}", cases.today_ist())
            assert (u.date, u.slot) == (day["date"], slot["key"])


def test_llm_sees_only_redacted_text(ready, monkeypatch):
    seen = {}

    def post(url, headers, json, timeout):
        seen["body"] = str(json)
        text = '{"intent":"reattempt","language":"en","date":"2026-12-16","slot":"evening","confidence":0.9}'
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"candidates": [{"content": {"parts": [{"text": text}]}}], "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 30}},
        )  # fmt: skip

    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(llm.httpx, "post", post)
    case = cases.get("DLVTEST000001")
    view = ready.post(
        f"/api/chat/{case['conversation_id']}/messages",
        json={"text": "Asha Rao 9876543210 here, hump day once the sun is going down"},
    ).json()
    assert "Asha" not in seen["body"] and "98765" not in seen["body"]
    assert "Wednesday, 16 Dec, evening" in view["messages"][-1]["text"]
    assert cases.get("DLVTEST000001")["llm_cost_inr"] > 0


def test_disabled_actions_go_to_the_desk_and_warm_brands_use_the_name(mock, http):
    rules = {"tone": "warm", "actions": {"reattempt": False, "address": True, "prepaid": True, "rto": True},
             "languages": ["en"], "reminder_minutes": 60}  # fmt: skip
    http.put("/api/ops/brands/Plum", json=rules)
    case, _ = engine.ingest(mock.ndrs["DLVTEST000001"], "k", "ops")
    assert engine.start(case)[0]["text"].startswith("Hello Asha, this is")
    engine.handle(case["awb"], "tomorrow evening")
    assert cases.get(case["awb"])["needs_human"] and not mock.shipments[case["awb"]]["reattempts"]
