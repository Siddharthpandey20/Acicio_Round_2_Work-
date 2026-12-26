"""Recovery Intelligence: patterns in the failures, where the return cost sits, and disputed attempts.

Every figure is counted from recorded cases. An insight always says how many records it rests on, out of how
many, and what the data cannot show. Nothing is predicted.
"""

from collections import Counter, defaultdict

from . import cases, metrics
from .clock import IST, parse_iso
from .disputes import CLAIMS, DECISIONS, at_night, has_house_number
from .sim_tms import CITY_BY_PREFIX

SMALL = 30  # below this many records a share says little
LOW_VALUE = 2 * metrics.RTO_COST_INR[1]


def _share(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


_facts: dict[tuple, tuple[bool, bool]] = {}


def _address_facts(case: dict) -> tuple[bool, bool]:
    """(has a house number, pincode belongs to the city). Kept, because the address is encrypted."""
    key = (case["awb"], case["ndr_id"], case["pincode"])
    if key not in _facts:
        if len(_facts) > 20_000:
            _facts.clear()
        address = cases.private(case).get("address") or {}
        city = CITY_BY_PREFIX.get(str(case["pincode"])[:3])
        _facts[key] = (
            has_house_number(address.get("line1")),
            bool(city) and city.lower() == (case["city"] or "").lower(),
        )
    return _facts[key]


def insights(rows: list[dict]) -> list[dict]:
    out, total = [], len(rows)
    if not total:
        return []

    def add(key, kind, title, records, of, of_label, meaning, limit, action, owner, link=None, **extra):
        if records:
            out.append(
                {
                    "key": key, "kind": kind, "title": title, "records": records, "of": of, "of_label": of_label, "share": _share(records, of),
                    "small": of < SMALL, "meaning": meaning, "limit": limit, "action": action, "owner": owner, "link": link, **extra,
                }
            )  # fmt: skip

    by_reason = defaultdict(list)
    for c in rows:
        by_reason[c["reason"]].append(c)
    remark = lambda c: (c["remark"] or "").lower()  # noqa: E731

    unreachable = by_reason["CUSTOMER_NOT_REACHABLE"]
    if unreachable:
        text, n = Counter(c["remark"] for c in unreachable).most_common(1)[0]
        if n >= 0.9 * len(unreachable) and n >= 10:
            add(
                "one_remark", "data", "“Not reachable” always carries the same sentence", n, len(unreachable), "not reachable",
                f"Every one says “{text}”. That mixes two different failures: the phone was off, and nobody opened the door.",
                "We cannot tell whether the courier called, went to the door, or both.",
                "Ask the TMS team for two separate reasons, each with its own time.", "Dellivery TMS team",
                {"reason": "CUSTOMER_NOT_REACHABLE"},
            )  # fmt: skip

    house = [
        c
        for c in by_reason["ADDRESS_ISSUE"]
        if "house number" in remark(c) and "ADDRESS_UPDATED" not in c["outcomes"]
    ]
    wrong = [c for c in house if _address_facts(c)[0]]
    add(
        "house_number", "data", "“House number missing”, but the address has one", len(wrong), len(house), "with that remark",
        "The address on file starts with a number. Asking the customer to repeat it will not help the courier find the door.",
        "A number can still be wrong. We only checked that one is there.",
        "Ask the customer for a landmark, and ask couriers which part they could not find.", "Courier operations",
        {"reason": "ADDRESS_ISSUE", "q": ""},
    )  # fmt: skip
    pins = [
        c
        for c in by_reason["ADDRESS_ISSUE"]
        if "pincode" in remark(c) and "ADDRESS_UPDATED" not in c["outcomes"]
    ]
    fits = [c for c in pins if _address_facts(c)[1]]
    add(
        "pincode", "data", "“Pincode mismatch”, but the pincode fits the city", len(fits), len(pins), "with that remark",
        "The first three digits belong to the city on the parcel. The pincode may still be wrong for the street.",
        "We compare the city only. The TMS does not say which part did not match.",
        "Confirm the pincode with the customer, and ask what the courier compared it with.", "Courier operations",
        {"reason": "ADDRESS_ISSUE"},
    )  # fmt: skip

    timed = [c for c in rows if parse_iso(c["attempted_at"])]
    night = [c for c in timed if at_night(c["attempted_at"])]
    add(
        "night", "data", "Attempts recorded between 9 pm and 6 am", len(night), len(timed), "with an attempt time",
        "Couriers rarely ring doors at these hours, so this is probably when the failure was entered, not when it happened.",
        "The feed has one time per NDR and does not say what it stands for. In the sandbox the times are generated.",
        "Ask for the visit time. Without it a disputed attempt cannot be settled.", "Dellivery TMS team",
        hours=[sum(parse_iso(c["attempted_at"]).astimezone(IST).hour == h for c in timed) for h in range(24)],
    )  # fmt: skip

    refused = by_reason["CUSTOMER_REFUSED"]
    not_ordered = [c for c in refused if "not ordered" in remark(c)]
    add(
        "not_ordered", "recovery", "Refusals that say “not ordered”", len(not_ordered), len(refused), "refused",
        "The agent asks once whether someone at home placed the order, then accepts the answer.",
        "The remark is the courier's wording, not the customer's.",
        "Share the list with each brand. An order check before dispatch would catch these earlier.", "Brand teams",
        {"reason": "CUSTOMER_REFUSED"},
    )  # fmt: skip
    still = [c for c in rows if not cases.is_done(c)]
    second = [c for c in still if c["attempt_no"] >= 2]
    add(
        "second_attempt", "recovery", "Two attempts have already failed", len(second), len(still), "open",
        "These parcels are closest to a return, so they carry more priority points.",
        "The number of attempts before a return is the client's rule. We do not know it yet.",
        "Work these first when the desk is short of time.", "Rescue desk", {"view": "open", "sort": "priority"},
    )  # fmt: skip
    cash = by_reason["COD_NOT_READY"]
    add(
        "cash", "recovery", "Cash was not ready", len(cash), total, "failed deliveries",
        "Switching to prepaid removes the reason for the failure. The agent offers it in the first message.",
        "We cannot see whether the customer paid until the TMS says so.",
        "Keep prepaid switching on for every brand.", "Brand teams", {"reason": "COD_NOT_READY"},
    )  # fmt: skip
    low = [c for c in rows if 0 < (c["amount"] or 0) <= LOW_VALUE]
    add(
        "low_value", "cost", f"Orders of ₹{LOW_VALUE} or less", len(low), total, "failed deliveries",
        f"A return costs an estimated ₹{metrics.RTO_COST_INR[0]} to ₹{metrics.RTO_COST_INR[1]}, which is half or more of what these orders are worth.",
        "The return cost is the client's estimate, the same for every parcel.",
        "Ask brands whether these should be prepaid only.", "Brand teams", {"sort": "amount"},
    )  # fmt: skip
    disputed = [c for c in rows if c.get("dispute")]
    replied = [c for c in rows if c["last_customer_at"]]
    add(
        "disputed", "dispute", "Customers who dispute the courier's reason", len(disputed), len(replied), "who replied",
        "Both versions are kept. The desk decides after looking at the evidence.",
        "Only customers who wrote can dispute, so this is not the share of false attempts.",
        "Open the disputed attempts below.", "Rescue desk",
    )  # fmt: skip
    return out


def spread(rows: list[dict]) -> list[dict]:
    """Does one brand or city fail differently? Says no when the difference is what chance would give."""
    out, total = [], len(rows)
    for field, label in (("brand", "Brand"), ("city", "City")):
        groups, reasons = Counter(c[field] for c in rows), Counter(c["reason"] for c in rows)
        big = {g: n for g, n in groups.items() if n >= SMALL}
        if len(big) < 2:
            continue
        cells = Counter((c[field], c["reason"]) for c in rows)
        found = []
        for g, n in big.items():
            for r, m in reasons.items():
                p, rest = cells[g, r] / n, (m - cells[g, r]) / max(1, total - n)
                pooled = m / total
                se = (pooled * (1 - pooled) * (1 / n + 1 / max(1, total - n))) ** 0.5
                if se:
                    found.append({"group": g, "reason": r, "share": _share(cells[g, r], n), "others": round(100 * rest, 1), "records": cells[g, r], "of": n, "z": (p - rest) / se})  # fmt: skip
        found.sort(key=lambda f: -abs(f["z"]))
        # With this many comparisons, a difference under about 3.3 standard errors is expected somewhere.
        real = [{k: v for k, v in f.items() if k != "z"} for f in found if abs(f["z"]) >= 3.3]
        out.append({"field": field, "label": label, "groups": len(big), "compared": len(found), "stands_out": real[:4], "largest": {k: v for k, v in found[0].items() if k != "z"}})  # fmt: skip
    return out


LEDGER = (
    ("delivered", "Delivered", "The TMS reports the delivery"),
    ("awaiting", "Re-attempt booked, delivery not known", "The TMS accepted a new slot. Not a rescue yet"),
    ("changed", "Address or payment changed, no new slot", "The TMS accepted the change"),
    ("returned", "Return confirmed", "The TMS accepted the return"),
    ("stopped", "Closed without a change", "Opted out, or closed by the TMS or the desk"),
    ("desk", "With the desk", "Waiting for a person"),
    ("open", "Waiting for the customer", "Contacted, nothing agreed yet"),
    ("new", "Not contacted yet", ""),
)


def _bucket(c: dict) -> str:
    if metrics.is_delivered(c):
        return "delivered"
    if "RTO_CONFIRMED" in c["outcomes"]:
        return "returned"
    if c["booking"] and "REATTEMPT_SCHEDULED" in c["outcomes"]:
        return "awaiting"
    if metrics.is_fixed(c):
        return "changed"
    if c["state"] in (cases.OPTED_OUT, cases.CLOSED, cases.REFUSED):
        return "stopped"
    if c["needs_human"] or c["takeover"]:
        return "desk"
    return "open" if c["contacted_at"] else "new"


def ledger(rows: list[dict]) -> dict:
    """Every shipment in exactly one line, so the lines add up to the total."""
    low, high = metrics.RTO_COST_INR
    groups = defaultdict(list)
    for c in rows:
        groups[_bucket(c)].append(c)
    lines = [
        {"key": k, "label": label, "note": note, "count": len(groups[k]), "order_value": round(sum(c["amount"] or 0 for c in groups[k])), "return_cost": [len(groups[k]) * low, len(groups[k]) * high]}
        for k, label, note in LEDGER
    ]  # fmt: skip
    unresolved = sum(len(groups[k]) for k in ("desk", "open", "new"))
    accepted = sum(len(groups[k]) for k in ("awaiting", "changed"))
    known = sum(bool(c["tms_status"]) for c in rows if c["booking"])
    return {
        "total": len(rows), "lines": lines, "rate_inr": [low, high],
        "unresolved": {"count": unresolved, "return_cost": [unresolved * low, unresolved * high]},
        "accepted": {"count": accepted}, "delivered": len(groups["delivered"]), "returned": len(groups["returned"]),
        "delivery_known": known, "booked": sum(bool(c["booking"]) for c in rows),
    }  # fmt: skip


def dispute_row(c: dict) -> dict:
    d = c["dispute"]
    return {
        **{k: c[k] for k in ("awb", "source", "brand", "city", "name_masked", "language", "state", "booking")},
        "status": d["status"], "at": d["at"], "carrier": d["carrier"], "decision": d["decision"],
        "claims": [{"key": k, "text": CLAIMS[k][0]} for k in d["claims"]],
    }  # fmt: skip


def disputes(rows: list[dict]) -> dict:
    found = sorted((c for c in rows if c.get("dispute")), key=lambda c: c["dispute"]["at"], reverse=True)
    decided = Counter(
        (c["dispute"]["decision"] or {}).get("verdict") for c in found if c["dispute"]["status"] == "decided"
    )
    return {
        "rows": [dispute_row(c) for c in found[:100]], "total": len(found), "open": sum(c["dispute"]["status"] == "open" for c in found),
        "decided": [{"key": k, "label": v, "count": decided[k]} for k, v in DECISIONS.items()],
        "replied": sum(bool(c["last_customer_at"]) for c in rows),
    }  # fmt: skip


def report(scope: str) -> dict:
    rows = metrics.scoped(scope)
    return {
        "total": len(rows), "replayed": sum(c["source"] == "replay" for c in rows),
        "insights": insights(rows), "spread": spread(rows), "ledger": ledger(rows), "disputes": disputes(rows),
    }  # fmt: skip
