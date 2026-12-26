"""Operations console API."""

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from . import cases, engine, insight, intelligence, llm, metrics, playbooks, rollout, schedule, voice, worker
from .auth import require_ops
from .clock import now_ist
from .config import settings
from .copy import LANGS
from .store import LockTimeout, lock

Desk = Annotated[str, Depends(require_ops)]  # the signed-in operator
router = APIRouter(prefix="/api/ops", tags=["operations"], dependencies=[Depends(require_ops)])
REPORT = Path(__file__).parent / "eval_report.json"


def _row(c: dict) -> dict:
    keep = (
        "awb", "conversation_id", "source", "brand", "reason", "remark", "attempt_no", "attempted_at", "payment_mode", "amount",
        "item", "city", "pincode", "name_masked", "phone_masked", "language", "language_confirmed", "state", "outcomes", "booking",
        "takeover", "needs_human", "unread", "contacted_at", "last_customer_at", "last_message_at", "resolved_at", "reminder_sent_at",
        "next_reminder_at", "tms_status",
    )  # fmt: skip
    row = {k: c[k] for k in keep}
    row.update(next_action=cases.next_step(c), priority=cases.priority(c), done=cases.is_done(c))
    return row


def _load(awb: str) -> dict:
    case = cases.get(awb)
    if case is None:
        raise HTTPException(404, "No such shipment")
    return case


@router.get("/session")
def session(name: Desk):
    return {"name": name}


@router.get("/overview")
def overview(scope: Literal["pilot", "eval", "demo", "all"] = "pilot"):
    return metrics.overview(scope)


VIEWS = {
    "all": lambda c: True,
    "open": lambda c: not cases.is_done(c),
    "desk": lambda c: bool(c["needs_human"] or c["takeover"]),
    "waiting": lambda c: c["state"] in cases.ACTIVE and not c["needs_human"] and not c["takeover"],
    "resolved": lambda c: metrics.is_fixed(c),
    "contacted": lambda c: bool(c["contacted_at"]),
    "booked": lambda c: "REATTEMPT_SCHEDULED" in c["outcomes"],
    "delivered": metrics.is_delivered,
    "returned": lambda c: "RTO_CONFIRMED" in c["outcomes"],
    "tms": lambda c: c["state"] == cases.ACTION_PENDING,
    "closed": lambda c: c["state"] in (cases.CLOSED, cases.OPTED_OUT),
    "disputed": lambda c: (c.get("dispute") or {}).get("status") == "open",
    "approval": lambda c: (c.get("proposal") or {}).get("status") == "open",
}


@router.get("/shipments")
def shipments(
    view: str = "open",
    q: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    state: str = "",
    replied: bool | None = None,
    scope: Literal["pilot", "eval", "demo", "all"] = "pilot",
    sort: Literal["priority", "failed_oldest", "failed_newest", "activity", "amount"] = "priority",
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
):
    pool = metrics.scoped(scope)
    needle = q.strip().lower()
    pool = [
        c
        for c in pool
        if (
            not needle
            or any(
                needle in str(c[f]).lower()
                for f in ("awb", "name_masked", "brand", "city", "pincode", "item")
            )
        )
        and (not reason or c["reason"] == reason)
        and (not language or c["language"] == language)
        and (not brand or c["brand"] == brand)
        and (not state or c["state"] == state)
        and (replied is None or bool(c["last_customer_at"]) == replied)
    ]
    counts = {name: sum(map(test, pool)) for name, test in VIEWS.items()}
    chosen = [c for c in pool if VIEWS.get(view, VIEWS["open"])(c)]
    if sort == "priority":
        chosen.sort(key=lambda c: c["attempted_at"] or "")
        chosen.sort(key=lambda c: -cases.priority(c)["score"])
    elif sort == "activity":
        chosen.sort(key=lambda c: c["last_customer_at"] or c["last_message_at"] or "", reverse=True)
    elif sort == "amount":
        chosen.sort(key=lambda c: -(c["amount"] or 0))
    else:
        chosen.sort(key=lambda c: c["attempted_at"] or "", reverse=sort == "failed_newest")
    begin = (page - 1) * per_page
    return {
        "rows": [_row(c) for c in chosen[begin : begin + per_page]],
        "total": len(chosen),
        "page": page,
        "per_page": per_page,
        "counts": counts,
        "brands": sorted({c["brand"] for c in metrics.scoped(scope)}),
    }


@router.get("/shipments/{awb}")
def shipment(awb: str):
    case = _load(awb)
    events, messages = cases.timeline(awb), cases.messages(case)
    pending = dict(case["pending"] or {})
    if pending.get("address"):
        draft = cases.unseal(pending["address"])
        pending["address"] = {k: draft.get(k) for k in ("line1", "landmark", "city", "pincode")}
    return {
        **_row(case),
        "address": cases.private(case).get("address"),
        "pending": pending or None,
        "messages": messages,
        "timeline": [e for e in events if e["type"] != "decision"],
        "decisions": insight.decisions(case, events),
        "receipts": insight.receipts(case, messages),
        "llm": {"calls": case["llm_calls"], "cost_inr": case["llm_cost_inr"]},
        "dispute": intelligence.dispute_row(case) if case.get("dispute") else None,
        "proposal": case.get("proposal"),
        "calls": voice.calls(awb),
        "mode": rollout.mode_for(case),
        "opted_out": cases.opted_out(case),
        "bookable": [
            {
                "date": d.isoformat(),
                "slots": [s for s in schedule.SLOTS if schedule.is_bookable(d, s, now_ist())],
            }
            for d in schedule.bookable_days(now_ist())
        ],
    }


class OperatorMessage(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ActionPayload(BaseModel):
    date: str | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None
    line1: str | None = Field(None, max_length=200)
    landmark: str = Field("", max_length=100)
    pincode: str | None = Field(None, pattern=r"^[1-9]\d{5}$")
    reason: str | None = Field(None, max_length=200)

    @field_validator("date")
    @classmethod
    def real_date(cls, v):
        return date.fromisoformat(v).isoformat() if v else v


class Release(BaseModel):
    ask: bool = False  # repeat the open question to the customer now


class OperatorAction(BaseModel):
    kind: Literal["reattempt", "address", "prepaid", "rto"]
    payload: ActionPayload = ActionPayload()


def _run(fn, *args):
    try:
        return fn(*args)
    except engine.NotAllowed as exc:
        raise HTTPException(409, str(exc)) from exc
    except LockTimeout as exc:
        raise HTTPException(409, "This conversation is busy. Try again in a moment.") from exc


@router.post("/shipments/{awb}/start")
def start(awb: str):
    engine.start(_load(awb))
    return shipment(awb)


@router.post("/shipments/{awb}/takeover")
def takeover(awb: str, name: Desk):
    _load(awb)
    _run(engine.take_over, awb, name)
    return shipment(awb)


@router.post("/shipments/{awb}/release")
def release(awb: str, body: Release, name: Desk):
    _load(awb)
    _run(engine.release, awb, name, body.ask)
    return shipment(awb)


@router.post("/shipments/{awb}/messages")
def message(awb: str, body: OperatorMessage, name: Desk):
    _load(awb)
    _run(engine.operator_message, awb, name, body.text)
    return shipment(awb)


@router.post("/shipments/{awb}/actions")
def action(awb: str, body: OperatorAction, name: Desk):
    _load(awb)
    p = body.payload
    if body.kind == "reattempt" and not (p.date and p.slot):
        raise HTTPException(422, "Choose a day and a slot")
    if body.kind == "address" and not (p.line1 and p.pincode):
        raise HTTPException(422, "Enter the address and a 6-digit pincode")
    payload = {
        "reattempt": {"date": p.date, "slot": p.slot},
        "address": {"line1": p.line1, "landmark": p.landmark, "pincode": p.pincode},
        "prepaid": {},
        "rto": {"reason": p.reason},
    }[body.kind]
    try:
        outcome = _run(engine.operator_action, awb, name, body.kind, payload)
    except engine.TMSUnavailable as exc:
        raise HTTPException(503, "The TMS did not answer. Nothing was changed.") from exc
    return {"result": outcome.status, "message": outcome.message, "shipment": shipment(awb)}


@router.post("/shipments/{awb}/replay", include_in_schema=False)
def replay(awb: str, body: OperatorMessage):
    """Play a demo customer's reply. The shipment is marked, so it is never counted as a real one."""
    if not settings.demo_replies:
        raise HTTPException(404, "Not available")
    case = _load(awb)
    if case["source"] != "replay":
        if case["source"] != "ops" or case["last_customer_at"]:
            raise HTTPException(409, "A real customer has written here")
        engine.start(case)
        with lock(awb):
            case = cases.get(awb)
            case["source"] = "replay"
            cases.save(case)
    engine.handle(awb, body.text)
    return {"state": cases.get(awb)["state"]}


class BrandSettings(BaseModel):
    tone: Literal["warm", "formal"] = "formal"
    actions: dict[Literal["reattempt", "address", "prepaid", "rto"], bool]
    languages: list[Literal["en", "hi", "hinglish", "ta"]] = Field(min_length=1)
    reminder_minutes: int = Field(ge=15, le=1440)


@router.get("/brands")
def brands():
    names = sorted({c["brand"] for c in metrics.scoped("all")})
    return {"brands": [cases.brand(n) for n in names], "languages": LANGS}


@router.put("/brands/{name}")
def save_brand(name: str, body: BrandSettings, by: Desk):
    """The short form of a playbook change. It is published as a version like any other."""
    if name not in {c["brand"] for c in cases.all_cases()}:
        raise HTTPException(404, "No shipment of this brand has been read yet")
    now = cases.brand(name)
    old = playbooks.config_of(now)
    clean, problems, _ = playbooks.check(body.model_dump(), old)
    if problems:
        raise HTTPException(422, problems[0]["problem"])
    if playbooks.diff(old, clean):
        try:
            playbooks.publish(name, clean, by, "Rules changed", now["version"])
        except playbooks.Stale as exc:
            raise HTTPException(409, str(exc)) from exc
    return cases.brand(name)


@router.get("/system")
def system():
    sync = worker.sync_state() if settings.tms_api_key else None
    return {
        "tms": {
            "connected": bool(settings.tms_api_key),
            "live": "127.0.0.1" not in settings.tms_base_url and "localhost" not in settings.tms_base_url,
            "error": sync and sync["error"],
            "last_full_pass_at": sync and sync["last_full_pass_at"],
            "page": sync and sync["page"],
        },
        "llm": llm.status(),
        "store": settings.store,
        "eval_report": json.loads(REPORT.read_text()) if REPORT.exists() else None,
    }
