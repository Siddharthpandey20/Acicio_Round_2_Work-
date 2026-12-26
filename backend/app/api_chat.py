"""Customer web chat. The conversation id is a 128-bit random token and acts as the link secret."""

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import cases, engine, metrics, schedule
from .clock import now_ist
from .copy import SLOTS, day_label
from .store import LockTimeout

router = APIRouter(prefix="/api/chat", tags=["customer chat"])


class Inbound(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class DemoRequest(BaseModel):
    reason: str | None = None
    language: str | None = None


def _find(conversation_id: str) -> dict:
    case = cases.by_conversation(conversation_id)
    if case is None or case["conversation_id"] != conversation_id:
        raise HTTPException(404, "This chat link is not valid")
    return case


def _hint(case: dict) -> dict | None:
    """Which quick controls to offer. They only ever send plain text, like typing would."""
    state, lang = case["state"], case["language"]
    if case["takeover"] or cases.opted_out(case):
        return None
    if state == cases.CONFIRMING:
        return {"kind": "confirm", "rto": bool((case["pending"] or {}).get("rto"))}
    if state == cases.COLLECTING_ADDRESS:
        return {"kind": "address"}
    if state in (cases.WAITING, cases.COLLECTING_SLOT) and not case["booking"]:
        now = now_ist()
        wanted = ((case["pending"] or {}).get("reattempt") or {}).get("date")
        days = [date.fromisoformat(wanted)] if wanted else schedule.bookable_days(now)
        return {
            "kind": "slot",
            "can_prepay": case["reason"] == "COD_NOT_READY" and case["payment_mode"] != "PREPAID",
            "can_return": case["reason"] == "CUSTOMER_REFUSED",
            "days": [
                {
                    "date": d.isoformat(),
                    "label": day_label(d, lang),
                    "slots": [
                        {"key": s, "label": SLOTS[lang][s]}
                        for s in schedule.SLOTS
                        if schedule.is_bookable(d, s, now)
                    ],
                }
                for d in days
            ],
        }
    return None


def _view(case: dict) -> dict:
    return {
        "conversation_id": case["conversation_id"],
        "brand": case["brand"],
        "item": case["item"],
        "amount": case["amount"],
        "payment_mode": case["payment_mode"],
        "awb": case["awb"],
        "language": case["language"],
        "state": case["state"],
        "with_human": bool(case["takeover"]),
        "opted_out": cases.opted_out(case),
        "hint": _hint(case),
        "messages": [
            {"id": m["id"], "sender": m["sender"], "text": m["text"], "at": m["at"]}
            for m in cases.messages(case)
        ],
    }


@router.post("/demo")
def demo(body: DemoRequest):
    """Open an untouched pilot shipment as its customer. Used by the console's simulator."""

    def fits(c: dict) -> bool:
        return (
            not c["last_customer_at"]
            and not c["takeover"]
            and c["state"] in cases.ACTIVE | {cases.NEW}
            and (not body.reason or c["reason"] == body.reason)
            and (not body.language or c["language"] == body.language)
        )

    pool = [c for c in metrics.scoped("pilot") if fits(c)]
    if not pool:
        raise HTTPException(404, "No untouched shipment matches. Try another reason or language.")
    case = max(pool, key=lambda c: c["attempted_at"] or "")
    engine.start(case)
    return {"conversation_id": case["conversation_id"]}


@router.get("/{conversation_id}")
def read(conversation_id: str):
    return _view(_find(conversation_id))


@router.post("/{conversation_id}/messages")
def send(conversation_id: str, body: Inbound):
    case = _find(conversation_id)
    try:
        engine.handle(case["awb"], body.text)
    except LockTimeout as exc:
        raise HTTPException(409, "Still working on your last message") from exc
    return _view(cases.get(case["awb"]))
