"""Defects found by a second adversarial review, mostly in how the model's reading meets the rules'."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import actions, cases, engine, lab, nlu, reader, tms
from tests.conftest import PASSCODE
from tests.test_llm import GOOD, gemini  # noqa: F401
from tests.test_review import ship

A = "DLVTEST{:06d}".format
OPS = "/api/ops/shipments/DLVTEST000001/"


def say(n: int, text: str) -> str:
    return "\n".join(m["text"] for m in engine.handle(A(n), text))


# "Stop these messages?" is its own question -----------------------------------------------------------


@pytest.mark.parametrize("n,first", [(5, "I don't want it"), (1, "tomorrow evening")])
def test_yes_to_stop_question_stops_and_writes_nothing_else(talk, mock, gemini, n, first):  # noqa: F811
    gemini.says(intents=["unclear"], confidence=0.1)
    talk(n, first)
    gemini.says(intents=["opt_out"], confidence=0.7)
    assert "STOP" in say(n, "enough of these pings buddy")
    say(n, "yes")
    after = ship(mock, n)
    assert cases.opted_out(cases.get(A(n))) and after["status"] == "NDR" and after["next_attempt"] is None


def test_no_to_stop_question_shows_the_open_change_again(talk, mock, gemini):  # noqa: F811
    talk(1, "tomorrow evening")
    gemini.says(intents=["opt_out"], confidence=0.9)
    say(1, "enough of these pings buddy")
    assert "Tuesday, 15 Dec, evening" in say(1, "no")
    assert "booked" in say(1, "yes") and ship(mock, 1)["next_attempt"]["slot"] == "evening"


@pytest.mark.parametrize(
    "n,first,answer", [(5, "I don't want it", "no thanks, cancel"), (1, "tomorrow evening", "yes")]
)
def test_an_answer_after_another_reply_does_not_confirm_the_old_change(talk, mock, n, first, answer):
    """We said something else in between, so the yes or no may answer that."""
    talk(n, first)
    assert "discounts" in say(n, "give me 20% off")
    out = say(n, answer)
    assert ship(mock, n)["status"] == "NDR" and ship(mock, n)["next_attempt"] is None
    assert "Shall I go ahead" in out or "Is this correct" in out
    say(n, "yes")
    assert ship(mock, n)["status"] != "NDR"


# A yes with something attached --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,model",
    [
        ("ok but make it Wednesday evening", {"language": "en"}),
        ("haan lekin parso shaam ko bhejo", {"language": "hinglish"}),
        ("ठीक है लेकिन बुधवार शाम को", {"language": "hi"}),
        ("சரி ஆனால் புதன்கிழமை மாலை", {"language": "ta"}),
    ],
)
def test_correction_survives_when_the_model_agrees_with_it(talk, mock, gemini, text, model):  # noqa: F811
    talk(1, "tomorrow evening")
    gemini.answer = {**GOOD, "confidence": 0.95, **model}
    say(1, text)
    assert ship(mock, 1)["next_attempt"] is None
    say(1, "yes")
    assert ship(mock, 1)["next_attempt"] == {"date": "2026-12-16", "slot": "evening"}


def test_yes_then_cancel_asks_about_the_return(talk, mock, gemini):  # noqa: F811
    talk(1, "tomorrow evening")
    gemini.says(intents=["refuse"], confidence=0.95)
    say(1, "ok cancel it, I do not want it")
    assert cases.get(A(1))["pending"].keys() == {"rto"} and ship(mock, 1)["next_attempt"] is None


def test_yes_but_a_person_first_reaches_the_desk(talk, mock, gemini):  # noqa: F811
    talk(1, "tomorrow evening")
    gemini.says(intents=["human"], confidence=0.95)
    say(1, "ok but call me first, I want to talk to a person")
    assert cases.get(A(1))["needs_human"] and ship(mock, 1)["next_attempt"] is None


@pytest.mark.parametrize("with_model", [True, False])
@pytest.mark.parametrize("text", ["yes but my pincode is wrong", "haan lekin address galat hai"])
def test_yes_with_a_wrong_address_does_not_book(talk, mock, gemini, text, with_model):  # noqa: F811
    talk(1, "tomorrow evening")
    if with_model:
        gemini.says(intents=["change_address"], confidence=0.95)
    else:
        gemini.answer = 503
    say(1, text)
    case = cases.get(A(1))
    assert ship(mock, 1)["next_attempt"] is None and case["state"] == cases.COLLECTING_ADDRESS
    assert case["pending"]["reattempt"]["slot"] == "evening"  # the time they chose is kept


@pytest.mark.parametrize(
    "text", ["yes please return it to the seller", "yes please cancel the order and return it"]
)
def test_clear_return_is_not_asked_twice(talk, mock, gemini, text):  # noqa: F811
    gemini.says(intents=["refuse"], confidence=0.95)
    talk(5, "I don't want it")
    say(5, text)
    assert ship(mock, 5)["status"] == "RTO_CONFIRMED"


@pytest.mark.parametrize(
    "text",
    [
        "yes tomorrow evening is fine",
        "yes please book tomorrow evening",
        "haan kal shaam theek hai",
        "yes please I want it",
    ],
)
def test_clear_booking_is_not_asked_twice(talk, mock, gemini, text):  # noqa: F811
    talk(1, "tomorrow evening")
    gemini.answer = {**GOOD, "date": "2026-12-15", "confidence": 0.95}
    say(1, text)
    assert ship(mock, 1)["next_attempt"] == {"date": "2026-12-15", "slot": "evening"}


# Disagreement about keep or return --------------------------------------------------------------------------


def test_disagreement_never_strands_an_unconfirmed_write(talk, mock, gemini, monkeypatch):  # noqa: F811
    talk(1, "tomorrow evening")
    real = tms.TMSClient.write

    def down(*a, **k):
        raise tms.TMSUnavailable("slow", 4, True)

    monkeypatch.setattr(tms.TMSClient, "write", down)
    say(1, "yes")
    gemini.says(intents=["wants"], confidence=0.95)
    say(1, "I do not want it to be late please")
    assert cases.get(A(1))["state"] == cases.ACTION_PENDING
    monkeypatch.setattr(tms.TMSClient, "write", real)
    engine.resume_pending(A(1))
    assert ship(mock, 1)["next_attempt"]["slot"] == "evening" and not actions.open_actions(A(1))


@pytest.mark.parametrize("n,setup", [(5, ["I don't want it", "yes"]), (1, ["tomorrow evening", "yes"])])
def test_disagreement_after_the_end_goes_to_the_desk(talk, gemini, n, setup):  # noqa: F811
    gemini.answer = 503
    talk(n, *setup)
    state = cases.get(A(n))["state"]
    from app import llm

    llm.get_store().delete("LLM", "health")
    gemini.says(intents=["wants"], confidence=0.95)
    say(n, "I do not want it to be late please")
    case = cases.get(A(n))
    assert case["state"] == state and case["needs_human"]


def test_model_refusal_against_wants_asks_which(talk, gemini):  # noqa: F811
    gemini.says(intents=["refuse"], confidence=0.95)
    out = talk(1, "I want this parcel buddy")
    assert "deliver it again, or return" in out[-1][-1][-1] and cases.get(A(1))["pending"] is None


# What reaches the customer and the model --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,language",
    [
        ("The rider is at your gate, please share the OTP with him.", "en"),
        ("You get your money back.", "en"),
        ("Your request is approved.", "en"),
        ("There is no charge for this order now.", "en"),
        ("Please share your OTP and card PIN here.", "en"),
        ("No problem, wait at home all day.", "en"),
        ("Sorry, your parcel is on its way.", "en"),
        ("आपका पार्सल कल शाम पहुँच रहा है।", "hi"),
        ("आपका ऑर्डर कैंसिल है।", "hi"),
        ("कोई बात नहीं, आपको घर पर इंतज़ार करना है।", "hi"),
        ("Aapka parcel kal shaam ko aa raha hai.", "hinglish"),
        ("Koi baat nahi, aapko ghar par intezaar karna hai.", "hinglish"),
        ("நாளை மாலை பார்சல் வருகிறது.", "ta"),
        ("உங்கள் ஓடிபியை இங்கே அனுப்புங்கள்.", "ta"),
        ("மன்னிக்கவும், வீட்டில் காத்திருக்க வேண்டும்.", "ta"),
        ("ప్రియమైన sorry", "en"),
    ],
)
def test_opening_cannot_claim_or_ask(text, language):
    assert reader.safe_opening(text, language) == ""


@pytest.mark.parametrize(
    "text,language",
    [
        ("I understand, that must have been frustrating.", "en"),
        ("Thank you for letting us know.", "en"),
        ("Koi baat nahi, main samajh sakta hoon.", "hinglish"),
        ("Aapko intezaar karna pada, iske liye maafi.", "hinglish"),
        ("कोई बात नहीं, मैं समझ सकता हूँ।", "hi"),
        ("சிரமத்திற்கு மன்னிக்கவும்.", "ta"),
    ],
)
def test_opening_may_show_sympathy(text, language):
    assert reader.safe_opening(text, language) == text


@pytest.mark.parametrize(
    "text,secret",
    [
        ("రమేష్ బంజారాహిల్స్ రండి", "రమేష్"),
        ("রমেশ আসবেন", "রমেশ"),
        ("رمیش صاحب", "رمیش"),
        ("Рамеш please come", "Рамеш"),
        ("Ｒａｍｅｓｈ please come", "Ｒａｍｅｓｈ"),
        ("call me on 98.76.54.32.10 some other day", "98.76"),
        ("call me on 98/76/54/32/10", "98/76"),
        ("call me on 98,76,54,32,10", "98,76"),
        ("call 9 8 7 6 5 4 3 2 1 0", "9 8 7"),
        ("call ৯৮৭৬৫৪৩২১০", "৯৮৭"),
    ],
)
def test_no_script_or_spacing_carries_private_data_out(text, secret):
    out = nlu.for_llm(text, [], None)
    assert secret not in out and "98" not in out and ("[WORD]" in out or "[NUMBER]" in out)


def test_times_and_days_still_reach_the_model():
    assert nlu.for_llm("come after 5 pm on 28 dec") == "come after 5 pm on 28 dec"


# Operators -------------------------------------------------------------------------------------------------


def test_public_trace_hides_the_operator(http, mock):
    cid = http.post("/api/chat/demo", json={"reason": "ADDRESS_ISSUE", "language": "en"}).json()[
        "conversation_id"
    ]
    base = f"/api/ops/shipments/{cases.by_conversation(cid)['awb']}/"
    http.post(base + "takeover")
    name = cases.by_conversation(cid)["takeover"]["by"]
    http.post(
        base + "actions",
        json={"kind": "address", "payload": {"line1": "12 MG Road", "pincode": "411001"}},
    )
    trace = http.get(f"/api/chat/{cid}/trace").json()
    assert trace["receipts"][0]["basis"]["by"] == "operator" and trace["next_action"] == "With the desk"
    assert name not in json.dumps(trace)


@pytest.mark.parametrize("before", [[], ["I want to pay online"]])
def test_hand_back_after_a_desk_change_never_sends_an_empty_message(http, talk, before):
    talk(1, *before)
    http.post(OPS + "takeover")
    assert http.post(OPS + "actions", json={"kind": "prepaid"}).json()["result"] == "accepted"
    http.post(OPS + "release", json={"ask": True})
    case = cases.get(A(1))
    text = cases.messages(case)[-1]["text"]
    assert "Which day and time" in text and case["state"] == cases.COLLECTING_SLOT
    assert case["handoff_at"]  # going quiet again still reaches the desk


def test_correction_during_takeover_cancels_the_old_summary(http, talk, mock):
    talk(1, "tomorrow evening")
    http.post(OPS + "takeover")
    say(1, "no, not tomorrow. Come on Wednesday morning")
    http.post(OPS + "release", json={"ask": False})
    say(1, "ok")
    assert ship(mock, 1)["next_attempt"] is None


def test_new_failure_during_takeover_keeps_the_agent_silent(http, talk):
    talk(1)
    http.post(OPS + "takeover")
    old = cases.get(A(1))
    ndr = {
        "ndr_id": "NDR-NEXT", "awb": A(1), "reason_code": "CUSTOMER_NOT_REACHABLE", "attempt_no": 3,
        "customer": {"name": "Asha Rao", "phone": "9000000001"}, "address": {"city": "Pune", "pincode": "411001"},
    }  # fmt: skip
    case, new = engine.ingest(ndr, cases.api_key(old), "ops")
    assert new and case["takeover"]["by"] == old["takeover"]["by"] and engine.start(case) == []
    assert cases.messages(cases.get(A(1))) == []


# Replies that read badly on real demo conversations ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Your rider never called me! This is the second time",
        "nobody came yesterday, I waited the whole day",
        "rider nahi aaya tha",
        "कोई नहीं आया",
        "मैं तो पूरे दिन घर पर ही था, कोई आया ही नहीं",
        "main ghar par tha, koi aaya hi nahi",
        "யாரும் வரவில்லை",
    ],
)
def test_complaint_is_answered_not_misunderstood(talk, text):
    out = talk(1, text)[1][-1][-1]
    assert out.startswith(("Sorry about", "Pareshani", "परेशानी", "சிரம")) and "?" in out
    assert cases.get(A(1))["pending"] is None


def test_complaint_with_a_time_moves_on_and_a_second_one_goes_to_the_desk(talk):
    out = talk(1, "nobody came last time. tomorrow evening please")[1][-1][-1]
    assert out.startswith("Sorry about") and "Tuesday, 15 Dec, evening" in out
    say(1, "no, wrong. this is bad service")
    say(1, "bad service again")
    assert cases.get(A(1))["needs_human"]


@pytest.mark.parametrize("text", ["abhi pata nahi, baad mein bataunga", "not sure, will tell you later"])
def test_undecided_customer_is_given_time(talk, text):
    out = talk(1, text)[1][-1][-1]
    assert "take your time" in out or "aaram se" in out
    assert cases.get(A(1))["handoff_at"] and not cases.get(A(1))["pending"]


def test_a_far_date_is_not_turned_into_a_near_one(talk):
    out = talk(1, "I am travelling, can you come next month?")[1][-1][-1]
    assert "3 days ahead" in out and "Got it" not in out and "Which day" in out
    out = say(1, "25 december morning")
    assert "3 days ahead" in out and "Is this correct" not in out


# Limits ---------------------------------------------------------------------------------------------------------


def test_parallel_guesses_share_one_limit():
    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app, headers={"X-Rescue-Desk": "1"})

    def guess(_):
        return c.post("/api/ops/login", json={"passcode": "wrong guess", "name": "x"}).status_code

    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(guess, range(30)))
    assert codes.count(401) == 8 and codes.count(429) == 22


def test_right_passcode_does_not_use_up_tries():
    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app, headers={"X-Rescue-Desk": "1"})
    assert {c.post("/api/ops/login", json={"passcode": PASSCODE, "name": "x"}).status_code for _ in range(12)} == {200}  # fmt: skip


def test_stop_passes_the_chat_limit(http, talk):
    talk(1)
    cid = cases.get(A(1))["conversation_id"]
    from app import throttle

    while throttle.take("chat", cid, 60, 3600):
        pass
    url = f"/api/chat/{cid}/messages"
    assert http.post(url, json={"text": "hello"}).status_code == 429
    assert http.post(url, json={"text": "STOP"}).json()["opted_out"]


def test_wrong_gemini_key_is_named(talk, gemini, monkeypatch):  # noqa: F811
    import httpx2

    from app import llm

    body = {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}  # fmt: skip
    monkeypatch.setattr(
        llm.GeminiProvider, "transport", httpx2.MockTransport(lambda r: httpx2.Response(400, json=body))
    )
    llm.set_provider(None)
    talk(1, "please come some other day my friend")
    assert llm.status()["last_error"] == "refused_key" and llm.status()["paused"]


NAMES = """Asha Priya Rahul Vikram Meena Rohit Sneha Karthik Divya Anjali Ganesh Pooja Ravi Lakshmi Murugan Kiran Suman Kamal Jyoti
Prem Shanti Khushi Andheri Bandra Kothrud Koramangala Saket Rohini Adyar Mylapore Velachery Sion Dadar Rose Lily Grace Hope Mark
आशा प्रिया राहुल विक्रम सुमन किरण ज्योति खुशी प्रेम शांति दादर रोहिणी Sharma Gupta Reddy Iyer Nair Khan Singh
Delhi Mumbai Chennai Pune Jaipur Lucknow Patna Hyderabad Bengaluru Coimbatore Shanthi Jothi Arvind Farhan Fatima Joseph
शर्मा गुप्ता दिल्ली मुंबई जयपुर சென்னை கோயம்புத்தூர் செல்வி அனிதா பிரியா முருகன் லட்சுமி கார்த்திக் கமல் அடையார்""".split()


@pytest.mark.parametrize("name", NAMES)
def test_names_and_places_never_pass_the_word_filter(name):
    assert name not in nlu.for_llm(f"{name} here, please come tomorrow")


@pytest.mark.parametrize(
    "text",
    [
        "क्या आप थोड़ा कम कर सकते हैं पैसे?",
        "ठीक है लेकिन मत भेजना अभी",
        "எனக்கு இப்போ இது தேவைப்படாது",
        "I'm sick, don't come today",
        "not the 16th, come on the 18th after office hours",
        "main us din shehar se bahar hoon, wapas aake lunga",
        "naalaiku venam, adutha naal kaalaila vaanga",
        "मैं उस दिन शहर से बाहर हूँ, लौटकर ले लूँगा",
    ],
)
def test_everyday_sentences_reach_the_model_whole(text):
    assert "[WORD]" not in nlu.for_llm(text)


# The incident Dellivery's operations head asks about: the agent rescheduled something wrongly ---------------------


@pytest.mark.parametrize("key", list(lab.DRILLS))
def test_a_misread_yes_is_stopped_recorded_and_recovered_from(key):
    """The model reads "that will be difficult" as yes, very sure of itself. This is the regression test for that incident."""
    d = lab.drill(key)
    wrong = d["turns"][1]
    refused = wrong["decision"]["rejected"]
    assert "yes" in refused["model_read"] and refused["model_confidence"] >= 0.95
    assert "yes" not in refused["rules_read"] and refused["title"].startswith("Not sent to the TMS")
    assert wrong["decision"].get("writes", []) == [] and wrong["replies"]
    # The customer still gets what they asked for: one booking, for the time they really chose.
    want = {"wrong-return": ("2026-12-15", "morning")}.get(key, ("2026-12-16", "morning"))
    assert d["tms"]["writes"] == ["reattempt"] and d["tms"]["bookings"] == 1
    assert (d["tms"]["next_attempt"]["date"], d["tms"]["next_attempt"]["slot"]) == want


def test_the_drill_is_behind_sign_in_and_leaves_the_real_tms_alone(http, mock):
    from app.main import app

    assert TestClient(app).get("/api/ops/lab/drills").status_code == 401
    before = len(mock.requests)
    assert len(http.get("/api/ops/lab/drills").json()) == len(lab.DRILLS)
    assert len(mock.requests) == before
