"""The voice call: when it may be made, that it can never be made twice, and that chat rules hold on it."""

import base64
import hashlib
import hmac
import re
import threading
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from app import actions, api_voice, cases, clock, engine, playbooks, rollout, voice, worker
from app.config import _hours, _phones, settings
from app.store import get_store
from tests.conftest import MONDAY, NDRS

NUMBER = "+919000000001"


def silent(n: int = 1, source: str = "ops") -> str:
    """A customer who got the first message and the reminder and never wrote."""
    awb = f"DLVTEST{n:06d}"
    clock.frozen = MONDAY
    case, _ = engine.ingest(next(x for x in NDRS if x["awb"] == awb), "ops-key", source)
    engine.start(case)
    clock.frozen = MONDAY + timedelta(hours=2, minutes=1)
    assert engine.remind(awb) == "reminded"
    clock.frozen = MONDAY + timedelta(hours=4, minutes=2)
    assert engine.hand_off_silent(awb) == "handed_off"
    return awb


@pytest.fixture
def line(mock, monkeypatch):
    """A phone provider that records what it was asked to dial."""
    monkeypatch.setattr(settings, "twilio_account_sid", "AC0")
    monkeypatch.setattr(settings, "twilio_auth_token", "token")
    monkeypatch.setattr(settings, "voice_from", "+911140000000")
    monkeypatch.setattr(settings, "voice_live", True)
    monkeypatch.setattr(settings, "public_url", "https://desk.example")
    monkeypatch.setattr(settings, "voice_allowed", (NUMBER, "+919000000004", "+919000000006"))
    dialled, answer = [], {"status": 201, "error": None}

    def respond(req: httpx.Request) -> httpx.Response:
        dialled.append({k: v[0] for k, v in parse_qs(req.content.decode()).items()})
        if answer["error"]:
            raise answer["error"]
        return httpx.Response(answer["status"], json={"sid": "CA1"})

    voice.set_http_client(httpx.Client(transport=httpx.MockTransport(respond)))
    allow("Plum")
    yield type("Line", (), {"dialled": dialled, "answer": answer})
    voice.set_http_client(None)


def allow(brand: str) -> None:
    now = cases.brand(brand)
    playbooks.publish(brand, {**playbooks.config_of(now), "voice": "after_silence"}, "Ritu", "Allow calls", now["version"])  # fmt: skip


def signature(path: str, form: dict) -> str:
    text = "https://desk.example" + path + "".join(f"{k}{form[k]}" for k in sorted(form))
    return base64.b64encode(hmac.new(b"token", text.encode(), hashlib.sha1).digest()).decode()


def provider(http, path: str, **form):
    return http.post(path, data=form, headers={"X-Twilio-Signature": signature(path, form)})


# When a call may be made ---------------------------------------------------------------------------------------


def test_without_an_account_nobody_is_called(mock):
    awb = silent()
    allow("Plum")
    assert voice.phone(awb) is None
    assert voice.refusal(cases.get(awb)) == "No telephony account is connected"
    assert not voice.calls(awb)


def test_a_silent_customer_is_called_once_and_never_again(line):
    awb = silent()
    assert voice.phone(awb)["status"] == "ringing"
    assert voice.phone(awb) is None and not voice.after_silence(awb)
    assert [d["To"] for d in line.dialled] == [NUMBER]


@pytest.mark.parametrize("error", [httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x")])
def test_a_lost_answer_from_the_provider_is_not_dialled_again(line, error):
    line.answer["error"] = error
    awb = silent()
    assert voice.phone(awb)["status"] == "unknown"
    line.answer["error"] = None
    assert voice.phone(awb) is None and len(line.dialled) == 1


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda awb: engine.handle(awb, "STOP"), "The customer said STOP"),
        (lambda awb: engine.handle(awb, "hello"), "The customer is answering in the chat"),
        (lambda awb: engine.take_over(awb, "Fatima"), "A person has this conversation"),
        (lambda awb: rollout.change("Ritu", "stop", paused=True), "Automation is switched off"),
        (lambda awb: setattr(clock, "frozen", MONDAY + timedelta(hours=10)), "Calls are made from 10:00 to 19:00"),
        (lambda awb: setattr(settings, "voice_allowed", ()), "This number is not on the approved list"),
    ],
)  # fmt: skip
def test_reasons_not_to_call(line, monkeypatch, change, why):
    awb = silent()
    monkeypatch.setattr(settings, "voice_allowed", settings.voice_allowed)
    change(awb)
    assert voice.refusal(cases.get(awb)) == why
    assert voice.phone(awb) is None and not line.dialled


def test_a_brand_that_did_not_allow_calls_gets_none(line):
    awb = silent()
    now = cases.brand("Plum")
    playbooks.publish(
        "Plum", {**playbooks.config_of(now), "voice": "off"}, "Ritu", "No calls", now["version"]
    )
    assert voice.phone(awb) is None and not line.dialled


def test_an_address_problem_is_never_a_call(line):
    assert voice.refusal(cases.get(silent(2))) == "An address is never asked for on a call"


@pytest.mark.parametrize("source", ["demo", "eval", "replay"])
def test_only_pilot_customers_are_phoned(line, source):
    assert voice.refusal(cases.get(silent(1, source))) == "Test and demo customers are never phoned"


def test_the_daily_limit_holds(line, monkeypatch):
    monkeypatch.setattr(settings, "voice_daily_limit", 1)
    a, b = silent(1), silent(4)
    assert voice.phone(a) and voice.phone(b) is None
    assert len(line.dialled) == 1


def test_the_worker_calls_after_the_reminder_stayed_unanswered(line, monkeypatch):
    monkeypatch.setattr(settings, "tms_api_key", "")
    awb = silent()
    assert worker.tick()["called"] == 1
    assert worker.tick()["called"] == 0
    assert [c["status"] for c in voice.calls(awb)] == ["ringing"]


# The provider's webhooks ----------------------------------------------------------------------------------------


def test_a_phone_call_books_a_slot(line, mock, http):
    awb = silent()
    call = voice.phone(awb)
    base = f"/api/voice/twilio/{call['id']}"
    first = provider(http, f"{base}/answer", CallSid="CA1", AnsweredBy="human")
    assert first.status_code == 200 and "automated call" in first.text and "<Gather" in first.text
    assert f"{base}/turn/1" in first.text
    ask = provider(http, f"{base}/turn/1", SpeechResult="Wednesday evening", Confidence="0.9")
    assert "Wednesday, 16 Dec" in ask.text and "press 1" in ask.text
    assert not mock.shipments[awb]["reattempts"]  # nothing is booked before the yes
    done = provider(http, f"{base}/turn/2", Digits="1")
    assert "<Hangup/>" in done.text and "<Gather" not in done.text
    assert mock.shipments[awb]["reattempts"] == [{"date": "2026-12-16", "slot": "evening"}]
    provider(http, f"{base}/status", CallStatus="completed")
    assert voice.calls(awb)[0]["status"] == "completed"
    assert cases.unseal(actions.history(awb)[0]["payload"])["note"] == "Customer confirmed this slot on call"
    assert {m.get("channel") for m in cases.messages(cases.get(awb)) if m["sender"] == "customer"} == {"call"}


def test_a_repeated_webhook_repeats_the_answer_and_books_once(line, mock, http):
    awb = silent()
    base = f"/api/voice/twilio/{voice.phone(awb)['id']}"
    provider(http, f"{base}/answer", AnsweredBy="human")
    provider(http, f"{base}/turn/1", SpeechResult="Wednesday evening")
    a = provider(http, f"{base}/turn/2", Digits="1")
    b = provider(http, f"{base}/turn/2", Digits="1")
    assert a.text == b.text and len(mock.shipments[awb]["reattempts"]) == 1


def test_an_unsigned_webhook_is_refused(line, mock, http):
    awb = silent()
    path = f"/api/voice/twilio/{voice.phone(awb)['id']}/answer"
    assert http.post(path, data={"AnsweredBy": "human"}).status_code == 403
    good = signature(path, {"AnsweredBy": "human"})
    assert http.post(path, data={"AnsweredBy": "x"}, headers={"X-Twilio-Signature": good}).status_code == 403


def test_a_machine_hears_nothing(line, mock, http):
    awb = silent()
    base = f"/api/voice/twilio/{voice.phone(awb)['id']}"
    out = provider(http, f"{base}/answer", AnsweredBy="machine_start")
    assert "<Say" not in out.text and "<Hangup/>" in out.text
    assert voice.calls(awb)[0]["status"] == "machine"
    assert cases.get(awb)["needs_human"]  # the desk still has it


def test_no_answer_leaves_the_shipment_with_the_desk(line, mock, http):
    awb = silent()
    base = f"/api/voice/twilio/{voice.phone(awb)['id']}"
    provider(http, f"{base}/status", CallStatus="no-answer")
    assert voice.calls(awb)[0]["status"] == "no_answer" and cases.get(awb)["needs_human"]["silent"]


# The same call in the browser -------------------------------------------------------------------------------------


def demo(http, reason="CUSTOMER_NOT_REACHABLE", language="en") -> str:
    res = http.post("/api/chat/demo", json={"reason": reason, "language": language})
    assert res.status_code == 200, res.text
    return res.json()["conversation_id"]


def ring(http, chat: str) -> str:
    res = http.post(f"/api/voice/browser/{chat}/ring")
    assert res.status_code == 200, res.text
    return f"/api/voice/browser/calls/{res.json()['call_id']}"


@pytest.mark.parametrize(
    ("language", "wish", "locale"),
    [("en", "Wednesday evening", "en-IN"), ("hi", "बुधवार शाम को", "hi-IN"), ("hinglish", "बुधवार शाम को", "hi-IN"), ("ta", "புதன் மாலை", "ta-IN")],
)  # fmt: skip
def test_a_browser_call_in_every_language(http, mock, language, wish, locale):
    chat = demo(http, language=language)
    base = ring(http, chat)
    first = http.post(f"{base}/answer").json()
    assert first["locale"] == locale and not first["end"] and first["next"] == 1
    ask = http.post(f"{base}/turn", json={"n": 1, "speech": wish}).json()
    assert ask["keys"] and not ask["end"]
    done = http.post(f"{base}/turn", json={"n": 2, "digits": "1"}).json()
    assert done["end"]
    case = cases.by_conversation(chat)
    assert case["booking"]["date"] == "2026-12-16" and case["language"] == language
    said = " ".join([*first["say"], *ask["say"], *done["say"]])
    assert not set("•₹*") & set(said) and "STOP" not in said


def test_nine_on_the_keypad_is_a_stop_for_good(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    out = http.post(f"{base}/turn", json={"n": 1, "digits": "9"}).json()
    assert out["end"] and cases.opted_out(cases.by_conversation(chat))
    assert http.post(f"/api/voice/browser/{chat}/ring").status_code == 409


def test_zero_reaches_a_person(http, mock):
    chat = demo(http, language="ta")
    base = ring(http, chat)
    http.post(f"{base}/answer")
    assert http.post(f"{base}/turn", json={"n": 1, "digits": "0"}).json()["end"]
    assert cases.by_conversation(chat)["needs_human"]["reason"] == "Customer asked for a person"


def test_keys_mean_nothing_before_a_question_they_can_answer(http, mock):
    base = ring(http, demo(http))
    http.post(f"{base}/answer")
    out = http.post(f"{base}/turn", json={"n": 1, "digits": "1"}).json()
    assert "did not hear" in out["say"][0] and not out["end"]


@pytest.mark.parametrize("language", ["en", "hi", "hinglish", "ta"])
def test_a_return_needs_the_key_after_its_own_question(http, mock, language):
    chat = demo(http, "CUSTOMER_REFUSED", language)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    wish = {"en": "I don't want it", "hi": "नहीं चाहिए", "hinglish": "नहीं चाहिए", "ta": "வேண்டாம்"}[language]
    ask = http.post(f"{base}/turn", json={"n": 1, "speech": wish}).json()
    case = cases.by_conversation(chat)
    assert ask["keys"] and mock.shipments[case["awb"]]["status"] == "NDR"
    assert http.post(f"{base}/turn", json={"n": 2, "digits": "1"}).json()["end"]
    assert mock.shipments[case["awb"]]["status"] == "RTO_CONFIRMED"


def test_an_address_said_on_a_call_is_left_to_the_chat(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    out = http.post(f"{base}/turn", json={"n": 1, "speech": "my address is wrong"}).json()
    case = cases.by_conversation(chat)
    assert out["end"] and "cannot take an address" in out["say"][0] and case["needs_human"]
    assert not actions.history(case["awb"])


def test_three_silences_end_the_call_and_the_desk_keeps_it(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    outs = [http.post(f"{base}/turn", json={"n": n}).json()["end"] for n in (1, 2, 3)]
    assert outs == [False, False, True] and cases.by_conversation(chat)["needs_human"]["silent"]


def test_the_browser_call_is_only_for_demo_parcels(http, mock, talk):
    cid, _ = talk(1)
    assert http.post(f"/api/voice/browser/{cid}/ring").status_code == 409


def test_a_customer_who_wrote_meanwhile_is_not_asked_again(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"/api/chat/{chat}/messages", json={"text": "tomorrow morning"})
    out = http.post(f"{base}/answer").json()
    assert out["end"] and len(out["say"]) == 1


def test_a_slow_tms_is_not_reported_as_done(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    http.post(f"{base}/turn", json={"n": 1, "speech": "Wednesday evening"})
    mock.fail_before = 1.0
    out = http.post(f"{base}/turn", json={"n": 2, "speech": "yes"}).json()
    case = cases.by_conversation(chat)
    assert case["state"] == cases.ACTION_PENDING and out["end"] and "booked for" not in " ".join(out["say"])


def test_only_the_demo_page_may_use_the_microphone(http):
    assert "microphone=()" in http.get("/api/health").headers["permissions-policy"]
    assert "microphone=(self)" in http.get("/demo").headers["permissions-policy"]


def test_an_address_said_in_one_breath_is_not_read_back_or_kept_in_clear(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    said = "My flat is 77 Falcon Towers, MG Road, near City Mall, pincode 411045"
    out = http.post(f"{base}/turn", json={"n": 1, "speech": said}).json()
    assert out["end"] and "Falcon" not in " ".join(out["say"]) and "411045" not in " ".join(out["say"])
    assert "Falcon" not in str(get_store().get("CALL", base.rsplit("/", 1)[1]))
    case = cases.by_conversation(chat)
    assert case["needs_human"] and not case["pending"] and not case["outcomes"]


def test_the_demo_record_and_chat_show_what_was_said_on_the_call(http, mock):
    chat = demo(http)
    assert http.get(f"/api/chat/{chat}/trace").json()["cannot_ring"] is None
    base = ring(http, chat)
    http.post(f"{base}/answer")
    http.post(f"{base}/turn", json={"n": 1, "speech": "Wednesday evening"})
    http.post(f"{base}/turn", json={"n": 2, "digits": "1"})
    record = http.get(f"/api/chat/{chat}/trace").json()
    call = record["calls"][0]
    assert (call["line"], call["status"]) == ("browser", "completed")
    said = [m["text"] for m in call["messages"] if m["sender"] == "customer"]
    assert said == ["Wednesday evening", "yes"]
    assert [d["on_call"] for d in record["decisions"]] == [True, True]
    shown = http.get(f"/api/chat/{chat}").json()["messages"]
    assert {m["id"] for m in shown if m["on_call"]} == {m["id"] for m in call["messages"]}
    assert not any(m["on_call"] for m in shown[:2])  # the first message and the reminder were written
    assert record["cannot_ring"] == voice.ONE_CALL


def test_a_decision_after_the_call_is_not_marked_as_said_on_it(http, mock):
    chat = demo(http)
    base = ring(http, chat)
    http.post(f"{base}/answer")
    http.post(f"{base}/end", json={})
    http.post(f"/api/chat/{chat}/messages", json={"text": "Wednesday evening"})
    assert "on_call" not in http.get(f"/api/chat/{chat}/trace").json()["decisions"][0]


def test_a_refused_ring_sends_no_reminder(http, mock):
    chat = demo(http, "ADDRESS_ISSUE")
    before = len(http.get(f"/api/chat/{chat}").json()["messages"])
    why = "An address is never asked for on a call"
    assert http.get(f"/api/chat/{chat}/trace").json()["cannot_ring"] == why
    assert http.post(f"/api/voice/browser/{chat}/ring").json()["detail"] == why
    assert len(http.get(f"/api/chat/{chat}").json()["messages"]) == before


def test_the_record_shows_a_pincode_check_only_when_the_tms_made_one(http, mock):
    chat = demo(http, "ADDRESS_ISSUE")

    def say(text: str) -> dict:
        http.post(f"/api/chat/{chat}/messages", json={"text": text})
        return http.get(f"/api/chat/{chat}/trace").json()["decisions"][0]

    assert "pincode" not in say(
        "Flat 9, Hill View, near City Mall, 41104"
    )  # five digits, never sent to the TMS
    assert say("Flat 9, Hill View, near City Mall, 999999")["pincode"] == {
        "pincode": "999999",
        "serviceable": False,
    }
    assert say("411045")["pincode"] == {"pincode": "411045", "serviceable": True}


def test_the_studio_shows_the_phone_line_as_it_is_now(http, mock, monkeypatch):
    ring(http, demo(http))
    now = http.get("/api/ops/studio").json()["voice"]
    assert (now["connected"], now["phone_calls"], now["browser_calls"]) == (False, 0, 1)
    for name in ("twilio_account_sid", "twilio_auth_token", "voice_from", "public_url"):
        assert not http.get("/api/ops/studio").json()["voice"]["connected"]
        monkeypatch.setattr(settings, name, "x")
    assert http.get("/api/ops/studio").json()["voice"]["connected"]


def test_the_owner_can_ring_an_approved_phone_about_a_practice_parcel(line, http):
    clock.frozen = MONDAY + timedelta(hours=1)
    r = http.post("/api/ops/studio/test-call", json={"number": 1, "language": "hi"})
    assert r.status_code == 200 and r.json()["status"] == "ringing"
    assert [d["To"] for d in line.dialled] == ["+919000000004"]
    case = cases.get(r.json()["awb"])
    assert case["source"] == "demo" and "already called" in voice.refusal(case)
    assert "+9190" not in http.get("/api/ops/studio").text  # approved numbers are shown by their last digits


def test_a_test_call_keeps_the_other_rules(line, http, monkeypatch):
    clock.frozen = MONDAY + timedelta(hours=1)
    assert http.post("/api/ops/studio/test-call", json={"number": 9}).status_code == 404
    monkeypatch.setattr(settings, "voice_daily_limit", 0)
    assert http.post("/api/ops/studio/test-call", json={}).status_code == 409
    monkeypatch.setattr(settings, "voice_daily_limit", 20)
    clock.frozen = MONDAY + timedelta(hours=11)  # 21:30
    assert http.post("/api/ops/studio/test-call", json={}).status_code == 409
    clock.frozen = MONDAY + timedelta(hours=1)
    rollout.change("Ritu", "stop", paused=True)
    assert http.post("/api/ops/studio/test-call", json={}).status_code == 409
    assert line.dialled == []


def test_no_test_call_without_an_account(http, mock):
    assert http.post("/api/ops/studio/test-call", json={}).status_code == 409


def test_the_deployment_sets_the_names_the_app_reads():
    root = Path(__file__).parents[2]
    template = (root / "infra/template.yaml").read_text()
    config = (root / "backend/app/config.py").read_text()
    for name in re.findall(r"^        ([A-Z_]{4,}): !(?:Ref|Sub|GetAtt)", template, re.M):
        assert f'"{name}"' in config, name


def test_approved_numbers_are_read_as_people_write_them():
    assert _phones("90000 00001, +91-9000000002,09000000003, 12345, +14155550100") == (
        "+919000000001", "+919000000002", "+919000000003",
    )  # fmt: skip


# A trial account --------------------------------------------------------------------------------------------------


@pytest.fixture
def trial(line, monkeypatch):
    monkeypatch.setattr(settings, "voice_trial", True)
    monkeypatch.setattr(api_voice, "TRIAL_PATIENCE_S", 0.3)
    return line


def test_a_trial_call_sends_only_what_a_trial_accepts(trial):
    voice.phone(silent())
    assert set(trial.dialled[0]) == {"To", "From", "Url", "StatusCallback"}


def test_a_slow_turn_on_a_trial_waits_on_the_line_and_is_handled_once(http, trial, monkeypatch):
    base = f"/api/voice/twilio/{voice.phone(silent())['id']}"
    provider(http, f"{base}/answer")
    handled, go, real = [], threading.Event(), engine.handle

    def slow(*args, **kwargs):
        handled.append(args)
        go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(engine, "handle", slow)
    held = provider(http, f"{base}/turn/1", SpeechResult="Wednesday evening")
    assert "One moment" in held.text and f"{base}/turn/1/wait/1</Redirect>" in held.text
    again = provider(http, f"{base}/turn/1/wait/1")
    assert "One moment" not in again.text and f"{base}/turn/1/wait/2</Redirect>" in again.text
    go.set()
    monkeypatch.setattr(api_voice, "TRIAL_PATIENCE_S", 5)
    ready = provider(http, f"{base}/turn/1/wait/2")
    assert "Wednesday" in ready.text and f"{base}/turn/2" in ready.text
    assert len(handled) == 1


def test_a_trial_call_that_stays_slow_ends_politely(http, trial):
    base = f"/api/voice/twilio/{voice.phone(silent())['id']}"
    provider(http, f"{base}/answer")
    last = provider(http, f"{base}/turn/1/wait/{voice.MAX_WAITS}")
    assert "<Hangup/>" in last.text and "in the chat" in last.text


def test_the_wait_must_be_signed_too(http, trial):
    base = f"/api/voice/twilio/{voice.phone(silent())['id']}"
    assert http.post(f"{base}/turn/1/wait/1", data={}).status_code == 403


@pytest.mark.parametrize(
    ("raw", "hours"),
    [("10-19", (10, 19)), ("0-24", (0, 24)), ("19-10", (10, 19)), ("", (10, 19)), ("9-25", (10, 19)), ("all", (10, 19))],
)  # fmt: skip
def test_calling_hours_fall_back_to_the_safe_ones(raw, hours):
    assert _hours(raw) == hours


def test_wider_hours_allow_a_late_call(line, monkeypatch):
    awb = silent()
    clock.frozen = MONDAY + timedelta(hours=12)
    assert voice.phone(awb) is None
    monkeypatch.setattr(settings, "voice_hours", (0, 24))
    assert voice.phone(awb)["status"] == "ringing"


def test_a_signed_get_is_answered_and_a_refused_request_is_noted_without_its_values(http, line):
    path = f"/api/voice/twilio/{voice.phone(silent())['id']}/answer"
    assert http.get(f"{path}?Called=%2B919000000001").status_code == 403
    seen = voice.status()["last_refused"]
    assert (seen["method"], seen["signature"], seen["fields"]) == ("GET", False, ["Called"])
    assert "9000000001" not in str(seen)
    good = {"X-Twilio-Signature": signature(f"{path}?CallSid=CA1", {})}
    assert "<Gather" in http.get(f"{path}?CallSid=CA1", headers=good).text


def test_a_request_for_a_call_that_does_not_exist_is_not_noted(http, line):
    http.post(f"/api/voice/twilio/{'0' * 32}/answer", data={"a": "b"})
    assert voice.status()["last_refused"] is None


def test_an_account_alone_rings_nobody(line, monkeypatch):
    awb = silent()
    monkeypatch.setattr(settings, "voice_live", False)
    assert voice.phone(awb) is None and not line.dialled
    assert voice.refusal(cases.get(awb)) == voice.cannot_test() == "Real calls are switched off"
    assert (voice.status()["connected"], voice.status()["live"]) == (True, False)


def test_a_trial_account_gets_no_exception_from_the_signature_check(http, trial):
    path = f"/api/voice/twilio/{voice.phone(silent())['id']}/answer"
    assert http.post(path, data={"CallSid": "CA1"}).status_code == 403
