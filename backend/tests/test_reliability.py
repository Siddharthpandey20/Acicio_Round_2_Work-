import json
import threading
import time
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import actions, cases, clock, engine, tms, worker
from app.config import settings
from app.sim_tms import MockTMS
from app.store import LockTimeout, SQLiteStore, lock, set_store
from app.tms import RateLimiter, TMSClient, TMSRejected, TMSUnavailable
from tests.conftest import NDRS

AWB = "DLVTEST000001"


def two_addresses(monkeypatch, known_at: str):
    """Two sandbox addresses with separate keys, as the real ones are. Returns the calls each one got."""
    fake = MockTMS(json.loads(json.dumps(NDRS)), rate_limit=10_000, today=lambda: clock.now_ist().date())
    inner, seen = fake.transport(), []

    def route(request):
        seen.append((request.url.host, request.method))
        if request.url.host != known_at:
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Invalid API key"}})
        return inner.handle_request(request)

    monkeypatch.setattr(tms.settings, "tms_base_url", "https://first.test")
    monkeypatch.setattr(tms.settings, "tms_fallback_url", "https://second.test")
    tms._home.clear()
    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(route)))
    return fake, seen


@pytest.mark.parametrize("known_at", ["first.test", "second.test"])
def test_an_evaluator_key_works_whichever_sandbox_address_made_it(monkeypatch, known_at):
    from app.main import app

    fake, seen = two_addresses(monkeypatch, known_at)
    client = TestClient(app)
    started = client.post("/api/eval/conversations", json={"awb": AWB, "tms_api_key": "ops-key"})
    assert started.status_code == 200, started.text
    tms._home.clear()  # the next message may reach another instance
    for text in ("Wednesday evening", "yes"):
        client.post(
            f"/api/eval/conversations/{started.json()['conversation_id']}/messages", json={"text": text}
        )
    assert fake.shipments[AWB]["next_attempt"]["slot"] == "evening"
    assert {host for host, method in seen if method == "POST"} == {known_at}


def test_a_key_neither_address_knows_is_refused(monkeypatch):
    from app.main import app

    _, seen = two_addresses(monkeypatch, "nowhere")
    assert (
        TestClient(app)
        .post("/api/eval/conversations", json={"awb": AWB, "tms_api_key": "ops-key"})
        .status_code
        == 401
    )
    assert [host for host, _ in seen] == ["first.test", "second.test"]


def keys(mock, path):
    return [k for m, p, k in mock.requests if m == "POST" and p.endswith(path)]


class Flaky:
    """Fail the first n write calls in a chosen way."""

    def __init__(self, mock, n, how):
        self.mock, self.left, self.how = mock, n, how

    def install(self):
        real = self.mock.handle

        def handle(method, *args):
            if method == "POST" and self.left > 0:
                self.left -= 1
                if self.how == "lost":  # committed, answer lost
                    real(method, *args)
                elif self.how == "limited":
                    return 429, {"error": "slow"}, {"Retry-After": "0"}
                return 500, {"error": "boom"}, {}
            return real(method, *args)

        self.mock.handle = handle


@pytest.mark.parametrize("how", ["before", "lost", "limited"])
def test_retry_reuses_the_key_and_books_once(talk, mock, how):
    Flaky(mock, 3, how).install()
    _, out = talk(1, "tomorrow evening", "yes")
    assert mock.shipments[AWB]["reattempts"] == [{"date": "2026-12-15", "slot": "evening"}]
    assert len(set(keys(mock, "/reattempt"))) == 1 and "Done." in out[2][0]


def test_lost_answer_is_reconciled_by_reading_back(talk, mock):
    Flaky(mock, 99, "lost").install()
    _, out = talk(1, "tomorrow evening", "yes")
    record = actions.history(AWB)[0]
    assert record["status"] == "accepted" and record["reconciled"] and "Done." in out[2][0]
    assert len(mock.shipments[AWB]["reattempts"]) == 1


def test_outage_is_not_reported_as_done_and_worker_finishes(talk, mock):
    flaky = Flaky(mock, 99, "before")
    flaky.install()
    _, out = talk(1, "tomorrow evening", "yes", "is it done?")
    assert "has not confirmed" in out[2][0] and cases.get(AWB)["state"] == cases.ACTION_PENDING
    flaky.left = 0
    worker.tick()
    case = cases.get(AWB)
    assert case["state"] == cases.RESOLVED and len(mock.shipments[AWB]["reattempts"]) == 1
    assert "Done." in cases.messages(case)[-1]["text"]
    assert len({r["idempotency_key"] for r in actions.history(AWB)}) == 1


def test_stop_during_outage_still_finishes_the_confirmed_booking_silently(talk, mock):
    flaky = Flaky(mock, 99, "before")
    flaky.install()
    talk(1, "tomorrow evening", "yes", "STOP")
    flaky.left = 0
    before = len(cases.messages(cases.get(AWB)))
    worker.tick()
    ship = mock.shipments[AWB]
    assert len(ship["reattempts"]) == 1 and ship["opted_out"]
    assert len(cases.messages(cases.get(AWB))) == before and cases.get(AWB)["state"] == cases.OPTED_OUT


def test_rejection_goes_to_the_desk(talk, mock, monkeypatch):
    real = mock.handle

    def handle(method, *args):
        return (
            (422, {"error": {"code": "x", "message": "Hub closed"}}, {})
            if method == "POST"
            else real(method, *args)
        )

    monkeypatch.setattr(mock, "handle", handle)
    _, out = talk(1, "tomorrow evening", "yes")
    assert "did not accept" in out[2][0] and "Hub closed" in cases.get(AWB)["needs_human"]["reason"]


def test_two_simultaneous_yes_book_once(http, talk, mock):
    cid, _ = talk(1, "tomorrow evening")
    url = f"/api/eval/conversations/{cid}/messages"
    threads = [
        threading.Thread(target=http.post, args=(url,), kwargs={"json": {"text": "yes"}}) for _ in range(6)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(mock.shipments[AWB]["reattempts"]) == 1 and len(keys(mock, "/reattempt")) == 1


def test_writes_require_a_key():
    with pytest.raises(ValueError):
        TMSClient("k")._request("POST", "/v1/shipments/x/rto", json={})


def test_client_error_is_not_retried(mock):
    with pytest.raises(TMSRejected) as err:
        TMSClient("k").shipment("NOPE")
    assert err.value.status == 404 and err.value.attempts == 1


def test_connect_failure_is_not_uncertain(monkeypatch):
    def refuse(req):
        raise httpx.ConnectError("no route")

    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(refuse)))
    with pytest.raises(TMSUnavailable) as err:
        TMSClient("k").write("A", "rto", {}, "key")
    assert not err.value.uncertain

    def hang(req):
        raise httpx.ReadTimeout("slow")

    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(hang)))
    with pytest.raises(TMSUnavailable) as err:
        TMSClient("k").write("A", "rto", {}, "key")
    assert err.value.uncertain


@pytest.fixture
def quotas(monkeypatch):
    monkeypatch.setattr(settings, "tms_rate_limit", 28)
    monkeypatch.setattr(settings, "tms_background_limit", 16)


def test_rate_limit_is_shared_by_concurrent_callers(quotas):
    limiters = [RateLimiter("shared") for _ in range(8)]  # as if in separate processes
    results = []

    def call(limiter):
        for _ in range(6):
            results.append(limiter.acquire(False, time.monotonic() + 0.01))

    threads = [threading.Thread(target=call, args=(r,)) for r in limiters]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 28


def test_polling_and_customers_cannot_starve_each_other(quotas):
    def granted(limiter, background, n=40):
        return sum(limiter.acquire(background, time.monotonic() + 0.01) for _ in range(n))

    ops_key = TMSClient(settings.tms_api_key).key_id
    busy_chat = RateLimiter(ops_key)
    assert granted(busy_chat, False) == 22 and granted(busy_chat, True) == 6
    assert granted(RateLimiter("other"), True) == 16 and granted(RateLimiter("other"), False) == 12


def test_retry_after_blocks_everyone(quotas):
    RateLimiter("k3").block(30)
    assert not RateLimiter("k3").acquire(False, time.monotonic() + 1)


def test_exactly_one_reminder_then_the_desk(mock):
    case, _ = engine.ingest(mock.ndrs[AWB], "k", "ops")
    engine.start(case)
    for _ in range(11):
        clock.frozen += timedelta(hours=1)
        worker.tick()
        worker.tick()
    sent = [m for m in cases.messages(cases.get(AWB)) if m["sender"] == "agent"]
    assert len(sent) == 2 and cases.get(AWB)["needs_human"]["reason"] == "No reply after one reminder"


def test_reply_cancels_reminder(talk):
    talk(1, "hello")
    clock.frozen += timedelta(hours=5)
    assert engine.remind(AWB) is None


def test_sync_pages_contacts_and_is_repeatable(mock):
    worker.tick()
    first = {c["awb"]: c["conversation_id"] for c in cases.all_cases(0)}
    assert len(first) == len(mock.ndrs) and all(c["contacted_at"] for c in cases.all_cases(0))
    clock.frozen += timedelta(minutes=10)
    worker.tick()
    assert {c["awb"]: c["conversation_id"] for c in cases.all_cases(0)} == first
    assert all(len(cases.messages(c)) == 1 for c in cases.all_cases(0))


def test_webhook_only_triggers_a_lookup(http, mock, monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", "s3cret")
    assert http.post("/api/webhooks/tms/wrong", json={"awb": AWB}).status_code == 404
    assert http.post("/api/webhooks/tms/s3cret", json={"event": "ndr", "data": {"awb": AWB}}).json() == {
        "accepted": 1
    }
    worker.tick()
    assert cases.get(AWB)["reason"] == "CUSTOMER_NOT_REACHABLE"


def test_lock_excludes_and_expires(tmp_path):
    set_store(SQLiteStore(str(tmp_path / "l.db")))
    seen = []

    def other():
        try:
            with lock("x", wait_s=0.05):
                seen.append("in")
        except LockTimeout:
            seen.append("out")

    with lock("x"), lock("x"):
        t = threading.Thread(target=other)
        t.start()
        t.join()
    t = threading.Thread(target=other)
    t.start()
    t.join()
    assert seen == ["out", "in"]


def test_lambda_function_url_event(mock, monkeypatch):
    from app import lambda_handler

    event = {
        "version": "2.0", "rawPath": "/api/eval/conversations", "rawQueryString": "", "isBase64Encoded": False,
        "headers": {"content-type": "application/json", "host": "x"},
        "requestContext": {"http": {"method": "POST", "path": "/api/eval/conversations", "sourceIp": "1.1.1.1", "protocol": "HTTP/1.1"}, "stage": "$default"},
        "body": '{"awb": "DLVTEST000001", "tms_api_key": "k"}',
    }  # fmt: skip
    res = lambda_handler.web(event, None)
    assert res["statusCode"] == 200 and "conversation_id" in res["body"]
