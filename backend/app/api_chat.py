"""Customer web chat. The conversation id is a 128-bit random token and acts as the link secret."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import cases, crypto, engine, insight, schedule, throttle, tms
from .clock import now_ist
from .copy import SLOTS, day_label
from .store import LockTimeout, get_store, lock

router = APIRouter(prefix="/api/chat", tags=["customer chat"])


class Inbound(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class DemoRequest(BaseModel):
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED", "FUTURE_DELIVERY_REQUESTED"
    ] = "CUSTOMER_NOT_REACHABLE"  # fmt: skip
    language: Literal["en", "hi", "hinglish", "ta"] = "en"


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
        "demo": case["source"] == "demo",
        "opted_out": cases.opted_out(case),
        "hint": _hint(case),
        "messages": [
            {"id": m["id"], "sender": m["sender"], "text": m["text"], "at": m["at"]}
            for m in cases.messages(case)
        ],
    }


DEMOS_PER_HOUR = 30


def _demo_key() -> str:
    """Demo chats live in their own sandbox tenant, so they never touch pilot shipments or numbers."""
    with lock("demo-tenant"):
        saved = get_store().get("DEMO", "tenant")
        if saved is None:
            saved = {"key": crypto.encrypt(tms.new_sandbox_tenant("Rescue Desk demo"))}
            get_store().put("DEMO", "tenant", saved)
    return crypto.decrypt(saved["key"])


@router.post("/demo")
def demo(body: DemoRequest, request: Request):
    """Create a fresh failed delivery in the TMS sandbox and open the chat as its customer."""
    who = throttle.client(request)
    if not throttle.allowed("demo", who, DEMOS_PER_HOUR, 3600):
        raise HTTPException(429, "That is a lot of demo chats. Please try again in an hour.")
    throttle.count("demo", who, 3600)
    try:
        key = _demo_key()
        ndr = tms.TMSClient(key).new_sandbox_ndr(body.reason, body.language, "Demo Customer")
        case, _ = engine.ingest(ndr, key, "demo")
        engine.start(case)
    except tms.TMSError as exc:
        raise HTTPException(503, "The TMS sandbox did not answer. Please try again.") from exc
    return {"conversation_id": case["conversation_id"]}


@router.get("/{conversation_id}/trace")
def trace(conversation_id: str):
    """How the agent handled a demo chat. Only demo chats: they hold no customer's data."""
    case = _find(conversation_id)
    if case["source"] != "demo":
        raise HTTPException(404, "Not available")
    messages = cases.messages(case)
    return {
        "state": case["state"],
        "next_action": cases.next_step(case),
        "decisions": insight.decisions(case, cases.timeline(case["awb"])),
        "receipts": insight.receipts(case, messages),
    }


@router.get("/{conversation_id}")
def read(conversation_id: str):
    return _view(_find(conversation_id))


@router.post("/{conversation_id}/messages")
def send(conversation_id: str, body: Inbound):
    case = _find(conversation_id)
    if not throttle.allowed("chat", conversation_id, 60, 3600):
        raise HTTPException(429, "Too many messages in this chat. Please try again later.")
    throttle.count("chat", conversation_id, 3600)
    try:
        engine.handle(case["awb"], body.text)
    except LockTimeout as exc:
        raise HTTPException(409, "Still working on your last message") from exc
    return _view(cases.get(case["awb"]))
