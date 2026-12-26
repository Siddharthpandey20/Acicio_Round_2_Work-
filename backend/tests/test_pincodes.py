"""The pincode bonus: every answer the TMS can give, in the conversation and on the desk."""

import pytest

from app import cases

A2 = "DLVTEST000002"
ADDRESS = "14/3, Park Street, near City Mall, "


def checked() -> list[dict]:
    return [e for e in cases.timeline(A2) if e["type"] == "address_checked"]


def writes(mock) -> list:
    return [r for r in mock.requests if r[0] == "POST" and "/shipments/" in r[1]]


def asked(mock) -> int:
    return sum("/pincodes/" in r[1] for r in mock.requests)


def test_serviceable_is_checked_before_the_customer_is_asked(talk, mock):
    _, out = talk(2, ADDRESS + "560038")
    assert "560038" in out[-1][0] and checked()[-1]["title"] == "Pincode 560038 is serviceable"
    assert not writes(mock)


def test_not_serviceable_asks_for_another_and_takes_it(talk, mock):
    _, out = talk(2, ADDRESS + "799001", "560038", "yes")
    assert "799001" in out[1][0] and mock.shipments[A2]["address"]["pincode"] == "560038"
    assert [e["title"].split(" is ")[1] for e in checked()] == ["not serviceable", "serviceable"]


@pytest.mark.parametrize("pin", ["56003", "012345", "5600388"])
def test_wrong_format_never_reaches_the_tms(talk, mock, pin):
    talk(2, ADDRESS + pin, "yes")
    assert not asked(mock) and not writes(mock)


def test_the_city_shown_follows_the_pincode(talk, mock):
    """Pune is on file and in the message, 560038 is Bengaluru. The customer sees that before saying yes."""
    _, out = talk(2, "14/3, Park Street, near City Mall, Pune 560038")
    assert "Bengaluru 560038" in out[-1][0] and not writes(mock)


def test_no_answer_sends_it_to_a_person(talk, mock, http):
    cid, _ = talk(2)
    mock.fail_before = 1.0
    http.post(f"/api/eval/conversations/{cid}/messages", json={"text": ADDRESS + "560038"})
    case = cases.get(A2)
    assert case["needs_human"]["action"] == "Check pincode, then update address" and not writes(mock)


def test_rate_limited_check_is_repeated(talk, mock, monkeypatch):
    real, seen = mock._route, []

    def once(method, parts, params, body):
        if parts[0] == "pincodes" and not seen:
            seen.append(1)
            return 429, {"error": {"code": "RATE_LIMITED", "message": "Slow down"}}
        return real(method, parts, params, body)

    monkeypatch.setattr(mock, "_route", once)
    _, out = talk(2, ADDRESS + "560038", "yes")
    assert seen and mock.shipments[A2]["address"]["pincode"] == "560038"


def test_the_desk_cannot_save_an_unserviceable_pincode(talk, mock, http):
    talk(2)
    http.post(f"/api/ops/shipments/{A2}/takeover")
    body = {"kind": "address", "payload": {"line1": "14/3 Park Street", "landmark": "", "pincode": "799001"}}
    assert http.post(f"/api/ops/shipments/{A2}/actions", json=body).status_code in (409, 422) and not writes(
        mock
    )
