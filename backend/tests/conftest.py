import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import cases, clock, llm, store, tms
from app.config import settings
from tools.mock_tms import MockTMS

PASSCODE = "correct horse"
MONDAY = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)  # 10:30 IST


def ndr(n: int, reason="CUSTOMER_NOT_REACHABLE", language="en", remark="", **extra) -> dict:
    return {
        "ndr_id": f"NDRTEST{n:05d}",
        "awb": f"DLVTEST{n:06d}",
        "brand": "Plum",
        "reason_code": reason,
        "courier_remark": remark,
        "attempt_no": 1,
        "attempted_at": "2026-12-14T04:50:00.000Z",
        "payment_mode": "COD",
        "cod_amount": 899,
        "customer": {"name": "Asha Rao", "phone": f"90000{n:05d}", "preferred_language": language},
        "address": {"line1": "12, MG Road", "city": "Pune", "pincode": "411001"},
        "items": [{"sku": "SKU1", "name": "Kurta", "qty": 1}],
        **extra,
    }


NDRS = [
    ndr(1),
    ndr(2, "ADDRESS_ISSUE", remark="Address incomplete, house number missing"),
    ndr(3, "ADDRESS_ISSUE", remark="Could not locate, landmark needed"),
    ndr(4, "COD_NOT_READY", "hinglish"),
    ndr(5, "CUSTOMER_REFUSED", remark="Customer says not ordered"),
    ndr(6, "FUTURE_DELIVERY_REQUESTED", "ta"),
    ndr(7, language=None),
]


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "sqlite_path", str(tmp_path / "t.db"))
    monkeypatch.setattr(settings, "run_worker", False)
    monkeypatch.setattr(settings, "tms_api_key", "ops-key")
    monkeypatch.setattr(settings, "tms_rate_limit", 10_000)
    monkeypatch.setattr(settings, "tms_background_limit", 10_000)
    monkeypatch.setattr(settings, "llm_provider", "none")
    monkeypatch.setattr(settings, "ops_passcode", PASSCODE)
    monkeypatch.setattr(clock, "frozen", MONDAY)
    store.set_store(store.SQLiteStore(settings.sqlite_path))
    cases.reset_cache()
    # Keep retry tests fast without touching the limiter's logic.
    monkeypatch.setattr(tms.random, "uniform", lambda a, b: 0)
    yield
    store.set_store(None)
    tms.set_http_client(None)
    llm.set_provider(None)


@pytest.fixture
def mock():
    fake = MockTMS(json.loads(json.dumps(NDRS)), rate_limit=10_000, today=lambda: clock.now_ist().date())
    tms.set_http_client(httpx.Client(transport=fake.transport()))
    return fake


@pytest.fixture
def http(mock):
    return sign_in("Fatima")


def sign_in(name: str) -> TestClient:
    from app.main import app

    client = TestClient(app, headers={"X-Rescue-Desk": "1"})
    res = client.post("/api/ops/login", json={"passcode": PASSCODE, "name": name})
    assert res.status_code == 200, res.text
    return client


@pytest.fixture
def talk(http):
    """talk(awb_number, *turns) -> (conversation_id, [replies per turn])"""

    def run(n: int, *turns: str):
        res = http.post("/api/eval/conversations", json={"awb": f"DLVTEST{n:06d}", "tms_api_key": "ops-key"})
        assert res.status_code == 200, res.text
        cid, out = res.json()["conversation_id"], [[m["text"] for m in res.json()["messages"]]]
        for turn in turns:
            res = http.post(f"/api/eval/conversations/{cid}/messages", json={"text": turn})
            assert res.status_code == 200, res.text
            out.append([m["text"] for m in res.json()["messages"]])
        return cid, out

    return run
