"""Regressions for defects found by adversarial review. Each one either wrote something the
customer had not asked for, or lost something they had."""

import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from app import actions, cases, clock, engine, nlu, tms, worker
from app.nlu import understand

A = "DLVTEST{:06d}".format
MON = date(2026, 12, 14)
TUE, WED = "2026-12-15", "2026-12-16"


def ship(mock, n):
    return mock.shipments[f"DLVTEST{n:06d}"]


def case(n):
    return cases.get(f"DLVTEST{n:06d}")


# Returns cannot be undone ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "don't cancel", "no don't return it", "nahi wapas mat karo", "nahi wapas mat karo, mujhe chahiye", "I am not sure",
        "ok wait", "let me ask my wife, ok?", "are you sure? will I get a refund?", "मत वापस भेजो", "कैंसिल मत करो",
        "திருப்பி அனுப்ப வேண்டாம்", "yes?",
    ],
)  # fmt: skip
def test_rto_needs_a_plain_yes(talk, mock, text):
    talk(5, "return it", text)
    assert ship(mock, 5)["status"] == "NDR"


@pytest.mark.parametrize(
    "text", ["yes", "haan cancel kar do", "nahi chahiye, wapas le jao", "yes return it", "हाँ", "ஆமா"]
)
def test_rto_goes_through_when_meant(talk, mock, text):
    talk(5, "return it", text)
    assert ship(mock, 5)["status"] == "RTO_CONFIRMED"


@pytest.mark.parametrize(
    "text",
    [
        "please dont cancel my order", "order cancel mat karo", "I did not refuse it", "can I return it after delivery?",
        "main ghar wapas aa gaya hoon", "return policy kya hai", "I will return home tomorrow",
    ],
)  # fmt: skip
def test_not_a_refusal(text):
    assert not understand(text, MON).has("refuse")


# A booking needs one too ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["not sure", "is this confirmed?", "I will confirm later", "சரியில்லை", "ok wait", "no"]
)
def test_booking_needs_a_plain_yes(talk, mock, text):
    talk(1, "tomorrow evening", text)
    assert ship(mock, 1)["next_attempt"] is None


@pytest.mark.parametrize(
    "text",
    [
        "👍", "✅", "yea", "ya", "okk", "Yesss", "haanji", "alright", "sounds good", "looks good", "kar dijiye", "कर दीजिये",
        "हाँजी", "aamaam", "no problem", "no worries, go ahead", "yes tomorrow evening is fine", "yes please call me before coming",
    ],
)  # fmt: skip
def test_yes_variants_book(talk, mock, text):
    talk(1, "tomorrow evening", text)
    assert ship(mock, 1)["next_attempt"] == {"date": TUE, "slot": "evening"}


def test_late_yes_is_checked_again(talk, mock, monkeypatch):
    http_talk = talk(1, "today evening")
    monkeypatch.setattr(clock, "frozen", clock.utcnow() + timedelta(hours=11))
    out = engine.handle(case(1)["awb"], "yes")
    assert http_talk and ship(mock, 1)["next_attempt"] is None and "Tuesday" in out[0]["text"]
    engine.handle(case(1)["awb"], "yes")
    assert ship(mock, 1)["next_attempt"] == {"date": TUE, "slot": "evening"}


# Payment ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["no online nahi karna", "nahi, online nahi", "will the link be safe online?", "will I get a discount if I pay online?", "ஆன்லைன் வேண்டாம்"],
)  # fmt: skip
def test_prepaid_needs_a_plain_yes(talk, mock, text):
    talk(4, "pay online", text)
    assert ship(mock, 4)["payment_mode"] == "COD"


@pytest.mark.parametrize(
    "text",
    ["no I don't want to pay online, come tomorrow morning", "online nahi, cash hi dunga, kal subah aao"],
)
def test_declined_prepaid_is_not_added(talk, mock, text):
    talk(4, text, "yes")
    assert ship(mock, 4)["payment_mode"] == "COD"
    assert ship(mock, 4)["next_attempt"] == {"date": TUE, "slot": "morning"}


# STOP --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "yes stop", "ok stop", "i said stop", "STOP - wrong number", "hey stop", "stop bothering me", "leave me alone",
        "don't call or message me", "remove me from your list", "I don't want messages from you", "stop karo bhai",
        "messages nahi chahiye", "ये सब बंद करो", "மெசேஜ் அனுப்பாதீங்க", "மெசேஜ் வேண்டாம்", "stop calling me", "Stop.",
    ],
)  # fmt: skip
def test_opt_out_forms(text):
    assert understand(text, MON).intents == ["opt_out"]


@pytest.mark.parametrize(
    "text",
    [
        "mera message na mile to call karna", "why did you stop messaging me?", "near bus stop", "courier did not contact me",
        "I did not get your message", "the courier never contacted me", "stop the delivery", "he didn't stop", "I don't get any messages",
    ],
)  # fmt: skip
def test_opt_out_is_not_guessed(text):
    assert not understand(text, MON).has("opt_out")


def test_sandbox_customers_share_a_phone_but_not_an_opt_out(talk, mock):
    for n, ndr_id in ((1, "NDRSF4D98EBD"), (7, "NDRS58B56052")):
        mock.ndrs[f"DLVTEST{n:06d}"].update(ndr_id=ndr_id, customer={"name": "A", "phone": "9000000000"})
    talk(1, "STOP")
    assert talk(7)[1][0]
    for n in (5, 6):  # any other NDR: STOP covers every parcel of that phone number
        mock.ndrs[f"DLVTEST{n:06d}"].update(customer={"name": "A", "phone": "9111111111"})
    talk(5, "STOP")
    assert talk(6)[1][0] == []


def test_a_stop_under_one_key_does_not_silence_another_account(http, mock):
    """Every sandbox key is seeded with the same customers."""
    phone = {"name": "A", "phone": "9111111111"}
    for n in (5, 6):
        mock.ndrs[A(n)].update(customer=phone)
    first = http.post("/api/eval/conversations", json={"awb": A(5), "tms_api_key": "key-one"}).json()
    http.post(f"/api/eval/conversations/{first['conversation_id']}/messages", json={"text": "STOP"})
    assert http.post("/api/eval/conversations", json={"awb": A(6), "tms_api_key": "key-two"}).json()[
        "messages"
    ]


# Dates --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,day,slot",
    [
        ("main ghar pe nahi tha kal, aaj shaam ko bhej do", "2026-12-14", "evening"),
        ("tomorrow not possible, wednesday evening ok", WED, "evening"),
        ("I'm not home tomorrow, day after is fine", WED, None),
        ("kal subah nahi, shaam ko", TUE, "evening"),
        ("between 2 and 4 pm tomorrow", TUE, "afternoon"),
        ("tomorrow 11 to 1 pm", TUE, "morning"),
        ("I wasn't available today so come tomorrow evening", TUE, "evening"),
        ("any day except tomorrow", None, None),
        ("next monday", "2026-12-21", None),
        ("naalaikku varaatheenga, budhan kizhamai kaalaila", WED, "morning"),
        ("tmrw mrng", TUE, "morning"),
        ("tomorrow eve", TUE, "evening"),
        ("நாளை சாயந்திரம்", TUE, "evening"),
        ("not available tomorrow, come wednesday morning", WED, "morning"),
    ],
)
def test_when(text, day, slot):
    u = understand(text, MON)
    assert (u.date, u.slot) == (day, slot)


# Addresses -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["no landmark", "I don't have any landmark", "nothing nearby", "koi landmark nahi hai", "no", "nahi hai", "இல்லை"]
)  # fmt: skip
def test_no_landmark(talk, mock, text):
    talk(2, "Flat 302, Sai Residency, Baner Road, 411045", text, "yes")
    assert ship(mock, 2)["address"]["landmark"] == "" and ship(mock, 2)["address"]["pincode"] == "411045"


@pytest.mark.parametrize(
    "turns,line1,landmark",
    [
        (
            ["41, Baner Road, 411045", "landmark is wrong, its near Apollo Pharmacy"],
            "41, Baner Road",
            "Apollo Pharmacy",
        ),
        (
            ["14, Baner Road, 411045", "SBI ATM", "no the house number is 41"],
            "house number 41, Baner Road",
            "SBI ATM",
        ),
        (
            ["B-204, Green Park Society, 411045, near SBI bank, tomorrow evening"],
            "B-204, Green Park Society",
            "SBI bank",
        ),
        (
            ["41, Baner Road, 411045", "SBI ATM, and please come tomorrow morning"],
            "41, Baner Road",
            "SBI ATM",
        ),
        (
            ["house no 14", "2nd cross, Indiranagar", "560038", "no landmark"],
            "house no 14, 2nd cross, Indiranagar",
            "",
        ),
        (
            ["Flat 302, Sai Residency", "Baner Road", "411045", "no landmark"],
            "Flat 302, Sai Residency, Baner Road",
            "",
        ),
        (["41, Baner Road, 411045", "Ganesh temple"], "41, Baner Road", "Ganesh temple"),
    ],
)
def test_address_parts(talk, mock, turns, line1, landmark):
    talk(2, *turns, "yes")
    address = ship(mock, 2)["address"]
    assert (address["line1"], address["landmark"]) == (line1, landmark)


def test_city_follows_the_pincode(talk, mock):
    talk(2, "41, Indiranagar, 560038", "no landmark", "yes")
    assert ship(mock, 2)["address"]["city"] == "Bengaluru"


def test_bare_landmark_answers_the_opening_question(talk, mock):
    talk(3, "Ganesh temple", "yes")
    assert ship(mock, 3)["address"]["landmark"] == "Ganesh temple"


def test_follow_up_yes_keeps_context(talk):
    _, out = talk(2, "41, Baner Road, 411045", "no landmark", "yes", "yes")
    assert "Which day" in out[-1][0] or "day" in out[-1][0]


# Reliability -----------------------------------------------------------------------------------------


def respond_with(mock, script):
    """Run `script(request, normal_response)` in front of the mock TMS."""
    inner = mock.transport()
    tms.set_http_client(
        httpx.Client(
            transport=httpx.MockTransport(lambda req: script(req, lambda: inner.handle_request(req)))
        )
    )


def test_refused_retry_after_lost_response_does_not_double_book(talk, mock):
    seen = []

    def script(req, normal):
        if req.method == "POST" and "/reattempt" in req.url.path:
            seen.append(1)
            if len(seen) == 1:
                normal()
                return httpx.Response(500)
            if len(seen) == 2:
                return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "x"}})
        return normal()

    talk(1)
    respond_with(mock, script)
    engine.handle(case(1)["awb"], "tomorrow evening")
    engine.handle(case(1)["awb"], "yes")
    assert case(1)["booking"] == {"date": TUE, "slot": "evening"}
    engine.handle(case(1)["awb"], "wednesday morning")
    engine.handle(case(1)["awb"], "yes")
    assert len(ship(mock, 1)["reattempts"]) == 1


def test_crash_after_commit_is_finished_by_the_worker(talk, mock, monkeypatch):
    talk(1, "tomorrow evening")
    real = actions._accept
    monkeypatch.setattr(actions, "_accept", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        engine.handle(case(1)["awb"], "yes")
    monkeypatch.setattr(actions, "_accept", real)
    assert case(1)["state"] == cases.ACTION_PENDING
    engine.handle(case(1)["awb"], "cancel it")
    engine.handle(case(1)["awb"], "yes")
    assert ship(mock, 1)["status"] == "REATTEMPT_SCHEDULED" and case(1)["needs_human"]
    worker.tick()
    assert case(1)["booking"] and len(ship(mock, 1)["reattempts"]) == 1


def test_request_during_outage_reaches_a_person(talk, mock):
    talk(1, "tomorrow evening")
    respond_with(mock, lambda req, normal: httpx.Response(500))
    engine.handle(case(1)["awb"], "yes")
    engine.handle(case(1)["awb"], "actually cancel it")
    assert "unconfirmed" in case(1)["needs_human"]["reason"]


def test_quiet_halfway_goes_to_the_desk(talk, mock, monkeypatch):
    talk(1, "tomorrow evening")
    sent = case(1)["messages_out"]
    monkeypatch.setattr(clock, "frozen", clock.utcnow() + timedelta(hours=3))
    worker.tick()
    assert "quiet" in case(1)["needs_human"]["reason"] and case(1)["messages_out"] == sent
    engine.handle(case(1)["awb"], "yes")
    assert ship(mock, 1)["next_attempt"] and not case(1)["needs_human"]


def test_new_ndr_retires_old_unconfirmed_write(talk, mock):
    talk(1, "tomorrow evening")
    respond_with(mock, lambda req, normal: httpx.Response(500))
    engine.handle(case(1)["awb"], "yes")
    tms.set_http_client(httpx.Client(transport=mock.transport()))
    mock.ndrs[case(1)["awb"]]["ndr_id"] = "NDRTEST99999"
    talk(1, "wednesday morning", "yes")
    assert ship(mock, 1)["reattempts"] == [{"date": WED, "slot": "morning"}]
    assert not actions.open_actions(case(1)["awb"])


# Privacy ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,secrets",
    [
        ("I am Priya Sharma and I stay in Laxmi Residency", ["Priya", "Sharma", "Laxmi", "Residency"]),
        ("give it to Suresh uncle in Rose Villa", ["Suresh", "Rose", "Villa"]),
        ("main Koramangala mein rehti hoon", ["Koramangala"]),
        ("number is nine eight seven six", ["nine", "eight", "seven", "six"]),
        ("मेरा नाम आशा राव है", ["आशा", "राव"]),
    ],
)
def test_llm_only_sees_everyday_words(text, secrets):
    safe = nlu.for_llm(text)
    assert not any(s in safe for s in secrets) and "[WORD]" in safe


# Third review: buttons of the customer chat and takeovers ---------------------------------------------


def _button(name: str) -> dict:
    chat = (Path(__file__).parents[2] / "frontend/src/pages/Chat.tsx").read_text(encoding="utf-8")
    found = re.findall(rf"^  (en|hi|hinglish|ta): \{{.*?\b{name}: '([^']+)'", chat, re.M)
    assert len(found) == 4
    return dict(found)


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
def test_keep_button_never_returns_the_parcel(talk, mock, lang):
    talk(
        1,
        {"en": "I don't want it", "hi": "मुझे नहीं चाहिए", "hinglish": "nahi chahiye", "ta": "எனக்கு வேண்டாம்"}[
            lang
        ],
    )
    assert (cases.get(A(1))["pending"] or {}).get("rto")
    engine.handle(A(1), _button("keep")[lang])
    assert ship(mock, 1)["status"] == "NDR" and not (cases.get(A(1))["pending"] or {}).get("rto")


@pytest.mark.parametrize("text", ["இல்லை, வேண்டாம்", "No, I don't want it", "nahi, mat karo cancel"])
def test_no_dont_is_not_a_yes_to_a_return(talk, mock, text):
    talk(1, "I don't want it")
    engine.handle(A(1), text)
    assert ship(mock, 1)["status"] == "NDR"
    engine.handle(A(1), "yes")
    assert ship(mock, 1)["status"] == "RTO_CONFIRMED"


def test_stop_during_a_takeover_frees_the_conversation(talk, mock):
    talk(1, "hello")
    engine.take_over(A(1), "Asha")
    engine.handle(A(1), "STOP")
    assert cases.get(A(1))["takeover"] is None
    with pytest.raises(engine.NotAllowed):
        engine.take_over(A(1), "Asha")


def test_repeated_no_dont_goes_to_a_person(talk, mock):
    talk(1, "I don't want it")
    engine.handle(A(1), "இல்லை, வேண்டாம்")
    engine.handle(A(1), "இல்லை, வேண்டாம்")
    assert cases.get(A(1))["needs_human"] and ship(mock, 1)["status"] == "NDR"
