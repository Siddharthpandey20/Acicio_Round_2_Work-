import pytest
from fastapi.testclient import TestClient

from app import cases, engine
from app.config import settings
from app.main import app
from tests.conftest import PASSCODE, sign_in

DESK = {"X-Rescue-Desk": "1"}


@pytest.fixture
def stranger(mock):
    return TestClient(app)


def login(client, passcode=PASSCODE):
    return client.post("/api/ops/login", json={"passcode": passcode, "name": "Fatima"}, headers=DESK)


def test_every_ops_route_is_shut_to_strangers(stranger):
    open_routes = {"/api/ops/login", "/api/ops/logout"}
    seen = 0
    for path, methods in walk(app):
        if path.startswith("/api/ops") and path not in open_routes:
            for method in methods:
                url = path.replace("{awb}", "DLVTEST000001").replace("{name}", "Plum")
                res = stranger.request(method, url, headers=DESK, json={})
                assert res.status_code == 401, (method, path, res.status_code)
                seen += 1
    assert seen >= 11


def walk(application):
    spec = __import__("fastapi.openapi.utils", fromlist=["get_openapi"]).get_openapi(
        title="t", version="1", routes=application.routes
    )
    for path, item in spec["paths"].items():
        yield path, [m.upper() for m in item]


def test_public_routes_need_no_session(stranger):
    started = stranger.post(
        "/api/eval/conversations", json={"awb": "DLVTEST000001", "tms_api_key": "ops-key"}
    )
    assert started.status_code == 200
    cid = started.json()["conversation_id"]
    assert stranger.post(f"/api/eval/conversations/{cid}/messages", json={"text": "hi"}).status_code == 200
    assert stranger.get(f"/api/chat/{cid}").status_code == 200
    assert stranger.get("/api/health").status_code == 200


def test_cookie_is_http_only_strict_and_secure_on_https(mock):
    client = TestClient(app, base_url="https://desk.example")
    cookie = login(client).headers["set-cookie"].lower()
    assert all(part in cookie for part in ("httponly", "samesite=strict", "secure", "path=/api/ops"))
    assert PASSCODE not in cookie
    assert "strict-transport-security" in client.get("/api/health").headers


def test_sign_out_and_new_passcode_end_the_session(http, monkeypatch):
    other = sign_in("Karan")
    assert http.get("/api/ops/session").json() == {"name": "Fatima"}
    token = http.cookies["rescue_desk"]
    http.post("/api/ops/logout")
    http.cookies.set("rescue_desk", token)
    assert http.get("/api/ops/session").status_code == 401
    monkeypatch.setattr(settings, "ops_passcode", "a new passcode")
    assert other.get("/api/ops/session").status_code == 401


def test_guessing_is_slowed_down(stranger):
    assert [login(stranger, "wrong").status_code for _ in range(9)] == [401] * 8 + [429]
    assert login(stranger).status_code == 429  # even the right one, until the window passes


@pytest.mark.parametrize("passcode", ["", "short"])
def test_desk_is_shut_without_a_real_passcode(stranger, monkeypatch, passcode):
    monkeypatch.setattr(settings, "ops_passcode", passcode)
    assert login(stranger, passcode or "x").status_code == 503
    assert stranger.get("/api/ops/overview").status_code == 401


def test_other_sites_cannot_post_with_our_cookie(http):
    http.headers.pop("X-Rescue-Desk")
    assert http.post("/api/ops/shipments/X/takeover").status_code == 403
    res = http.options("/api/ops/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})  # fmt: skip
    assert "access-control-allow-origin" not in res.headers


def test_security_headers_and_no_api_docs(stranger):
    res = stranger.get("/api/health")
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    assert stranger.get("/api/openapi.json").status_code == 404


def test_demo_chat_is_a_new_sandbox_parcel_with_a_public_trace(stranger, mock):
    res = stranger.post("/api/chat/demo", json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"})
    cid = res.json()["conversation_id"]
    for text in ("tomorrow evening", "yes"):
        stranger.post(f"/api/chat/{cid}/messages", json={"text": text})
    trace = stranger.get(f"/api/chat/{cid}/trace").json()
    assert [d["decided"] for d in trace["decisions"]] == ["Changed the shipment in the TMS", "Asked the customer to confirm"]  # fmt: skip
    receipt = trace["receipts"][0]
    assert receipt["awb"].startswith("DLVSBX") and receipt["status"] == "accepted"
    assert receipt["tms"]["next_attempt"] == {"date": "2026-12-15", "slot": "evening"}
    assert receipt["customer_told_at"] and receipt["basis"]["by"] == "customer"
    pilot = [c for c in cases.all_cases(0) if c["source"] != "demo"]
    assert not pilot


def test_trace_is_not_available_for_pilot_customers(stranger, mock):
    case, _ = engine.ingest(mock.ndrs["DLVTEST000001"], "k", "ops")
    assert stranger.get(f"/api/chat/{case['conversation_id']}/trace").status_code == 404


def test_demo_is_limited(stranger):
    codes = [stranger.post("/api/chat/demo", json={}).status_code for _ in range(31)]
    assert codes[29] == 200 and codes[30] == 429
