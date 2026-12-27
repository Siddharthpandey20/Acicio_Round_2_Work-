"""Customer web chat. The conversation id is a 128-bit random token and acts as the link secret."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import cases, crypto, engine, insight, nlu, schedule, throttle, tms, voice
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


def find(conversation_id: str) -> dict:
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
        "awb": cases.tms_awb(case),
        "language": case["language"],
        "state": case["state"],
        "with_human": bool(case["takeover"]),
        "waiting_for_team": bool(case["needs_human"]) and not case["needs_human"].get("silent"),
        "demo": case["source"] == "demo",
        "opted_out": cases.opted_out(case),
        "hint": _hint(case),
        "messages": [
            {
                "id": m["id"],
                "sender": m["sender"],
                "text": m["text"],
                "at": m["at"],
                "on_call": m.get("channel") == "call",
            }
            for m in cases.messages(case)
        ],
    }


def _calls(case: dict) -> list[dict]:
    """The calls to this customer with what was said on them. The messages are the ones the chat shows."""
    said = [m for m in cases.messages(case) if m.get("channel") == "call"]
    return [
        {
            **{k: c[k] for k in ("id", "line", "status", "at", "ended_at")},
            "messages": [
                {k: m[k] for k in ("id", "sender", "text", "at")}
                for m in said
                if c["at"] <= m["at"] and (not c["ended_at"] or m["at"] <= c["ended_at"])
            ],
        }
        for c in voice.calls(case["awb"])
    ]


DEMOS_PER_HOUR = 30
ALL_DEMOS_PER_HOUR = 600  # from every address together


def _demo_key(refused: str | None = None) -> str:
    """Demo chats live in their own sandbox tenant, so they never touch pilot shipments or numbers."""
    with lock("demo-tenant"):
        saved = get_store().get("DEMO", "tenant")
        if saved is None or crypto.decrypt(saved["key"]) == refused:
            saved = {"key": crypto.encrypt(tms.new_sandbox_tenant("Rescue Desk demo"))}
            get_store().put("DEMO", "tenant", saved)
    return crypto.decrypt(saved["key"])


def new_demo_case(reason: str, language: str) -> dict:
    """A fresh failed delivery in the demo tenant of the TMS sandbox, with the first message sent."""

    def create(key: str) -> dict:
        return tms.TMSClient(key).new_sandbox_ndr(reason, language, "Demo Customer")

    try:
        key = _demo_key()
        try:
            ndr = create(key)
        except tms.TMSRejected as exc:
            if exc.status not in (401, 403):
                raise
            key = _demo_key(refused=key)  # the sandbox forgot our tenant
            ndr = create(key)
        case, _ = engine.ingest(ndr, key, "demo")
        engine.start(case)
    except (tms.TMSError, LockTimeout) as exc:
        raise HTTPException(503, "The TMS sandbox did not answer. Please try again.") from exc
    return case


@router.post("/demo")
def demo(body: DemoRequest, request: Request):
    """Create a fresh failed delivery in the TMS sandbox and open the chat as its customer."""
    who = throttle.client(request)
    if not (
        throttle.take("demo", who, DEMOS_PER_HOUR, 3600) and throttle.count("demo", ALL_DEMOS_PER_HOUR, 3600)
    ):
        raise HTTPException(429, "That is a lot of demo chats. Please try again in an hour.")

    case = new_demo_case(body.reason, body.language)
    return {"conversation_id": case["conversation_id"]}


@router.get("/{conversation_id}/trace")
def trace(conversation_id: str):
    """How the agent handled a demo chat. Only demo chats: they hold no customer's data."""
    case = find(conversation_id)
    if case["source"] != "demo":
        raise HTTPException(404, "Not available")
    receipts = insight.receipts(case, cases.messages(case))
    for r in receipts:
        if r["basis"] and r["basis"]["by"] != "customer":
            r["basis"] = {**r["basis"], "by": "operator"}  # staff names stay inside the desk
    return {
        "state": case["state"],
        "next_action": "With the desk" if case["takeover"] else cases.next_step(case),
        "decisions": insight.decisions(case, cases.timeline(case["awb"])),
        "receipts": receipts,
        "calls": _calls(case),
        "cannot_ring": voice.cannot_rehearse(case),
    }


@router.get("/{conversation_id}")
def read(conversation_id: str):
    return _view(find(conversation_id))


@router.post("/{conversation_id}/messages")
def send(conversation_id: str, body: Inbound):
    case = find(conversation_id)
    stop = nlu.understand(body.text, now_ist().date()).has("opt_out")  # STOP always gets through
    if not throttle.take("chat", conversation_id, 60, 3600) and not stop:
        raise HTTPException(429, "Too many messages in this chat. Please try again later.")
    try:
        engine.handle(case["awb"], body.text)
    except LockTimeout as exc:
        raise HTTPException(409, "Still working on your last message") from exc
    return _view(cases.get(case["awb"]))
