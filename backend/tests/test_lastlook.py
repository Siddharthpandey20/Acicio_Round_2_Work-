"""The last look: before a change is sent, it is compared with everything the customer wrote."""

import json
import re

import pytest

from app import cases, llm, nlu
from app.config import settings
from tests.conftest import NDRS

A = "DLVTEST{:06d}".format


UNSURE = {"intents": ["unclear"], "language": "en", "date": "", "slot": "none", "confidence": 0.0, "why": "", "opening": ""}  # fmt: skip


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")


class Gemini:
    """Reads nothing itself, so the rules do. On the last look it answers with `verdict`."""

    name, model = "fake", "fake-1"

    def __init__(self, verdict="same", confidence=1.0, fails=False):
        self.verdict, self.confidence, self.fails, self.looked = verdict, confidence, fails, []

    def complete(self, system, user, schema):
        if "verdict" not in schema["properties"]:
            return json.dumps(UNSURE), llm.Usage(100, 10)
        self.looked.append(user)
        if self.fails:
            raise llm.ProviderError("timeout")
        opinion = {
            "wish": "Wednesday evening",
            "date": "",
            "slot": "none",
            "verdict": self.verdict,
            "confidence": self.confidence,
        }
        return json.dumps(opinion), llm.Usage(100, 10)


def titles(cid, kind="last_look"):
    return [e["title"] for e in cases.timeline(cases.by_conversation(cid)["awb"]) if e["type"] == kind]


def booked(cid):
    return cases.by_conversation(cid)["booking"]


# The model -----------------------------------------------------------------------------------------------------


def test_an_objection_holds_the_change_and_has_the_customer_asked_once_more(talk):
    llm.set_provider(model := Gemini("different"))
    cid, out = talk(1, "tomorrow evening", "yes")
    assert booked(cid) is None and "Is this correct?" in out[-1][-1]
    assert titles(cid) == ["Held back: the conversation may say something else. Asked once more"]
    assert len(model.looked) == 1


def test_it_objects_once_and_the_second_yes_counts(talk, http):
    llm.set_provider(model := Gemini("different"))
    cid, _ = talk(1, "tomorrow evening", "yes")
    http.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes, tomorrow evening"})
    http.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    assert booked(cid)["slot"] == "evening" and len(model.looked) == 1


@pytest.mark.parametrize("model", [Gemini("same"), Gemini("different", 0.5), Gemini(fails=True)])
def test_agreement_doubt_and_silence_do_not_hold_anything_back(talk, model):
    llm.set_provider(model)
    cid, _ = talk(1, "tomorrow evening", "yes")
    assert booked(cid)["slot"] == "evening"


def test_without_a_model_the_yes_counts_as_before(talk, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    cid, _ = talk(1, "tomorrow evening", "yes")
    assert booked(cid)["slot"] == "evening" and titles(cid) == []


def test_the_model_sees_the_change_but_no_address_name_or_number(talk):
    llm.set_provider(model := Gemini())
    first = next(n for n in NDRS if n["reason_code"] == "ADDRESS_ISSUE")
    talk(
        int(first["awb"][-6:]),
        "Flat 21, Rose Villa, MG Road, near Shiv temple, 560001, call 98765 43210",
        "tomorrow evening",
        "yes",
    )
    sent = "\n".join(model.looked)
    assert "Save the corrected address" in sent and "evening" in sent
    assert not re.search(r"Rose|Villa|MG Road|Shiv|560001|98765|43210", sent)
    assert first["customer"]["name"].split()[0] not in sent


# The numbers of an address, in our own process ------------------------------------------------------------------


def chat(*lines):
    from app.lastlook import note

    case = {}
    for text in lines:
        note(case, text, nlu.understand(text, cases.now_ist().date(), "address"), "address", "[ADDRESS]")
    return cases.unseal(case["chat"])["lines"]


@pytest.mark.parametrize(
    ("said", "address", "missing"),
    [
        (["Flat 21, Rose Street, 560001"], ("Flat 21, Rose Street", "560001"), []),
        (["Flat 21, 3rd cross, Rose Street, 560001"], ("Flat 21, Rose Street", "560001"), []),  # an ordinal
        (["Flat 21, Rose Street, 560001"], ("Flat 12, Rose Street", "560001"), ["21"]),
        (["Flat 21, Rose Street, 560001", "sorry pincode 560002"], ("Flat 21, Rose Street", "560001"), ["560002"]),
        (["Flat 21, Rose Street, 560001", "not 21, 12"], ("Flat 12, Rose Street", "560001"), []),
        (["8/2 Mint Street, 600001"], ("8/2 Mint Street", "600001"), []),
        (["8/2 Mint Street, 600001"], ("8, Mint Street", "600001"), ["8/2"]),
        (["B-14, Main Road, 110016", "sorry B-41 not B-14"], ("B-14, Main Road", "110016"), ["41"]),
        (["B-14, Main Road, 110016", "sorry B-41 not B-14"], ("B-41, Main Road", "110016"), []),
        (["now at C-204 Green Valley", "sector 62 noida 201309", "no landmark"], ("sector 62 noida", "201309"), ["204"]),
        (["flat B-203, AB Road", "pin 452001... nahi sorry 452010"], ("flat B-203, AB Road", "452001"), ["452010"]),
        (["B-214 नहीं है भाई, B-241 है, सेक्टर 22, 201301"], ("B-241, सेक्टर 22", "201301"), []),
        (["मकान 7 की जगह 77, गली 3, 800016"], ("मकान 77, गली 3", "800016"), []),
    ],
)  # fmt: skip
def test_the_address_ledger(said, address, missing):
    from app.lastlook import missing_numbers

    line1, pincode = address
    assert missing_numbers(chat(*said), {"line1": line1, "landmark": "", "pincode": pincode}) == missing


def test_the_notes_for_the_last_look_are_stored_encrypted(talk):
    cid, _ = talk(3, "Flat 21, Rose Street, near Shiv temple, 560001")
    assert "Rose" not in json.dumps(cases.by_conversation(cid), ensure_ascii=False)
