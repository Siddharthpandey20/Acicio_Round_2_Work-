"""The model path, with Google's real SDK talking to a fake HTTP server.

These tests prove how the application handles a model's answers. They say nothing about how good
the model is: that is measured with a real key by scripts/live_llm_check.py.
"""

import json

import httpx2
import pytest

from app import cases, insight, llm, nlu, reader, version
from app.config import settings
from tests.test_review import ship

GOOD = {"intents": ["reattempt"], "language": "en", "date": "2026-12-16", "slot": "evening", "confidence": 0.9, "why": "Names a day", "opening": ""}  # fmt: skip


class FakeGemini:
    """Answers `generateContent` with whatever the test queued."""

    def __init__(self):
        self.answer, self.requests = GOOD, []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        a = self.answer
        if isinstance(a, Exception):
            raise a
        if isinstance(a, int):
            return httpx2.Response(a, json={"error": {"code": a, "message": "no", "status": "ERR"}})
        text = a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
        return httpx2.Response(
            200,
            json={
                "modelVersion": "gemini-exact-001",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}
                ],
                "usageMetadata": {
                    "promptTokenCount": 400,
                    "candidatesTokenCount": 30,
                    "totalTokenCount": 430,
                },
            },
        )

    def says(self, **changes):
        self.answer = {**GOOD, "date": "", "slot": "none", **changes}

    @property
    def sent(self) -> str:
        return self.requests[-1].content.decode()


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(llm.GeminiProvider, "transport", httpx2.MockTransport(fake))
    llm.set_provider(None)
    return fake


def last(replies):
    return replies[-1][-1] if replies[-1] else ""


def understood(n=1) -> dict:
    return [e for e in cases.timeline(f"DLVTEST{n:06d}") if e["type"] == "understood"][-1]["data"]


def test_valid_answer_is_used(talk, gemini):
    out = talk(1, "hump day once the sun is going down")[1]
    assert "Wednesday, 16 Dec, evening" in last(out)
    data = understood()
    assert (data["source"], data["model"]["status"], data["why"]) == ("llm", "ok", "Names a day")
    case = cases.get("DLVTEST000001")
    assert case["llm_calls"] == 1 and case["llm_cost_inr"] > 0
    assert llm.status()["verified"] and llm.status()["ok"] == 1


def test_request_uses_schema_header_key_and_no_private_words(talk, gemini):
    talk(1, "Asha Rao 9876543210 here, please come some other day")
    request, sent = gemini.requests[0], gemini.sent
    assert "Asha" not in sent and "Rao" not in sent and "98765" not in sent and "9000000001" not in sent
    assert int(request.headers["x-server-timeout"]) >= 10  # Google answers 400 to anything shorter
    assert request.headers["x-goog-api-key"] == "g-key" and "g-key" not in str(request.url)
    config = json.loads(sent)["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert (
        config["responseJsonSchema"]["properties"]["language"]["enum"]
        == llm.SCHEMA["properties"]["language"]["enum"]
    )
    assert request.url.path.startswith("/v1beta/models/")


@pytest.mark.parametrize(
    "answer,status",
    [
        ("Sure! The customer wants tomorrow.", "invalid"),
        ("", "invalid"),
        ({"intents": ["reattempt"], "language": "en"}, "invalid"),
        ({**GOOD, "intents": ["issue_refund"]}, "invalid"),
        ({**GOOD, "language": "fr"}, "invalid"),
        ({**GOOD, "confidence": 7}, "invalid"),
        ({**GOOD, "tms_result": "accepted"}, "invalid"),
        (httpx2.ReadTimeout("slow"), "timeout"),
        (httpx2.ConnectError("down"), "unavailable"),
        (429, "rate_limited"),
        (503, "unavailable"),
        (403, "refused_key"),
    ],
)
def test_every_failure_falls_back_to_rules_and_is_recorded(talk, mock, gemini, answer, status):
    gemini.answer = answer
    out = talk(1, "please deliver it tomorrow evening", "yes")[1]
    assert "Tuesday, 15 Dec, evening" in out[1][-1]
    assert ship(mock, 1)["next_attempt"] == {"date": "2026-12-15", "slot": "evening"}
    first = next(e for e in cases.timeline("DLVTEST000001") if e["type"] == "understood")["data"]
    assert (first["source"], first["model"]["status"]) == ("rules", status)
    assert llm.status()["last_error"] == status and not llm.status()["verified"]
    assert cases.get("DLVTEST000001")["llm_failed"] >= 1  # the reading, and the last look before the write


def test_provider_that_is_down_is_left_alone_for_a_while(talk, gemini):
    gemini.answer = 503
    talk(1, *["please come some other day my friend"] * 5)
    assert len(gemini.requests) == llm.PAUSE_AFTER and llm.status()["paused"]


def test_rate_limit_pauses_at_once(talk, gemini):
    gemini.answer = 429
    talk(1, "please come some other day my friend", "please come some other day my friend")
    assert len(gemini.requests) == 1


def test_model_yes_never_books(talk, mock, gemini):
    gemini.says(intents=["yes"], confidence=0.99)
    talk(1, "tomorrow evening", "hmm blah blah")
    assert ship(mock, 1)["next_attempt"] is None


def test_model_refusal_never_returns_a_parcel(talk, mock, gemini):
    gemini.says(intents=["refuse"], confidence=0.99)
    talk(1, "blah blah parcel thing", "blah blah parcel thing", "blah blah parcel thing")
    assert ship(mock, 1)["status"] == "NDR"


def test_model_doubt_stops_a_yes(talk, mock, gemini):
    talk(1, "tomorrow evening")
    gemini.says(intents=["hesitate"], confidence=0.9, why="Wants to ask at home first")
    cid = cases.get("DLVTEST000001")["conversation_id"]
    from app import engine

    replies = engine.handle("DLVTEST000001", "yes theek hai but maybe my flatmate decides")
    assert cid and ship(mock, 1)["next_attempt"] is None and replies


def test_invented_day_and_slot_are_dropped(talk, mock, gemini):
    gemini.answer = GOOD  # the customer named neither
    out = talk(1, "bring that thing over buddy")[1]
    assert "16 Dec, evening" not in last(out) and cases.get("DLVTEST000001")["pending"] is None


def test_refusal_against_negation_is_asked_not_assumed(talk, mock, gemini):
    gemini.says(intents=["wants"], confidence=0.95, why="Says do not send it back")
    out = talk(5, "I don't want it to go anywhere else")[1]
    assert "return it to the seller?" in last(out) or "return" in last(out)
    assert ship(mock, 5)["status"] == "NDR"


def test_model_stop_asks_for_the_word(talk, mock, gemini):
    gemini.says(intents=["opt_out"], confidence=0.9)
    out = talk(1, "enough of these pings buddy")[1]
    assert "STOP" in last(out) and not ship(mock, 1)["opted_out"]


@pytest.mark.parametrize("text", ["STOP", "yes", "Flat 4, Rose Villa, 411001", "👍"])
def test_model_is_not_asked_about_stop_short_answers_or_addresses(talk, gemini, text):
    talk(2 if "Flat" in text else 1, text)
    assert not gemini.requests


def test_opening_sentence_is_used_only_when_harmless(talk, gemini):
    gemini.answer = {**GOOD, "intents": ["wants"], "date": "", "slot": "none", "opening": "Sorry you had to wait at home for this."}  # fmt: skip
    out = talk(1, "I waited at home the whole day and nobody came")[1]
    assert last(out).startswith("Sorry you had to wait at home for this.")


@pytest.mark.parametrize(
    "text,language,ok",
    [
        ("Sorry you had to wait at home for this.", "en", True),
        ("Koi baat nahi, main samajhta hoon.", "hinglish", True),
        ("आपको इंतज़ार करना पड़ा, इसके लिए माफ़ी।", "hi", True),
        ("காத்திருந்ததற்கு மன்னிக்கவும்.", "ta", True),
        ("Your delivery is booked for tomorrow.", "en", False),
        ("We will refund you.", "en", False),
        ("I have cancelled it.", "en", False),
        ("Aapka parcel kal aayega.", "hinglish", False),
        ("आपका पैसा वापस मिलेगा।", "hi", False),
        ("Sorry about that.", "ta", False),
        ("மன்னிக்கவும்.", "en", False),
        ("Call me on 98765.", "en", False),
        ("Is that fine?", "en", False),
        ("Hello [WORD], sorry about that.", "en", False),
    ],
)
def test_opening_filter(text, language, ok):
    assert bool(reader.safe_opening(text, language)) is ok


def test_operator_conversations_are_not_sent_to_the_model(http, gemini, talk):
    talk(1)
    http.post("/api/ops/shipments/DLVTEST000001/takeover")
    cid = cases.get("DLVTEST000001")["conversation_id"]
    http.post(f"/api/chat/{cid}/messages", json={"text": "please come some other day my friend"})
    assert not gemini.requests


def test_live_check_script_runs(gemini, monkeypatch):
    """The script is only used once a key exists, so make sure it still fits the code."""
    import runpy
    from pathlib import Path

    monkeypatch.setattr("os.environ", dict(__import__("os").environ))
    path = Path(__file__).resolve().parents[2] / "scripts" / "live_llm_check.py"
    script = runpy.run_path(str(path), run_name="check")
    gemini.says(intents=["yes"], confidence=0.99)
    for case in script["CASES"]:
        _, rules, agreed, opinion, _ = script["run"](case)
        assert opinion is None or opinion.status == "ok"
        if case[1]:
            assert not (set(agreed.intents) & script["WRITES"]) - set(rules.intents)


def test_logs_never_hold_the_message(talk, gemini, caplog):
    gemini.answer = "not json: secret words"
    talk(1, "please come some other day my zebra")
    assert (
        "zebra" not in caplog.text and "secret words" not in caplog.text and "status=invalid" in caplog.text
    )


def test_no_key_means_no_provider(talk):
    talk(1, "please come some other day my friend")
    assert llm.status()["provider"] is None and not llm.status()["verified"]
    assert "model" not in understood()


def test_agreement_takes_the_model_slot_but_not_its_calendar():
    from datetime import date

    rules = nlu.understand("tomorrow after office", date(2026, 12, 14))
    rules.slot = None
    model = llm.Reading(**{**GOOD, "date": "2026-12-17"})
    out = reader.agree(rules, model, "tomorrow after office", date(2026, 12, 14), None)
    assert (out.date, out.slot, out.source) == ("2026-12-15", "evening", "both")


def test_a_canary_customer_never_reaches_the_model_or_the_logs(talk, gemini, mock, caplog, capfd):
    """Made-up private details, sent in four scripts and through a TMS failure, then searched for everywhere."""
    canary = ["Zubeida", "Quillfeather", "ज़ुबैदा", "ஜுபைதா", "9812345670", "zubeida@mail.example", "Falconhurst"]
    caplog.set_level(0)
    said = [
        "I am Zubeida Quillfeather, 9812345670, zubeida@mail.example. Some other day maybe",
        "मेरा नाम ज़ुबैदा है, नंबर 9812345670, किसी और दिन",
        "என் பெயர் ஜுபைதா, 9812345670, வேற நாள்",
        "77 Falconhurst Towers, near City Mall, 560038",
    ]
    talk(1, *said[:3])
    talk(2, said[3])
    mock.fail_after = 1.0
    talk(2, "yes")
    out = capfd.readouterr()
    sent = " ".join(r.content.decode() for r in gemini.requests)
    logs = " ".join([caplog.text, out.out, out.err])
    assert gemini.requests
    for word in canary:
        assert word not in sent and json.dumps(word)[1:-1] not in sent, word
        assert word not in logs, word


def test_a_decision_can_be_traced_without_personal_data(talk, gemini):
    """Which versions decided, how long the model took and what it cost. Never what the customer wrote."""
    talk(1, "Asha Rao 9876543210 here, hump day once the sun is going down")
    case = cases.get("DLVTEST000001")
    newest = insight.decisions(case, cases.timeline("DLVTEST000001"))[0]
    assert (newest["versions"]["agent"], newest["versions"]["rules"]) == (version.AGENT, version.RULES)
    model = newest["read"]["model"]
    assert (model["name"], model["tokens"], model["sure"]) == ("gemini-exact-001", [400, 30], 0.9)
    assert case["llm_tokens"] == [400, 30] and len(case["llm_ms"]) == 1
    assert "9876543210" not in str(newest) and "Asha" not in str(newest)
