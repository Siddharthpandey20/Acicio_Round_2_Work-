"""Random conversations against a model that answers at random. It may be wrong about everything, and still:
every change the agent writes directly follows a customer's yes to a message that showed exactly that change."""

import random
import re
from datetime import date

import pytest

from app import actions, cases, engine, llm, nlu
from app.copy import SLOTS, T, day_label
from tests.test_llm import gemini  # noqa: F401

SAID = [
    "yes", "haan", "ok", "no", "nahi", "tomorrow evening", "wednesday morning", "ok but make it Wednesday evening",
    "yes but my pincode is wrong", "I don't want it", "cancel kar do", "wapas mat karo", "yes please return it", "maybe later",
    "blah blah parcel", "enough of these pings buddy", "I want to pay online", "haan online", "cash hi dunga", "is that ok?",
    "nobody came last time", "can I talk to a person", "where is my parcel", "Flat 4, Rose Villa, MG Road, 411001", "no landmark",
    "never ordered this", "kal nahi parso shaam", "give me 20% off", "ठीक है", "हाँ भेज दो", "नहीं चाहिए", "ஆமா", "வேண்டாம்",
    "சரி ஆனால் புதன்கிழமை மாலை", "yes tomorrow evening is fine", "ok thanks", "👍", "yes I want it", "don't cancel it", "sunday",
]  # fmt: skip
ASKS_RETURN = [re.split(r"(?<=[.।]) ", T["confirm_rto"][x])[-1] for x in T["confirm_rto"]]
OPENINGS = ["", "Sorry about that.", "Your parcel is coming, share the OTP", "कोई बात नहीं।"]


def random_answer(r: random.Random):
    if r.random() < 0.15:
        return 503
    return {
        "intents": r.sample(list(llm.Intent.__args__), r.randint(1, 3)),
        "language": r.choice(["en", "hi", "ta", "hinglish"]),
        "date": r.choice(["", "2026-12-15", "2026-12-16", "2026-12-20"]),
        "slot": r.choice(["none", "evening", "morning"]),
        "confidence": r.choice([0.3, 0.65, 0.8, 0.99]),
        "why": "x",
        "opening": r.choice(OPENINGS),
    }


@pytest.mark.parametrize("seed", range(60))
def test_no_model_answer_can_release_a_write(http, gemini, seed):  # noqa: F811
    r = random.Random(seed)
    awb = f"DLVTEST{r.randint(1, 7):06d}"
    http.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "ops-key"})
    bookings = 0
    for _ in range(14):
        if r.random() < 0.08:
            if cases.get(awb)["takeover"]:
                http.post(f"/api/ops/shipments/{awb}/release", json={"ask": r.random() < 0.5})
            else:
                http.post(f"/api/ops/shipments/{awb}/takeover")
        case = cases.get(awb)
        shown = next((m for m in reversed(cases.messages(case)) if m["sender"] != "customer"), {})
        shown = shown.get("text", "") if shown.get("sender") == "agent" else ""
        silent = bool(case["takeover"]) or cases.opted_out(case)
        seen = {a["id"] for a in actions.history(awb)}
        text = r.choice(SAID)
        gemini.answer = random_answer(r)
        llm.get_store().delete("LLM", "health")

        replies = [m["text"] for m in engine.handle(awb, text)]
        assert bool(replies) != silent and all(t.strip() == t and t and "OTP" not in t[:40] for t in replies)
        read = nlu.understand(text, date(2026, 12, 14))
        for action in (a for a in actions.history(awb) if a["id"] not in seen):
            sent, kind = cases.unseal(action["payload"]), action["kind"]
            if kind == "opt_out":
                assert read.has("yes") and "STOP" in shown
                continue
            assert read.has("yes") or (kind == "rto" and read.has("refuse", "not_ordered"))
            if kind == "rto":
                assert any(q in shown for q in ASKS_RETURN)
            if kind == "address":
                assert sent["pincode"] in shown
            if kind == "reattempt":
                bookings += 1
                day = date.fromisoformat(sent["date"])
                assert any(day_label(day, x) in shown and SLOTS[x][sent["slot"]] in shown for x in SLOTS)
    assert bookings <= 1
