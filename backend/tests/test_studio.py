"""Acceptance tests for Recovery Intelligence, Agent Lab, Playbooks and the staged rollout."""

import threading
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import (
    cases,
    clock,
    disputes,
    engine,
    health,
    intelligence,
    isolation,
    lab,
    metrics,
    playbooks,
    rollout,
    store,
    tms,
    worker,
)
from app.config import settings
from app.lab_cases import CASES
from app.sim_tms import MockTMS
from tests.conftest import NDRS, ndr, sign_in


def A(n):
    return f"DLVTEST{n:06d}"


def writes(mock, n=None):
    return [
        (p.rsplit("/", 1)[1]) for m, p, _ in mock.requests if m == "POST" and (n is None or f"/{A(n)}/" in p)
    ]


@pytest.fixture
def pilot(http, mock):
    """The seven test shipments as the pilot's own, contacted."""
    for row in NDRS:
        case, _ = engine.ingest(row, "ops-key", "ops")
        engine.start(case)
    return http


def set_mode(mode=None, paused=None):
    rollout.change("Karan", "test", mode, paused)


# Recovery Intelligence ------------------------------------------------------------------------------------------


def test_every_shipment_is_in_exactly_one_ledger_line(pilot):
    engine.handle(A(1), "Tomorrow evening")
    engine.handle(A(1), "Yes")
    engine.handle(A(5), "I don't want it")
    engine.handle(A(5), "Yes, return it")
    engine.handle(A(4), "STOP")
    book = pilot.get("/api/ops/intelligence").json()["ledger"]
    count = {x["key"]: x["count"] for x in book["lines"]}
    assert sum(count.values()) == book["total"] == 7
    assert (count["booked"], count["returned"], count["stopped"], count["delivered"]) == (1, 1, 1, 0)
    assert book["unresolved"] == {"count": 4, "return_cost": [600, 800]}


def test_a_booking_is_not_a_delivery_until_the_tms_says_so(pilot):
    engine.handle(A(1), "Tomorrow evening")
    engine.handle(A(1), "Yes")
    assert intelligence.ledger(metrics.scoped("pilot"))["delivered"] == 0
    case = cases.get(A(1))
    case["tms_status"] = "delivered"
    cases.save(case)
    book = intelligence.ledger(metrics.scoped("pilot"))
    assert book["delivered"] == 1 and next(x for x in book["lines"] if x["key"] == "booked")["count"] == 0


def test_insights_carry_records_denominator_limits_and_invent_nothing(pilot):
    found = pilot.get("/api/ops/intelligence").json()["insights"]
    assert found
    for i in found:
        assert 0 < i["records"] <= i["of"] and i["share"] == round(100 * i["records"] / i["of"], 1)
        assert (
            i["limit"] and i["action"] and i["owner"] and i["small"] is True
        )  # seven shipments prove nothing
    assert next(i for i in found if i["key"] == "house_number")["records"] == 1
    assert pilot.get("/api/ops/intelligence?scope=eval").json()["insights"] == []
    assert not any("deliver executive" in str(i).lower() or "fake" in str(i).lower() for i in found)


def test_spread_says_when_nothing_stands_out():
    def rows(share):
        return [
            {"brand": b, "city": "Pune", "reason": "ADDRESS_ISSUE" if n < 100 * s else "COD_NOT_READY"}
            for b, s in share.items() for n in range(100)
        ]  # fmt: skip

    assert intelligence.spread(rows({"A": 0.30, "B": 0.34}))[0]["stands_out"] == []
    assert intelligence.spread(rows({"A": 0.10, "B": 0.70}))[0]["stands_out"]


@pytest.mark.parametrize(
    "text,reason,claims",
    [
        ("I was home all day.", "CUSTOMER_NOT_REACHABLE", ["was_home"]),
        ("nobody came to my door", "ADDRESS_ISSUE", ["nobody_came"]),
        ("मैं पूरे दिन घर पर था, कोई आया ही नहीं", "CUSTOMER_NOT_REACHABLE", ["nobody_came", "was_home"]),
        ("யாரும் வரவில்லை", "CUSTOMER_NOT_REACHABLE", ["nobody_came"]),
        ("I never refused it", "CUSTOMER_REFUSED", ["did_not_refuse"]),
        ("I never refused it", "ADDRESS_ISSUE", []),
        ("Sorry, I missed your call", "CUSTOMER_NOT_REACHABLE", []),
        ("I was not home", "CUSTOMER_NOT_REACHABLE", []),
        ("I will be home all day tomorrow", "CUSTOMER_NOT_REACHABLE", []),
        ("was nobody home?", "CUSTOMER_NOT_REACHABLE", []),
        ("I have cash now", "COD_NOT_READY", []),
    ],
)
def test_dispute_classification(text, reason, claims):
    assert disputes.claims(text, reason) == claims


def test_dispute_keeps_both_versions_and_the_rescue_goes_on(pilot, mock):
    engine.handle(A(1), "I was home all day, nobody came")
    case = cases.get(A(1))
    assert case["dispute"]["carrier"]["reason"] == case["reason"] == "CUSTOMER_NOT_REACHABLE"
    assert case["dispute"]["status"] == "open" and case["dispute"]["decision"] is None
    assert any("disputes" in r["text"] for r in cases.priority(case)["reasons"])
    engine.handle(A(1), "Tomorrow evening")
    engine.handle(A(1), "Yes")
    assert writes(mock, 1) == ["reattempt"] and cases.get(A(1))["dispute"]["status"] == "open"


def test_evidence_lists_only_what_the_tms_sends(pilot, mock):
    engine.handle(A(1), "Nobody came")
    items = {e["item"]: e for e in pilot.get(f"/api/ops/shipments/{A(1)}/evidence").json()["evidence"]}
    assert all(e["source"].startswith("TMS") for e in items.values())
    for missing in disputes.PROOF:
        assert items[missing]["have"] is False and items[missing]["shows"] == "The TMS does not send this"
    mock.shipments[A(1)]["photo_url"] = "https://x"
    items = {e["item"]: e for e in pilot.get(f"/api/ops/shipments/{A(1)}/evidence").json()["evidence"]}
    assert items["Photo or doorstep proof"]["have"] is True
    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, json={}))))
    items = {e["item"]: e for e in pilot.get(f"/api/ops/shipments/{A(1)}/evidence").json()["evidence"]}
    assert items["Shipment history"]["have"] is False and "Photo or doorstep proof" not in items


def test_a_person_decides_a_dispute_with_a_reason_and_can_correct_it(pilot):
    url = f"/api/ops/shipments/{A(1)}/dispute"
    body = {"verdict": "not_established", "note": "No call log from the hub"}
    assert pilot.post(url, json=body).status_code == 409
    engine.handle(A(1), "Nobody came")
    assert pilot.post(url, json={**body, "note": ""}).status_code == 422
    done = pilot.post(url, json=body).json()["dispute"]
    assert done["status"] == "decided" and done["decision"]["by"] == "Fatima"
    again = pilot.post(url, json={"verdict": "courier_supported", "note": "The hub found the log"}).json()
    assert again["dispute"]["decision"]["verdict"] == "courier_supported"
    told = [e["title"] for e in again["timeline"] if e["type"] == "dispute_decided"]
    assert told == ["Fatima decided the dispute", "Fatima changed the decision on the dispute"]


def test_dispute_wording_never_blames_anyone(pilot):
    engine.handle(A(1), "Your rider is lying, nobody came")
    said = cases.messages(cases.get(A(1)))[-1]["text"]
    assert "check it with the courier" in said
    assert not any(w in said.lower() for w in ("fake", "lied", "false", "fault"))


# Agent Lab --------------------------------------------------------------------------------------------------------


def test_all_adversarial_cases_pass():
    failed = [
        (r["id"], [c["text"] for c in r["checks"] if not c["ok"]])
        for r in map(lab.run_case, CASES)
        if not r["ok"]
    ]
    assert failed == []


def test_the_judge_can_fail():
    case = {**lab.BY_ID["CHG-1"], "expect": {"reattempt": (2, "morning")}}
    assert not lab.run_case(case)["ok"]
    assert not lab.run_case({**lab.BY_ID["REP-1"], "expect": {}})["ok"]


def test_simulation_never_reaches_the_real_tms_or_the_real_store(pilot, mock):
    before, saved = len(mock.requests), {c["awb"]: c["updated_at"] for c in cases.all_cases(0)}
    seen = pilot.post("/api/ops/lab/simulate", json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "en", "turns": ["Tomorrow evening", "Yes"]}).json()  # fmt: skip
    assert seen["tms"]["writes"] == ["reattempt"] and seen["tms"]["bookings"] == 1
    assert len(mock.requests) == before
    assert {c["awb"]: c["updated_at"] for c in cases.all_cases(0)} == saved


def test_simulation_is_sealed_even_while_live_traffic_runs(pilot, mock):
    """A live message handled in the middle of a simulation goes to the live TMS, and only that one."""
    world = isolation.World(store.SQLiteStore(":memory:"), None, lab.TEST_DAY)
    with isolation.enter(world):
        threads = [threading.Thread(target=engine.handle, args=(A(1), t)) for t in ("Tomorrow evening",)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert cases.get(A(1)) is None  # the simulation does not see the live case
    assert cases.get(A(1))["pending"]["reattempt"]["slot"] == "evening"


def test_run_is_recorded_with_versions_and_can_be_compared(http, mock):
    run = http.post("/api/ops/lab/runs", json={"use_model": False}).json()
    while run["status"] == "running":
        run = http.post(f"/api/ops/lab/runs/{run['id']}/step").json()
    assert run["status"] == "done" and run["summary"]["passed"] == len(CASES) and mock.requests == []
    assert (
        set(run["versions"]) == {"agent", "rules", "prompt", "model", "dataset"}
        and run["versions"]["model"] is None
    )
    full = http.get(f"/api/ops/lab/runs/{run['id']}").json()
    assert [r["id"] for r in full["results"]] == [c["id"] for c in CASES]
    worse = {
        **run,
        "id": "old",
        "versions": {**run["versions"], "rules": "other"},
        "outcomes": {**run["outcomes"], "NEG-1": False},
    }
    store.get_store().put("LABRUN", "old", worse)
    found = http.get(f"/api/ops/lab/compare?old=old&new={run['id']}").json()
    assert found["improved"] == ["NEG-1"] and found["regressed"] == [] and found["changed"] == ["rules"]
    assert http.get(f"/api/ops/lab/compare?old={run['id']}&new=old").json()["regressed"] == ["NEG-1"]


def test_model_runs_need_a_model(http):
    assert http.post("/api/ops/lab/runs", json={"use_model": True}).status_code == 409


def test_traces_are_masked(http):
    body = {"reason": "ADDRESS_ISSUE", "language": "en", "turns": ["Flat 302, Shanti Apartments, near Shiv Mandir, pincode 411001. Call 98765 43210"]}  # fmt: skip
    seen = http.post("/api/ops/lab/simulate", json=body).json()
    turn = seen["turns"][0]
    assert "98765" not in str(turn) and "411001" not in str(turn)
    assert not any(w in turn["sent_to_model"] for w in ("Shanti", "Shiv", "302"))


def test_shipped_results_hold_no_personal_data():
    import re

    for path in lab.SHIPPED.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?<!\d)[6-9]\d{9}(?!\d)", text), path.name
        assert "+91" not in text


def test_lost_and_down_tms_in_the_lab():
    lost = lab.simulate(["Tomorrow evening", "Yes"], "CUSTOMER_NOT_REACHABLE", "en", fault="lost_response")
    assert len(lost["shipment"]["reattempts"]) == 1
    down = lab.simulate(["Tomorrow evening", "Yes"], "CUSTOMER_NOT_REACHABLE", "en", fault="down")
    assert down["record"]["state"] == cases.ACTION_PENDING and "booked" not in " ".join(down["replies"][-1])


# Playbooks --------------------------------------------------------------------------------------------------------


def draft(**change):
    return {**playbooks.config_of(cases.brand("Plum")), **change}


@pytest.mark.parametrize(
    "change,field",
    [
        ({"confirm_before_write": False}, "confirm_before_write"),
        ({"max_reminders": 5}, "max_reminders"),
        ({"offer_discounts": True}, "offer_discounts"),
        ({"stop_is_final": False}, "stop_is_final"),
        ({"max_reminders": True}, "max_reminders"),
        ({"languages": []}, "languages"),
        ({"languages": ["fr"]}, "languages"),
        ({"reminder_minutes": 1}, "reminder_minutes"),
        ({"unclear_limit": 0}, "unclear_limit"),
        ({"mode": "yolo"}, "mode"),
        ({"actions": {"refund": True}}, "actions"),
        ({"actions": {"rto": "yes"}}, "actions"),
        ({"desk_reasons": ["NOPE"]}, "desk_reasons"),
        ({"webhook": "http://x"}, "webhook"),
    ],
)
def test_unsafe_or_unknown_settings_are_refused(pilot, change, field):
    checked = pilot.post("/api/ops/playbooks/Plum/check", json={"config": draft(**change)}).json()
    assert [p["field"] for p in checked["problems"]] == [field] and checked["preview"] == []
    res = pilot.post(
        "/api/ops/playbooks/Plum/publish", json={"config": draft(**change), "note": "try it", "base": 0}
    )
    assert res.status_code == 422 and cases.brand("Plum")["version"] == 0


def test_publish_preview_history_and_rollback(pilot, mock):
    change = draft(actions={"reattempt": True, "address": True, "prepaid": True, "rto": False}, tone="warm")
    before = len(mock.requests)
    checked = pilot.post("/api/ops/playbooks/Plum/check", json={"config": change}).json()
    assert {c["field"] for c in checked["changes"]} == {"tone", "actions"} and len(mock.requests) == before
    refused = next(p for p in checked["preview"] if p["reason"] == "CUSTOMER_REFUSED")
    assert refused["before"]["writes"] == ["rto"] and refused["after"]["writes"] == [] and refused["changed"]

    url = "/api/ops/playbooks/Plum"
    done = pilot.post(
        f"{url}/publish", json={"config": change, "note": "Returns need a person", "base": 0}
    ).json()
    assert (
        done["version"] == 1
        and done["versions"][0]["by"] == "Fatima"
        and done["versions"][-1]["version"] == 0
    )
    assert (
        pilot.post(
            f"{url}/publish", json={"config": draft(tone="formal"), "note": "stale", "base": 0}
        ).status_code
        == 409
    )
    back = pilot.post(f"{url}/rollback", json={"version": 0, "base": 1}).json()
    assert (
        back["version"] == 2
        and back["config"] == done["versions"][-1]["config"]
        and back["versions"][0]["rolled_back_to"] == 0
    )
    assert pilot.post(f"{url}/rollback", json={"version": 9, "base": 2}).status_code == 422


def test_playbook_leaves_a_reason_and_disputes_to_the_desk(pilot, mock):
    playbooks.publish(
        "Plum", draft(desk_reasons=["COD_NOT_READY"], disputes="desk", unclear_limit=1), "Ritu", "test", 0
    )
    engine.handle(A(4), "kal shaam ko")
    engine.handle(A(1), "nobody came")
    engine.handle(A(2), "blue seven window")
    assert all(cases.get(A(n))["needs_human"] for n in (1, 2, 4)) and writes(mock) == []


# Rollout ----------------------------------------------------------------------------------------------------------


def test_shadow_never_writes_and_the_desk_judges(pilot, mock):
    set_mode("shadow")
    engine.handle(A(1), "Tomorrow evening")
    said = engine.handle(A(1), "Yes")[0]["text"]
    case = cases.get(A(1))
    assert (
        writes(mock) == [] and "not booked yet" in said and case["outcomes"] == [] and case["booking"] is None
    )
    assert (
        case["proposal"]["mode"] == "shadow"
        and case["proposal"]["change"] == "re-attempt Tuesday, 15 Dec, evening"
    )
    url, pid = f"/api/ops/shipments/{A(1)}/proposal", case["proposal"]["id"]
    assert pilot.post(url, json={"id": pid, "verdict": "approve"}).status_code == 409
    assert pilot.post(url, json={"id": pid, "verdict": "agree"}).json()["proposal"]["status"] == "agreed"
    assert writes(mock) == []
    worker.tick()
    assert [w for w in writes(mock) if w != "webhooks"] == []


@pytest.mark.parametrize(
    "turns", [["I don't want it", "Yes, return it"], ["Tomorrow evening", "Yes"], ["STOP"]]
)
def test_shadow_blocks_every_kind_of_write(pilot, mock, turns):
    set_mode("shadow")
    for text in turns:
        engine.handle(A(5), text)
    assert writes(mock) == []


def test_stop_in_shadow_is_obeyed_at_once_and_reaches_the_tms_later(pilot, mock):
    set_mode("shadow")
    engine.handle(A(1), "STOP")
    assert cases.get(A(1))["state"] == cases.OPTED_OUT and engine.handle(A(1), "hello") == []
    worker.tick()
    assert writes(mock) == []
    set_mode("assisted")
    worker.tick()
    assert writes(mock, 1) == ["opt-out"]


def test_assisted_waits_for_a_named_approval(pilot, mock):
    set_mode("assisted")
    engine.handle(A(1), "Tomorrow evening")
    engine.handle(A(1), "Yes")
    assert writes(mock) == []
    pid = cases.get(A(1))["proposal"]["id"]
    done = pilot.post(f"/api/ops/shipments/{A(1)}/proposal", json={"id": pid, "verdict": "approve"}).json()
    assert (
        writes(mock, 1) == ["reattempt"]
        and done["booking"]["slot"] == "evening"
        and done["proposal"]["status"] == "approved"
    )
    assert (
        done["receipts"][0]["basis"]["by"] == "customer"
        and done["receipts"][0]["basis"]["approved_by"] == "Fatima"
    )
    assert "booked" in done["messages"][-1]["text"].lower()
    again = pilot.post(f"/api/ops/shipments/{A(1)}/proposal", json={"id": pid, "verdict": "approve"})
    assert again.status_code == 409 and writes(mock, 1) == ["reattempt"]


def test_a_new_message_withdraws_the_open_recommendation(pilot, mock):
    set_mode("assisted")
    engine.handle(A(1), "Tomorrow evening")
    engine.handle(A(1), "Yes")
    old = cases.get(A(1))["proposal"]["id"]
    engine.handle(A(1), "Actually Wednesday morning")
    assert (
        pilot.post(f"/api/ops/shipments/{A(1)}/proposal", json={"id": old, "verdict": "approve"}).status_code
        == 409
    )
    engine.handle(A(1), "Yes")
    new = cases.get(A(1))["proposal"]
    assert new["id"] != old and "Wednesday" in new["change"]
    pilot.post(f"/api/ops/shipments/{A(1)}/proposal", json={"id": new["id"], "verdict": "approve"})
    assert mock.shipments[A(1)]["reattempts"] == [{"date": "2026-12-16", "slot": "morning"}]


def test_rejected_recommendation_is_not_sent(pilot, mock):
    set_mode("assisted")
    engine.handle(A(5), "I don't want it")
    engine.handle(A(5), "Yes, return it")
    pid = cases.get(A(5))["proposal"]["id"]
    out = pilot.post(
        f"/api/ops/shipments/{A(5)}/proposal", json={"id": pid, "verdict": "reject", "note": "Call first"}
    ).json()
    assert writes(mock) == [] and out["proposal"]["note"] == "Call first" and out["needs_human"]


def test_the_stricter_mode_wins(pilot, mock):
    playbooks.publish("Plum", draft(mode="shadow"), "Ritu", "start slow", 0)
    case = cases.get(A(1))
    assert rollout.mode_for(case) == "shadow"
    set_mode("assisted")
    assert rollout.mode_for(case) == "shadow"
    playbooks.publish("Plum", draft(mode="automated"), "Ritu", "faster", 1)
    assert rollout.mode_for(case) == "assisted"


def test_kill_switch_stops_messages_and_writes_but_not_stop(pilot, mock):
    engine.handle(A(1), "Tomorrow evening")
    pilot.post("/api/ops/rollout", json={"paused": True, "note": "Something is wrong", "base": 0})
    assert engine.handle(A(1), "Yes") == [] and writes(mock) == []
    assert cases.get(A(1))["needs_human"]["reason"] == "Automation is switched off"
    clock.frozen += timedelta(hours=9)
    result = worker.tick()
    assert result["reminded"] == result["contacted"] == 0
    said = engine.handle(A(4), "STOP")
    assert said and cases.get(A(4))["state"] == cases.OPTED_OUT and writes(mock) == []


def test_evaluator_and_demo_stay_automated(talk, mock):
    set_mode("shadow", True)
    talk(1, "Tomorrow evening", "Yes")
    assert writes(mock, 1) == ["reattempt"]


def test_unfinished_write_is_still_finished_after_the_switch(pilot, mock, monkeypatch):
    engine.handle(A(1), "Tomorrow evening")
    mock.fail_before = 1.0
    monkeypatch.setattr(tms.time, "sleep", lambda s: None)
    engine.handle(A(1), "Yes")
    assert cases.get(A(1))["state"] == cases.ACTION_PENDING
    set_mode("shadow")
    mock.fail_before = 0
    engine.resume_pending(A(1))
    assert len(mock.shipments[A(1)]["reattempts"]) == 1 and cases.get(A(1))["booking"]


def test_loosening_needs_passing_checks_and_tightening_does_not(pilot, monkeypatch):
    assert (
        pilot.post("/api/ops/rollout", json={"mode": "shadow", "note": "start", "base": 0}).status_code == 200
    )
    monkeypatch.setattr(lab, "quick_check", lambda: {"passed": 1, "total": 2, "failed": ["CON-1"]})
    refused = pilot.post("/api/ops/rollout", json={"mode": "automated", "note": "ready", "base": 1})
    assert (
        refused.status_code == 409
        and "CON-1" in refused.json()["detail"]
        and rollout.current()["mode"] == "shadow"
    )
    monkeypatch.setattr(lab, "quick_check", lambda: {"passed": 2, "total": 2, "failed": []})
    assert (
        pilot.post("/api/ops/rollout", json={"mode": "assisted", "note": "ready", "base": 1}).status_code
        == 200
    )
    assert (
        pilot.post("/api/ops/rollout", json={"mode": "shadow", "note": "stale", "base": 0}).status_code == 409
    )
    history = pilot.get("/api/ops/studio").json()["history"]
    assert [(h["from"]["mode"], h["mode"], h["by"]) for h in history] == [
        ("shadow", "assisted", "Fatima"),
        ("automated", "shadow", "Fatima"),
    ]


# Integration checks ----------------------------------------------------------------------------------------------


def big_feed():
    fake = MockTMS([ndr(n) for n in range(1, 121)], rate_limit=10_000)
    tms.set_http_client(httpx.Client(transport=fake.transport()))
    return fake


def status(result):
    return {c["key"]: c["status"] for c in result["checks"]}


def test_checks_call_the_tms_and_never_write(http):
    fake = big_feed()
    assert http.get("/api/ops/studio").json()["checks"] is None  # nothing is green before a check ran
    result = http.post("/api/ops/studio/checks").json()
    seen = status(result)
    assert all(
        seen[k] == "ok" for k in ("connect", "pages", "schema", "shipment", "pincode", "budget", "storage")
    )
    assert seen["writes"] == "unknown" and seen["model"] == "unknown"
    assert len(fake.requests) == 4 and all(m == "GET" for m, _p, _k in fake.requests)
    assert "ops-key" not in str(result)


def test_checks_report_real_trouble(http, monkeypatch):
    fake = big_feed()
    for row in list(fake.ndrs.values())[:3]:
        row["attempt_no"] = None
    row["reason_code"] = "ALIEN"
    result = health.run("x")
    assert status(result)["schema"] == "warn" and "ALIEN" in str(result["checks"])
    assert next(f for f in result["coverage"] if f["field"] == "attempt_no")["have"] == 97

    page = fake._route
    monkeypatch.setattr(fake, "_route", lambda m, p, q, b: page(m, p, {**q, "page": 1}, b))
    assert status(health.run("x"))["pages"] == "fail"

    monkeypatch.setattr(settings, "tms_api_key", "bad")
    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))))
    seen = status(health.run("x"))
    assert seen["connect"] == "fail" and seen["pages"] == seen["schema"] == "unknown"
    assert not health.gate("x")["ok"]


def test_recent_errors_hold_no_shipment_or_key(http, mock, monkeypatch):
    monkeypatch.setattr(tms.time, "sleep", lambda s: None)
    mock.fail_before = 1.0
    with pytest.raises(tms.TMSUnavailable):
        tms.TMSClient("ops-key").shipment("DLVTEST000001")
    found = health.errors()
    assert found[0]["call"] == "GET shipments" and "DLV" not in str(found) and "ops-key" not in str(found)


@pytest.mark.parametrize(
    "path",
    [
        "intelligence",
        "lab",
        "studio",
        "readiness",
        "playbooks",
        "playbooks/Plum",
        "lab/runs/x",
        f"shipments/{A(1)}/evidence",
    ],
)
def test_new_pages_need_a_session(pilot, path):
    from app.main import app

    assert TestClient(app).get(f"/api/ops/{path}").status_code == 401


def test_readiness_states_only_what_was_measured(pilot):
    body = pilot.get("/api/ops/readiness").json()
    assert body["checks"] is None and body["live"] is None
    assert body["ledger"]["total"] == 7 and body["rollout"]["mode"] == "automated"
    sign_in("Karan")


def test_a_new_payment_link_is_not_a_difference_in_the_preview():
    from app import lab

    codes = ("SIM[number]DB4DF", "SIMBEBF[number]", "SIM01AB")
    seen = {
        lab._same_links({"replies": [f"Pay here: https://pay.dellivery.example/{c}\nThanks"]}) for c in codes
    }
    assert len(seen) == 1
