"""One test per defect found by the reliability and security review of 26 December.

On the version before the fixes 30 of these 38 checks fail. The other eight are controls and variants it already
handled. They run against the mock TMS, some of them on the DynamoDB store as well."""

import threading
import time
from datetime import date, timedelta

import boto3
import httpx
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app import actions, cases, clock, engine, llm, nlu, store, throttle, tms, worker
from app.config import settings
from app.main import app
from tests.conftest import ndr


def A(n: int) -> str:
    return f"DLVTEST{n:06d}"


def known(mock, n: int, **change) -> dict:
    """A shipment of the pilot account that the desk has already written to."""
    row = {**ndr(n), **change}
    mock.ndrs[row["awb"]] = {**row, "status": "open"}
    mock.shipments[row["awb"]] = mock._shipment(row)
    engine.start(engine.ingest(row, "ops-key", "ops")[0])
    return cases.get(row["awb"])


def begin(http, awb: str, key: str):
    return http.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})


def say(http, conversation: str, text: str) -> list[str]:
    res = http.post(f"/api/eval/conversations/{conversation}/messages", json={"text": text})
    return [m["text"] for m in res.json()["messages"]]


@pytest.fixture(params=["sqlite", "dynamodb"])
def both_stores(request, monkeypatch, mock):
    if request.param == "sqlite":
        yield store.get_store()
        return
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    keys = ("pk", "sk")
    with mock_aws():
        boto3.client("dynamodb", region_name="ap-south-1").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": n, "KeyType": k} for n, k in zip(keys, ("HASH", "RANGE"), strict=True)],
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in keys],
        )  # fmt: skip
        store.set_store(store.DynamoStore("t", "ap-south-1"))
        cases.reset_cache()
        yield store.get_store()


# Accounts ------------------------------------------------------------------------------------------


def test_another_account_cannot_touch_a_pilot_conversation(http, mock, both_stores):
    """Sandbox keys open the same shipment numbers, and anyone may start an evaluation."""
    before = known(mock, 111)
    say(http, before["conversation_id"], "I want to talk to a person")
    started = begin(http, A(111), "stranger")
    assert started.status_code == 200 and started.json()["conversation_id"] != before["conversation_id"]
    after = cases.get(A(111))
    assert after["tenant"] == before["tenant"] and after["needs_human"] and after["source"] == "ops"
    # Their own conversation works, and writes to the shipment number the TMS knows.
    theirs = started.json()["conversation_id"]
    say(http, theirs, "tomorrow evening")
    say(http, theirs, "yes")
    assert mock.shipments[A(111)]["reattempts"] and cases.by_conversation(theirs)["outcomes"]
    assert http.get(f"/api/chat/{theirs}").json()["awb"] == A(111)


def test_the_pilot_key_keeps_one_record_per_shipment(http, mock):
    link = known(mock, 112)["conversation_id"]
    assert begin(http, A(112), "ops-key").json()["conversation_id"] == link


def test_a_stop_survives_somebody_elses_evaluation(http, mock):
    person = {"name": "A", "phone": "9876543210"}
    first, _ = known(mock, 101, customer=person), known(mock, 102, customer=person)
    say(http, first["conversation_id"], "STOP")
    begin(http, A(102), "stranger")
    assert cases.opted_out(cases.get(A(102)))


@pytest.mark.parametrize(
    "phone", ["+919876543210", "+91 98765 43210", "09876543210", 9876543210, "98765-43210"]
)
def test_a_stop_holds_however_the_number_is_written(http, mock, phone):
    first = known(mock, 103, customer={"name": "A", "phone": "9876543210"})
    say(http, first["conversation_id"], "STOP")
    assert cases.opted_out(known(mock, 104, customer={"name": "A", "phone": phone}))


def test_a_stop_filed_before_numbers_were_compared_by_digits_still_holds(mock):
    case = known(mock, 105, customer={"name": "A", "phone": "+91 98765 43210"})
    assert case["customer_as_written"] != case["customer_id"] and not cases.opted_out(case)
    store.get_store().put("OPTOUT", case["customer_as_written"], {"awb": "X", "at": "before"})
    assert cases.opted_out(case)


def test_a_link_from_an_earlier_failed_delivery_is_closed(http, mock):
    old = known(mock, 121)["conversation_id"]
    engine.start(engine.ingest({**ndr(121), "ndr_id": "NDRTEST99999"}, "ops-key", "ops")[0])
    res = http.post(f"/api/eval/conversations/{old}/messages", json={"text": "tomorrow evening"})
    assert res.status_code == 404
    assert http.get(f"/api/chat/{old}").status_code == 404


@pytest.mark.parametrize("key", ["schlüssel", "a\r\nX-Evil: 1", "ключ", "a\x00b", " "])
def test_a_key_that_cannot_be_a_key_is_refused(http, key):
    assert begin(http, A(1), key).status_code == 401


def test_a_stranger_cannot_lock_the_desk_out(mock):
    def client(ip):
        return TestClient(app, headers={"X-Rescue-Desk": "1"}, client=(ip, 1))

    for i in range(15):
        for _ in range(8):
            client(f"10.0.0.{i}").post("/api/ops/login", json={"passcode": "wrong wrong", "name": "x"})
    good = {"passcode": settings.ops_passcode, "name": "Owner"}
    assert client("192.168.1.1").post("/api/ops/login", json=good).status_code == 200


def test_the_model_has_an_hourly_ceiling(monkeypatch):
    class Counting:
        name = model = "fake"
        calls = 0

        def complete(self, *_):
            Counting.calls += 1
            raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(settings, "llm_hourly_limit", 3)
    monkeypatch.setattr(llm, "provider_name", lambda: "gemini")
    monkeypatch.setattr(llm, "provider", Counting)
    seen = []
    for _ in range(6):
        store.get_store().delete("LLM", "health")
        seen.append(llm.ask("hello", clock.now_ist().date(), "", "").status)
    assert seen[-3:] == ["paused"] * 3 and Counting.calls <= 3 * 2


def test_a_shared_limit_starts_again_each_window(monkeypatch):
    assert [throttle.count("x", 2, 60) for _ in range(3)] == [True, True, False]
    now = throttle.time.time()
    monkeypatch.setattr(throttle.time, "time", lambda: now + 61)
    assert throttle.count("x", 2, 60)


# Requests repeated by a client ----------------------------------------------------------------------


def test_a_message_sent_twice_is_answered_once(http, talk, mock, monkeypatch):
    """ "I don't want it", posted again while the first copy is answered, is not a yes to the return."""
    conversation, _ = talk(5)
    replies, real = [], engine.nlu.understand
    monkeypatch.setattr(
        engine.nlu, "understand", lambda *a: time.sleep(0.2) or real(*a)
    )  # long enough to overlap
    posts = [
        threading.Thread(target=lambda: replies.append(say(http, conversation, "I don't want it")))
        for _ in range(2)
    ]
    [t.start() for t in posts]
    [t.join() for t in posts]
    assert mock.shipments[A(5)]["status"] != "rto_initiated" and replies[0] == replies[1]


def test_the_same_words_later_are_a_new_message(talk, mock):
    _, out = talk(1, "tomorrow evening", "yes", "yes")
    assert len(mock.shipments[A(1)]["reattempts"]) == 1 and out[3]


# A TMS that misbehaves -------------------------------------------------------------------------------


def failing(mock, status: int, headers: dict | None = None) -> None:
    real = mock.handle

    def handle(method, path, *rest):
        if method == "POST":
            return status, {"error": {"code": "X", "message": "boom"}}, headers or {}
        return real(method, path, *rest)

    mock.handle = handle


def test_a_landmark_that_was_not_saved_is_not_called_saved(talk, mock):
    """The house, city and pincode already matched, so the read-back used to look right."""
    failing(mock, 500)
    talk(3, "near City Hospital", "yes")
    assert not cases.get(A(3))["outcomes"]
    assert all(r["status"] != "succeeded" for r in actions.history(A(3)))


def test_a_first_try_still_under_way_is_not_booked_again(http, talk, mock):
    """The first request timed out but the TMS was still working on it, so the retry is told 409."""
    transport, tries, late = mock.transport(), [], []

    def route(request):
        if request.method == "POST" and request.url.path.endswith("/reattempt"):
            tries.append(request)
            if len(tries) == 1:
                late.append(request)
                raise httpx.ReadTimeout("slow")
            if len(tries) == 2:
                body = {"error": {"code": "IDEMPOTENCY_IN_PROGRESS", "message": "in progress"}}
                return httpx.Response(409, json=body)
        return transport.handle_request(request)

    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(route)))
    conversation, _ = talk(1, "tomorrow evening", "yes")
    transport.handle_request(late[0])
    say(http, conversation, "tomorrow evening")
    say(http, conversation, "yes")
    assert len(mock.shipments[A(1)]["reattempts"]) == 1


def test_a_slot_that_closed_while_the_tms_was_down_is_asked_again(talk, mock):
    transport, down = mock.transport(), [True]

    def route(request):
        if down[0] and request.method == "POST":
            raise httpx.ConnectError("down")
        return transport.handle_request(request)

    tms.set_http_client(httpx.Client(transport=httpx.MockTransport(route)))
    talk(1, "today evening", "yes")
    clock.frozen += timedelta(hours=13)
    down[0] = False
    worker.tick()
    assert mock.shipments[A(1)]["reattempts"] == []


@pytest.mark.parametrize("wait", ["Tue, 01 Jan 2030 00:00:00 GMT", "999999"])
def test_a_wild_retry_after_does_not_stop_the_desk(wait):
    assert tms._retry_after(httpx.Response(429, headers={"Retry-After": wait})) <= tms.MAX_PAUSE_S


@pytest.mark.parametrize("bad", [{"brand": ""}, {"brand": None}, {"awb": ""}, {"awb": 12345}, {"awb": None}])
def test_one_bad_record_does_not_block_the_feed(mock, both_stores, bad):
    mock.ndrs[next(iter(mock.ndrs))].update(bad)
    worker.tick()
    worker.tick()
    assert len(cases.all_cases(0)) >= len(mock.ndrs) - 1 and worker.sync_state()["last_full_pass_at"]


def test_a_bad_webhook_does_not_block_the_next_one(mock, monkeypatch):
    real = mock.handle

    def handle(method, path, params, *rest):
        if params.get("awb") == "AAA":
            return 422, {"error": {"code": "BAD", "message": "bad awb"}}, {}
        return real(method, path, params, *rest)

    mock.handle = handle
    monkeypatch.setattr(worker, "_sync", lambda deadline: 0)
    for awb in ("AAA", A(1)):
        store.get_store().put("HOOK", awb, {"awb": awb})
    for _ in range(3):
        worker.tick()
    assert store.get_store().query("HOOK") == [] and cases.get(A(1))


def test_a_start_that_crashed_half_way_can_be_repeated(http, mock, monkeypatch):
    client = TestClient(app, raise_server_exceptions=False)
    real = cases.link
    monkeypatch.setattr(cases, "link", lambda case: 1 / 0)
    assert begin(client, A(1), "ops-key").status_code == 500
    monkeypatch.setattr(cases, "link", real)
    conversation = begin(client, A(1), "ops-key").json()["conversation_id"]
    assert say(client, conversation, "tomorrow evening")


def test_a_lock_whose_answer_was_lost_is_still_ours(both_stores):
    if isinstance(both_stores, store.SQLiteStore):
        pytest.skip("Only the DynamoDB client sends a write again by itself")
    real, sent = both_stores.db, []

    class Flaky:
        exceptions = real.exceptions

        def __getattr__(self, name):
            return getattr(real, name)

        def put_item(self, **put):
            if put["Item"]["pk"]["S"] == "LOCK" and "ConditionExpression" in put and not sent:
                sent.append(1)
                real.put_item(**put)
            return real.put_item(**put)

    both_stores.db = Flaky()
    with store.lock("x", wait_s=2):
        assert sent


def test_a_failing_tms_is_asked_less_and_less_often(talk, mock, monkeypatch):
    """One write that cannot get through must not use up the calls every other customer needs."""
    talk(1, "tomorrow evening")
    asked = []
    monkeypatch.setattr(engine, "resume_pending", lambda awb: asked.append(awb))
    with engine.lock(A(1)):
        case = cases.get(A(1))
        case["state"] = cases.ACTION_PENDING
        case["flags"]["retry"] = {"n": 3, "at": clock.iso(clock.utcnow() + timedelta(minutes=4))}
        cases.save(case)
    worker.tick()
    assert asked == []
    with engine.lock(A(1)):
        case = cases.get(A(1))
        case["flags"]["retry"]["at"] = clock.iso(clock.utcnow() - timedelta(seconds=1))
        cases.save(case)
    worker.tick()
    assert asked == [A(1)]


def test_stop_is_found_at_the_end_of_a_very_long_message():
    assert nlu.understand("blah " * 600 + ". STOP", date(2026, 12, 14)).intents == ["opt_out"]
    assert nlu.understand("tomorrow evening please " + "blah " * 600, date(2026, 12, 14)).slot == "evening"


def test_free_delivery_is_never_agreed_to():
    assert "promise" in nlu.understand("give it to me for free then", date(2026, 12, 14)).intents
