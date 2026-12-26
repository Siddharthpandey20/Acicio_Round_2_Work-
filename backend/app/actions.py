"""The only path by which anything is written to the TMS.

Intent first: the action and its Idempotency-Key are stored before the request leaves. Any
retry, by the same process, a worker or an operator, finds that record and re-uses the key.
"""

import logging
import uuid
from dataclasses import dataclass

from . import cases
from .clock import iso
from .store import get_store
from .tms import TMSClient, TMSRejected, TMSUnavailable, unwrap

log = logging.getLogger("rescue.actions")

LABELS = {
    "reattempt": "Re-attempt",
    "address": "Address update",
    "prepaid": "Switch to prepaid",
    "rto": "Return to origin",
    "opt_out": "Opt-out",
}


@dataclass
class Outcome:
    status: str  # accepted | rejected | uncertain | conflict
    record: dict
    message: str = ""
    code: str = ""


def _pk(awb: str) -> str:
    return f"ACT#{awb}"


def history(awb: str) -> list[dict]:
    return sorted(get_store().query(_pk(awb)), key=lambda r: r["created_at"])


def open_actions(awb: str) -> list[dict]:
    return [r for r in history(awb) if r["status"] == "pending"]


def _claim(case: dict, kind: str, payload: dict, actor: str) -> tuple[dict, bool]:
    """Find the stored intent for this logical action or create it. Returns (record, conflict)."""
    prefix = f"{case['ndr_id']}#{kind}#"
    sealed = cases.seal(payload)
    while True:
        previous = get_store().query(_pk(case["awb"]), prefix)
        previous.sort(key=lambda r: r["n"])
        if previous:
            last = previous[-1]
            same = cases.unseal(last["payload"]) == payload
            if last["status"] == "pending":
                # Its fate is unknown, so a different request must not overtake it.
                return last, not same
            if last["status"] == "accepted":
                if same or kind in ("prepaid", "rto", "opt_out"):
                    return last, False
                if kind == "reattempt":
                    return last, True  # one booking per failed attempt, ever
        n = previous[-1]["n"] + 1 if previous else 1
        record = {
            "id": uuid.uuid4().hex,
            "awb": case["awb"],
            "ndr_id": case["ndr_id"],
            "kind": kind,
            "n": n,
            "payload": sealed,
            "summary": _summary(kind, payload),
            "idempotency_key": f"rescue-{uuid.uuid4().hex}",
            "status": "pending",
            "actor": actor,
            "attempts": 0,
            "created_at": iso(),
            "resolved_at": None,
            "error": None,
            "reconciled": False,
        }
        if get_store().put_if_absent(_pk(case["awb"]), f"{prefix}{n:04d}", record):
            return record, False


def _summary(kind: str, payload: dict) -> str:
    if kind == "reattempt":
        return f"{payload['date']}, {payload['slot']}"
    if kind == "address":
        return f"Pincode {payload['pincode']}"
    return ""


def perform(case: dict, kind: str, payload: dict, actor: str = "agent", background: bool = False) -> Outcome:
    record, conflict = _claim(case, kind, payload, actor)
    if conflict:
        cases.event(
            case, "agent", "action_conflict", f"{LABELS[kind]} not sent: another one is already on record"
        )
        return Outcome("conflict", record)
    if record["status"] == "accepted":
        return Outcome("accepted", record)
    if record["attempts"] == 0:
        cases.event(
            case,
            actor,
            "action_requested",
            f"{LABELS[kind]} requested",
            action=kind,
            detail=record["summary"],
        )

    client = TMSClient(cases.api_key(case), background=background)
    try:
        result = client.write(case["awb"], kind, payload, record["idempotency_key"])
    except TMSRejected as exc:
        # A conflict can mean "this is already so" after a lost response. Look before believing it.
        if exc.status == 409 and _applied(client, case, kind, payload):
            return _accept(case, record, exc.attempts, reconciled=True)
        _save(
            record,
            status="rejected",
            attempts=record["attempts"] + exc.attempts,
            error=exc.message,
            resolved_at=iso(),
        )
        cases.event(
            case,
            "tms",
            "tms_rejected",
            f"{LABELS[kind]} rejected by TMS",
            action=kind,
            detail=exc.message,
            http=exc.status,
        )
        return Outcome("rejected", record, exc.message, exc.code)
    except TMSUnavailable as exc:
        if exc.uncertain and _applied(client, case, kind, payload):
            return _accept(case, record, exc.attempts, reconciled=True)
        _save(record, attempts=record["attempts"] + exc.attempts, error=exc.message)
        cases.event(
            case, "tms", "tms_no_answer", f"{LABELS[kind]} not confirmed yet", action=kind,
            detail="Will retry with the same idempotency key", attempts=exc.attempts,
        )  # fmt: skip
        return Outcome("uncertain", record, exc.message)
    return _accept(case, record, result.attempts, http=result.status)


def _accept(
    case: dict, record: dict, attempts: int, http: int | None = None, reconciled: bool = False
) -> Outcome:
    _save(
        record,
        status="accepted",
        attempts=record["attempts"] + attempts,
        error=None,
        resolved_at=iso(),
        reconciled=reconciled,
    )
    detail = record["summary"]
    if reconciled:
        detail = (
            detail + ". " if detail else ""
        ) + "Response was lost; confirmed by reading the shipment back"
    cases.event(
        case, "tms", "tms_accepted", f"{LABELS[record['kind']]} accepted by TMS", action=record["kind"],
        detail=detail, attempts=record["attempts"], http=http, reconciled=reconciled,
    )  # fmt: skip
    return Outcome("accepted", record)


def _save(record: dict, **changes) -> None:
    record.update(changes)
    get_store().put(_pk(record["awb"]), f"{record['ndr_id']}#{record['kind']}#{record['n']:04d}", record)


def _applied(client: TMSClient, case: dict, kind: str, payload: dict) -> bool:
    """Reconciliation: does the shipment itself already show this change?"""
    try:
        shipment = unwrap(client.shipment(case["awb"]).body)
    except (TMSRejected, TMSUnavailable):
        return False
    return shows(shipment, kind, payload)


def _find(obj, names: tuple[str, ...]):
    """First non-empty value for any of these keys, at any depth."""
    if isinstance(obj, dict):
        for name in names:
            if obj.get(name) not in (None, "", [], {}):
                return obj[name]
        for value in obj.values():
            if (hit := _find(value, names)) is not None:
                return hit
    elif isinstance(obj, list):
        for value in reversed(obj):
            if (hit := _find(value, names)) is not None:
                return hit
    return None


def shows(shipment: dict, kind: str, payload: dict) -> bool:
    status = str(shipment.get("status") or "").lower()
    if kind == "reattempt":
        booked = _find(shipment, ("reattempt", "reattempts", "scheduled_reattempt", "next_attempt"))
        if isinstance(booked, list):
            booked = booked[-1]
        booked = booked if isinstance(booked, dict) else shipment
        when = _find(booked, ("date", "reattempt_date", "scheduled_date"))
        slot = _find(booked, ("slot", "reattempt_slot", "scheduled_slot"))
        return str(when or "")[:10] == payload["date"] and slot == payload["slot"]
    if kind == "address":
        address = shipment.get("address") or {}
        return str(address.get("pincode")) == payload["pincode"] and address.get("line1") == payload["line1"]
    if kind == "prepaid":
        return str(shipment.get("payment_mode") or "").lower() == "prepaid"
    if kind == "rto":
        return status.startswith(("rto", "return"))
    if kind == "opt_out":
        return bool(_find(shipment, ("opted_out", "opt_out", "do_not_contact", "opted_out_at")))
    return False
