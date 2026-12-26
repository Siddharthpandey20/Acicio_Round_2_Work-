"""The only path by which anything is written to the TMS.

Intent first: the action and its Idempotency-Key are stored before the request leaves. Any
retry, by the same process, a worker or an operator, finds that record and re-uses the key.
"""

import logging
import uuid
from dataclasses import dataclass, field

from . import cases, nlu, rollout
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
    status: str  # accepted | rejected | uncertain | conflict | held
    record: dict
    message: str = ""
    code: str = ""
    body: dict = field(default_factory=dict)  # the shipment as the TMS returned it


def _pk(awb: str) -> str:
    return f"ACT#{awb}"


def history(awb: str) -> list[dict]:
    return sorted(get_store().query(_pk(awb)), key=lambda r: r["created_at"])


def open_actions(awb: str) -> list[dict]:
    return [r for r in history(awb) if r["status"] == "pending"]


def _claim(case: dict, kind: str, payload: dict, actor: str) -> tuple[dict, bool]:
    """Find the stored intent for this logical action or create it. Returns (record, conflict)."""
    prefix = f"{case['ndr_id']}#{kind}#"
    if kind != "opt_out" and (
        stuck := [r for r in open_actions(case["awb"]) if r["kind"] not in (kind, "opt_out")]
    ):
        return stuck[0], True  # never stack one change on another whose fate is unknown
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


def _may_have_left(record: dict) -> bool:
    return record.get("in_flight", bool(record["attempts"]))


def underway(awb: str, kind: str) -> bool:
    return any(r["kind"] == kind and _may_have_left(r) for r in open_actions(awb))


def drop_unsent(awb: str) -> None:
    """The agent may not send these now. Nothing left, so nothing is waiting for an answer."""
    for record in open_actions(awb):
        if record["kind"] != "opt_out" and not _may_have_left(record):
            _save(record, status="superseded", resolved_at=iso())


def _safe(message: str, payload: dict) -> str:
    """What the TMS said, without anything of the customer's that it may have echoed."""
    return nlu.redact(message, [str(v) for v in payload.values() if isinstance(v, str)])[:200]


def supersede(awb: str, ndr_id: str) -> None:
    """A newer failed attempt makes unconfirmed writes for the older one moot. They are never sent again."""
    for record in open_actions(awb):
        if record["ndr_id"] != ndr_id:
            _save(record, status="superseded", resolved_at=iso())


def _summary(kind: str, payload: dict) -> str:
    if kind == "reattempt":
        return f"{payload['date']}, {payload['slot']}"
    if kind == "address":
        return f"Pincode {payload['pincode']}"
    return ""


def perform(
    case: dict,
    kind: str,
    payload: dict,
    actor: str = "agent",
    background: bool = False,
    client: TMSClient | None = None,
    basis: dict | None = None,
) -> Outcome:
    """`basis` says who asked for this and what was checked first. It is stored with the write."""
    # A write that already left may be finished. A new one needs the rollout's permission.
    underway = any(r["kind"] == kind and _may_have_left(r) for r in open_actions(case["awb"]))
    if actor == "agent" and not underway and not rollout.may_write(case, kind):
        return Outcome("held", {}, "Held by the rollout mode")
    record, conflict = _claim(case, kind, payload, actor)
    if conflict:
        cases.event(
            case, "agent", "action_conflict", f"{LABELS[kind]} not sent: another one is already on record"
        )
        return Outcome("conflict", record)
    if record["status"] == "accepted":
        return Outcome("accepted", record)
    if not record.get("basis"):
        record["basis"] = basis or {}
        cases.event(
            case,
            actor,
            "action_requested",
            f"{LABELS[kind]} requested",
            action=kind,
            detail=record["summary"],
        )

    client = client or TMSClient(cases.api_key(case), background=background)
    seen: dict = {}
    left_before = _may_have_left(record)
    _save(record, in_flight=True)  # if we die now, the retry must assume it arrived
    try:
        result = client.write(cases.tms_awb(case), kind, payload, record["idempotency_key"])
    except TMSRejected as exc:
        # After a lost response, a refusal of the retry does not mean the first try was not applied.
        doubtful = exc.uncertain or record["attempts"] > 0
        if exc.status == 409 or doubtful:
            applied = _applied(client, case, kind, payload, seen)
            if applied:
                return _accept(case, record, exc.attempts, reconciled=True, body=seen)
            if doubtful and (applied is None or exc.status == 409):  # 409: the first try may still be running
                return _still_unknown(case, record, exc)
        _save(
            record,
            status="rejected",
            attempts=record["attempts"] + exc.attempts,
            error=_safe(exc.message, payload),
            resolved_at=iso(),
        )
        cases.event(
            case,
            "tms",
            "tms_rejected",
            f"{LABELS[kind]} rejected by TMS",
            action=kind,
            detail=_safe(exc.message, payload),
            http=exc.status,
        )
        return Outcome("rejected", record, _safe(exc.message, payload), exc.code)
    except TMSUnavailable as exc:
        if exc.uncertain and _applied(client, case, kind, payload, seen):
            return _accept(case, record, exc.attempts, reconciled=True, body=seen)
        record["in_flight"] = left_before or exc.uncertain
        return _still_unknown(case, record, exc)
    return _accept(
        case, record, result.attempts, http=result.status, body=unwrap(result.body), replayed=result.replayed
    )


def _still_unknown(case: dict, record: dict, exc: TMSRejected | TMSUnavailable) -> Outcome:
    _save(record, attempts=record["attempts"] + exc.attempts, error=nlu.redact(exc.message)[:200])
    cases.event(
        case, "tms", "tms_no_answer", f"{LABELS[record['kind']]} not confirmed yet", action=record["kind"],
        detail="Will retry with the same idempotency key", attempts=exc.attempts,
    )  # fmt: skip
    return Outcome("uncertain", record, exc.message)


def _accept(
    case: dict,
    record: dict,
    attempts: int,
    http: int | None = None,
    reconciled: bool = False,
    body: dict | None = None,
    replayed: bool = False,
) -> Outcome:
    answer = {k: (body or {}).get(k) for k in ("status", "next_attempt", "payment_mode", "opted_out")}
    answer = {k: v for k, v in answer.items() if v is not None}
    _save(
        record,
        status="accepted",
        attempts=record["attempts"] + attempts,
        error=None,
        resolved_at=iso(),
        reconciled=reconciled,
        tms={"http": http, "replayed": replayed, **answer},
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
    return Outcome("accepted", record, body=body or {})


def _save(record: dict, **changes) -> None:
    record.update(changes)
    get_store().put(_pk(record["awb"]), f"{record['ndr_id']}#{record['kind']}#{record['n']:04d}", record)


def _applied(client: TMSClient, case: dict, kind: str, payload: dict, seen: dict) -> bool | None:
    """Reconciliation: does the shipment itself already show this change? None when it cannot be read."""
    try:
        seen.update(unwrap(client.shipment(cases.tms_awb(case)).body))
    except (TMSRejected, TMSUnavailable):
        cases.event(case, "tms", "tms_read_back", "Could not read the shipment back", action=kind)
        return None
    found = shows(seen, kind, payload)
    title = (
        "Read the shipment back: the change is there"
        if found
        else "Read the shipment back: the change is not there"
    )
    cases.event(case, "tms", "tms_read_back", title, action=kind, found=found)
    return found


def shows(shipment: dict, kind: str, payload: dict) -> bool:
    """Compare with `GET /v1/shipments/{awb}` as the live sandbox returns it."""
    if kind == "reattempt":
        booked = shipment.get("next_attempt") or {}
        return booked.get("date") == payload["date"] and booked.get("slot") == payload["slot"]
    if kind == "address":
        address = shipment.get("address") or {}
        return (
            str(address.get("pincode")) == payload["pincode"]
            and address.get("line1") == payload["line1"]
            and (address.get("landmark") or "") == (payload.get("landmark") or "")
        )
    if kind == "prepaid":
        return str(shipment.get("payment_mode") or "").upper().startswith("PREPAID")  # PREPAID_PENDING
    if kind == "rto":
        return str(shipment.get("status") or "").upper().startswith("RTO")  # RTO_CONFIRMED
    return kind == "opt_out" and shipment.get("opted_out") is True
