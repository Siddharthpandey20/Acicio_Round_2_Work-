"""Every number on the console, computed from persisted cases. No constants, no projections."""

import re
from collections import Counter
from datetime import timedelta
from statistics import median

from . import cases, voice
from .clock import IST, parse_iso
from .config import settings

FIXES = {"REATTEMPT_SCHEDULED", "ADDRESS_UPDATED", "PREPAID_REQUESTED"}
SCOPES = {
    "pilot": {"ops", "replay"},
    "eval": {"eval"},
    "demo": {"demo"},
    "all": {"ops", "replay", "eval", "demo"},
}
RTO_COST_INR = (150, 200)


def _minutes(a: str | None, b: str | None) -> float | None:
    start, end = parse_iso(a), parse_iso(b)
    return round((end - start) / timedelta(minutes=1), 1) if start and end and end >= start else None


def _median(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(median(values), 1) if values else None


def _rate(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def scoped(scope: str) -> list[dict]:
    wanted = SCOPES.get(scope, SCOPES["pilot"])
    return [c for c in cases.all_cases() if c["source"] in wanted]


def is_fixed(case: dict) -> bool:
    """The TMS accepted a new slot, address or payment. It may still need a slot or a person: see cases.status."""
    return bool(FIXES & set(case["outcomes"]))


def is_resolved(case: dict) -> bool:
    return cases.tab(case) == "resolved"


is_delivered = cases.is_delivered


def has_result(case: dict) -> bool:
    """The TMS said how the parcel ended. "closed" or "reattempt_scheduled" only says the NDR was handled."""
    status = (case["tms_status"] or "").strip().lower()
    return bool(re.search(r"^(?:un|not_|rto_)?delivered$|^rto|returned|^lost$", status))


def _breakdown(rows: list[dict], field: str) -> list[dict]:
    out = []
    for value in sorted({c[field] for c in rows}):
        group = [c for c in rows if c[field] == value]
        replied = [c for c in group if c["last_customer_at"]]
        fixed = sum(map(is_resolved, group))
        out.append(
            {
                "key": value,
                "total": len(group),
                "contacted": sum(bool(c["contacted_at"]) for c in group),
                "replied": len(replied),
                "fixed": fixed,
                "booked": sum(bool(c["booking"]) for c in group),
                "returned": sum("RTO_CONFIRMED" in c["outcomes"] for c in group),
                "fix_rate_of_replied": _rate(fixed, len(replied)),
                "median_resolve_min": _median(
                    _minutes(c["contacted_at"], c["resolved_at"]) for c in group if c["outcomes"]
                ),
            }
        )
    return sorted(out, key=lambda r: -r["total"])


def overview(scope: str = "pilot") -> dict:
    rows = scoped(scope)
    contacted = [c for c in rows if c["contacted_at"]]
    replied = [c for c in rows if c["last_customer_at"]]
    fixed = [c for c in rows if is_resolved(c)]
    accepted = sum(map(is_fixed, rows))
    tabs = Counter(map(cases.tab, rows))
    rto = [c for c in rows if "RTO_CONFIRMED" in c["outcomes"]]
    booked = [c for c in rows if c["booking"]]
    llm_cost = sum(c["llm_cost_inr"] for c in rows)
    messages = sum(c["messages_out"] for c in rows)
    message_cost = messages * settings.message_cost_inr
    waits = sorted(ms for c in rows for ms in c.get("llm_ms") or [])
    return {
        "total": len(rows),
        "open": sum(not cases.is_done(c) for c in rows),
        "not_contacted": len(rows) - len(contacted),
        "contacted": len(contacted),
        "replied": len(replied),
        "reply_rate": _rate(len(replied), len(contacted)),
        "waiting_reply": tabs["waiting"],
        "fixed": len(fixed),
        "accepted": accepted,
        "fix_rate_of_contacted": _rate(len(fixed), len(contacted)),
        "fix_rate_of_replied": _rate(len(fixed), len(replied)),
        "needs_human": tabs["desk"],
        "needs_human_after_reply": sum(
            bool((c["needs_human"] or c["takeover"]) and c["last_customer_at"]) for c in rows
        ),
        "pending_tms": tabs["tms"],
        "disputes_open": sum(map(cases.dispute_open, rows)),
        "opted_out": sum(c["state"] == cases.OPTED_OUT for c in rows),
        "reattempts_booked": len(booked),
        "delivered": sum(map(is_delivered, rows)),
        # Rescued means the TMS says delivered. Until it reports on a booked attempt there is nothing to divide.
        "rescued_rate": _rate(sum(map(is_delivered, contacted)), len(contacted))
        if any(map(has_result, booked))
        else None,
        "booked_rate": _rate(len(booked), len(contacted)),
        "since": min((c["created_at"] for c in rows), default=None),
        "delivery_known": sum(map(has_result, booked)),
        "rto_confirmed": len(rto),
        "median_resolve_min": _median(
            _minutes(c["contacted_at"], c["resolved_at"]) for c in rows if c["outcomes"]
        ),
        "median_first_contact_min": _median(_minutes(c["created_at"], c["contacted_at"]) for c in rows),
        # The same two from the courier's failed attempt, which is the wait the customer feels.
        "backlog_first_contact_min": _median(_minutes(c["attempted_at"], c["contacted_at"]) for c in rows),
        "backlog_resolve_min": _median(
            _minutes(c["attempted_at"], c["resolved_at"]) for c in rows if c["outcomes"]
        ),
        "contacted_in_30_min": _rate(
            sum((_minutes(c["created_at"], c["contacted_at"]) or 0) <= 30 for c in contacted), len(contacted)
        ),
        "median_first_reply_min": _median(
            _minutes(c["contacted_at"], c.get("first_customer_at")) for c in replied
        ),
        "reading": {
            "turns": sum(c.get("turns", 0) for c in rows),
            "model_calls": sum(c["llm_calls"] for c in rows),
            "model_failed": sum(c.get("llm_failed", 0) for c in rows),
            "model_median_ms": _median(waits),
            "model_p95_ms": waits[int(0.95 * (len(waits) - 1))] if waits else None,
        },
        "desk_reasons": [
            {"key": k, "count": n}
            for k, n in Counter(
                reason for c in rows for reason in set(c.get("desk_reasons") or _open_reason(c))
            ).most_common(6)
        ],
        "replayed": sum(c["source"] == "replay" for c in rows),
        "outcomes": [{"key": k, "count": n} for k, n in Counter(map(cases.status, rows)).most_common()],
        "by_language": _breakdown([c for c in rows if c["contacted_at"]], "language"),
        "by_reason": _breakdown(rows, "reason"),
        "by_brand": _breakdown(rows, "brand"),
        "cost": {
            "llm_inr": round(llm_cost, 2),
            "tokens": [sum((c.get("llm_tokens") or [0, 0])[i] for c in rows) for i in (0, 1)],
            "calls": voice.status()["phone_calls"],
            "per_contact_inr": round((llm_cost + message_cost) / len(contacted), 2) if contacted else None,
            "messages": messages,
            "message_unit_inr": settings.message_cost_inr,
            "message_inr": round(message_cost, 2),
            "total_inr": round(llm_cost + message_cost, 2),
            "per_fix_inr": round((llm_cost + message_cost) / accepted, 2) if accepted else None,
            "target_inr": 10,
            "rto_cost_inr": RTO_COST_INR,
            "rto_exposure_inr": [len(rto) * RTO_COST_INR[0], len(rto) * RTO_COST_INR[1]],
            "at_stake_inr": [len(fixed) * RTO_COST_INR[0], len(fixed) * RTO_COST_INR[1]],
        },
        "ndr_by_day": _by_day(rows),
    }


def _open_reason(case: dict) -> list[str]:
    """For a shipment handed over before we kept a list."""
    return [case["needs_human"]["reason"].split(":")[0].split(" (")[0]] if case["needs_human"] else []


def _by_day(rows: list[dict]) -> list[dict]:
    days: dict[str, Counter] = {}
    for c in rows:
        if at := parse_iso(c["attempted_at"]):
            days.setdefault(at.astimezone(IST).date().isoformat(), Counter())[c["reason"]] += 1
    return [{"date": d, "total": sum(n.values()), "reasons": dict(n)} for d, n in sorted(days.items())]
