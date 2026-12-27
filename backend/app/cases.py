"""Case records: one per shipment, carrying the NDR, the conversation state and its summary.

Personal data (name, phone, address, message text, TMS key) is encrypted before it is stored.
"""

import itertools
import json
import logging
import re
import secrets
import threading
import time
from datetime import timedelta

from . import crypto, isolation, schedule
from .clock import IST, iso, now_ist, parse_iso, utcnow
from .config import settings
from .store import get_store

log = logging.getLogger("rescue.cases")

NEW, WAITING, COLLECTING_SLOT, COLLECTING_ADDRESS, COLLECTING_LANDMARK = (
    "NEW", "WAITING_FOR_CUSTOMER", "COLLECTING_SLOT", "COLLECTING_ADDRESS", "COLLECTING_LANDMARK",
)  # fmt: skip
CONFIRMING, ACTION_PENDING, RESOLVED, HUMAN, REFUSED, OPTED_OUT, CLOSED = (
    "CONFIRMING_ACTION", "ACTION_PENDING", "RESOLVED", "HUMAN_TAKEOVER", "REFUSED", "OPTED_OUT", "CLOSED",
)  # fmt: skip
ACTIVE = {WAITING, COLLECTING_SLOT, COLLECTING_ADDRESS, COLLECTING_LANDMARK, CONFIRMING}

DEFAULT_BRAND = {
    "tone": "formal",
    "actions": {"reattempt": True, "address": True, "prepaid": True, "rto": True},
    "languages": ["en", "hi", "hinglish", "ta"],
    "reminder_minutes": 120,
    "mode": "automated",  # shadow | assisted | automated, never looser than the pilot's own mode
    "desk_reasons": [],  # failure reasons the agent leaves to people after the first reply
    "disputes": "continue",  # continue rebooking while the desk investigates, or hand over at once
    "unclear_limit": 3,
    "voice": "off",  # off | after_silence: one call to a customer who answered neither message
}
CITY_LANGUAGE = {
    "chennai": "ta", "coimbatore": "ta",
    "delhi": "hinglish", "lucknow": "hinglish", "patna": "hinglish", "jaipur": "hinglish", "mumbai": "hinglish",
}  # fmt: skip


def seal(value: dict) -> str:
    return crypto.encrypt(json.dumps(value, ensure_ascii=False, sort_keys=True))


def unseal(token: str | None) -> dict:
    return json.loads(crypto.decrypt(token)) if token else {}


def brand(name: str) -> dict:
    saved = get_store().get("BRAND", name) or {}
    merged = {
        **DEFAULT_BRAND,
        "version": 0,
        "published_at": None,
        "published_by": None,
        **saved,
        "name": name,
    }
    merged["actions"] = {**DEFAULT_BRAND["actions"], **saved.get("actions", {})}
    return merged


def mask_name(name: str) -> str:
    parts = name.split()
    return " ".join([parts[0], *(f"{p[0]}." for p in parts[1:])]) if parts else "Customer"


def mask_phone(phone: str) -> str:
    return f"••••••{phone[-4:]}" if len(phone) >= 4 else "••••"


def address_kind(ndr: dict) -> str:
    remark = (ndr.get("courier_remark") or "").lower()
    if "pincode" in remark:
        return "pincode"
    return "landmark" if "landmark" in remark or "locate" in remark else "house"


def opening_language(ndr: dict) -> str:
    preferred = (ndr.get("customer") or {}).get("preferred_language")
    if preferred in ("en", "hi", "hinglish", "ta"):
        return preferred
    return CITY_LANGUAGE.get(((ndr.get("address") or {}).get("city") or "").lower(), "en")


def customer_id(ndr: dict, phone: str, tenant: str) -> str:
    """Who an opt-out applies to: the phone number, so STOP covers every parcel of that customer.

    It holds inside one TMS account. Every sandbox key is seeded with the same 2,000 customers, so without
    this a STOP in one account would silence another account's customer.

    NDRs made with `POST /v1/sandbox/ndr` (ids NDRS + 8 hex digits) all carry one template phone
    number, so there the shipment is the only thing that tells two test customers apart.
    """
    shared = re.fullmatch(r"NDRS[0-9A-F]{8}", str(ndr.get("ndr_id") or ""))
    return crypto.fingerprint(f"{tenant}:{ndr['awb'] if shared or not phone else phone}")


def _same_phone(phone: str) -> str:
    """ "+91 98765 43210", "09876543210" and "9876543210" are one customer."""
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 10 else phone


def record_id(awb: str, tenant: str, source: str) -> str:
    """Where a shipment is kept. The pilot account owns the plain number.

    Anyone may start an evaluation with their own TMS key, and a sandbox key opens the same shipment numbers.
    Another account therefore gets a record of its own, so it can neither read nor change a pilot conversation.
    """
    if source != "eval" or isolation.current():  # a simulated world has one account
        return awb
    if settings.tms_api_key:
        owner = crypto.fingerprint(settings.tms_api_key)
    else:
        owner = (get(awb) or {}).get("tenant", tenant)
    return awb if tenant == owner else f"{awb}~{tenant[:8]}"


def tms_awb(case: dict) -> str:
    """The number the TMS and the customer know."""
    return case["awb"].split("~")[0]


def from_ndr(ndr: dict, tms_key: str, source: str) -> dict:
    customer, address = ndr.get("customer") or {}, ndr.get("address") or {}
    phone, name = str(customer.get("phone") or ""), str(customer.get("name") or "")
    items = ndr.get("items") or []
    now = iso()
    language = opening_language(ndr)
    allowed = brand(ndr.get("brand") or "Unknown brand")["languages"]
    if language not in allowed:
        language = "en" if "en" in allowed else allowed[0]
    return {
        "awb": ndr["awb"],
        "ndr_id": ndr.get("ndr_id") or ndr["awb"],
        "conversation_id": secrets.token_hex(16),
        "source": source,  # ops | eval | replay
        "tenant": crypto.fingerprint(tms_key),
        "brand": ndr.get("brand") or "Unknown brand",
        "reason": ndr.get("reason_code") or "OTHER",
        "remark": ndr.get("courier_remark") or "",
        "attempt_no": int(ndr.get("attempt_no") or 1),
        "attempted_at": ndr.get("attempted_at"),
        "payment_mode": str(ndr.get("payment_mode") or "COD").upper().removesuffix("_PENDING"),
        "amount": ndr.get("cod_amount") or 0,
        "item": (items[0].get("name") if items else None) or "parcel",
        "city": address.get("city") or "",
        "pincode": str(address.get("pincode") or ""),
        "name_masked": mask_name(name),
        "phone_masked": mask_phone(phone),
        "customer_id": customer_id(ndr, _same_phone(phone), crypto.fingerprint(tms_key)),
        # The number exactly as the TMS wrote it, which is how a STOP was filed before 27 December 2026.
        "customer_as_written": customer_id(ndr, phone, crypto.fingerprint(tms_key)),
        "private": seal({"name": name, "phone": phone, "address": address}),
        "tms_key": crypto.encrypt(tms_key),
        "language": language,
        "language_confirmed": False,
        "state": NEW,
        "pending": None,
        "outcomes": [],
        "booking": None,
        "flags": {},
        "unclear_count": 0,
        "takeover": None,
        "needs_human": None,
        "unread": 0,
        "contacted_at": None,
        "last_customer_at": None,
        "last_message_at": None,
        "next_reminder_at": None,
        "reminder_sent_at": None,
        "handoff_at": None,
        "resolved_at": None,
        "tms_status": None,
        "first_customer_at": None,
        "turns": 0,
        "llm_calls": 0,
        "llm_failed": 0,
        "llm_cost_inr": 0.0,
        "messages_out": 0,
        "created_at": now,
        "updated_at": now,
    }


def api_key(case: dict) -> str:
    return crypto.decrypt(case["tms_key"])


def private(case: dict) -> dict:
    return unseal(case["private"])


# Persistence --------------------------------------------------------------------------------


def get(awb: str) -> dict | None:
    return get_store().get("CASE", awb)


def by_conversation(conversation_id: str) -> dict | None:
    link = get_store().get("CONV", conversation_id)
    return get(link["awb"]) if link else None


def save(case: dict) -> None:
    case["updated_at"] = iso()
    get_store().put("CASE", case["awb"], case)
    _cache_put(case)


def create(case: dict) -> bool:
    if not get_store().put_if_absent("CASE", case["awb"], case):
        return False
    link(case)
    _cache_put(case)
    return True


def link(case: dict) -> None:
    get_store().put("CONV", case["conversation_id"], {"awb": case["awb"], "ndr_id": case["ndr_id"]})


def replaced(conversation_id: str, case: dict) -> bool:
    """Did this link belong to an earlier failed delivery of the same shipment?"""
    link = get_store().get("CONV", conversation_id) or {}
    return link.get("ndr_id", case["ndr_id"]) != case["ndr_id"]


_cache: dict = {"at": 0.0, "cases": {}}
_cache_lock = threading.Lock()


def _cache_put(case: dict) -> None:
    if isolation.current():
        return
    with _cache_lock:
        if _cache["at"]:
            _cache["cases"][case["awb"]] = json.loads(json.dumps(case))


def all_cases(max_age_s: float = 4) -> list[dict]:
    """Every case. Cached for a few seconds because the console polls and the table is small.
    May be a second old: whoever acts on a case reads it again under its lock."""
    if isolation.current():
        return get_store().query("CASE")
    if time.monotonic() - _cache["at"] > max_age_s or not _cache["at"]:
        rows = {c["awb"]: c for c in get_store().query("CASE", fresh=False)}
        with _cache_lock:
            _cache.update(at=time.monotonic(), cases=rows)
    return list(_cache["cases"].values())


def reset_cache() -> None:
    _cache.update(at=0.0, cases={})


# Opt-out is per customer, not per shipment --------------------------------------------------------


def opted_out(case: dict) -> bool:
    if case["state"] == OPTED_OUT or get_store().get("OPTOUT", case["customer_id"]):
        return True
    before = case.get("customer_as_written") or case["customer_id"]
    return before != case["customer_id"] and get_store().get("OPTOUT", before) is not None


def record_opt_out(case: dict) -> None:
    for customer in {case["customer_id"], case.get("customer_as_written") or case["customer_id"]}:
        get_store().put_if_absent("OPTOUT", customer, {"awb": case["awb"], "at": iso()})


# Messages and timeline ------------------------------------------------------------------------------

_seq = itertools.count()


def _sort_key() -> str:
    return f"{time.time_ns():020d}-{next(_seq) % 10000:04d}"


def add_message(case: dict, sender: str, text: str, **extra) -> dict | None:
    """Store a message. This is the single outbound gate, so opt-out is enforced here."""
    if sender != "customer" and opted_out(case) and not extra.pop("opt_out_receipt", False):
        event(case, "system", "message_blocked", "Message not sent: customer has opted out")
        return None
    extra.pop("opt_out_receipt", None)
    key = _sort_key()
    msg = {
        "id": key,
        "sender": sender,
        "at": iso(),
        "language": case["language"],
        "text": crypto.encrypt(text),
        **({"channel": "call"} if case.get("channel") == "call" else {}),
        **extra,
    }
    get_store().put(f"MSG#{case['conversation_id']}", key, msg)
    case["last_message_at"] = msg["at"]
    if sender == "customer":
        case["last_customer_at"] = msg["at"]
        case["first_customer_at"] = case.get("first_customer_at") or msg["at"]
    else:
        case["messages_out"] += 1
    return {**msg, "text": text}


def messages(case: dict, after: str = "") -> list[dict]:
    rows = get_store().query(f"MSG#{case['conversation_id']}")
    return [{**m, "text": crypto.decrypt(m["text"])} for m in rows if m["id"] > after]


def event(case: dict, actor: str, kind: str, title: str, at: str | None = None, **data) -> None:
    """actor: customer | agent | human | tms | system. Never put raw customer text in here."""
    key = _sort_key()
    data = {k: v for k, v in data.items() if v not in (None, "", [])}
    get_store().put(
        f"EVT#{case['awb']}",
        key,
        {"id": key, "at": at or iso(), "actor": actor, "type": kind, "title": title, "data": data},
    )


def timeline(awb: str) -> list[dict]:
    return get_store().query(f"EVT#{awb}")


# Triage: a transparent score, with the reasons that produced it ----------------------------------------


def is_delivered(case: dict) -> bool:
    return (case["tms_status"] or "").strip().lower() == "delivered"  # not "undelivered", not "rto_delivered"


# Where a shipment stands, and the one queue tab that lists it. Every count in the desk comes from here.
TAB = {
    "desk": "desk",
    "unconfirmed": "tms",
    "booked": "resolved",
    "returned": "returned",
    "new": "waiting",
    "no_reply": "waiting",
    "talking": "waiting",
    "changed": "waiting",
    "delivered": "closed",
    "opted_out": "closed",
    "closed": "closed",
}


def status(case: dict) -> str:
    """One word for each shipment. A person being needed wins over everything the agent has already done."""
    if case["needs_human"] or case["takeover"]:
        return "desk"
    if is_delivered(case):
        return "delivered"
    if case["state"] == ACTION_PENDING:
        return "unconfirmed"
    if case["state"] == REFUSED or "RTO_CONFIRMED" in case["outcomes"]:
        return "returned"
    if case["booking"]:
        return "booked"
    if case["state"] in (OPTED_OUT, CLOSED):
        return case["state"].lower()
    if case["outcomes"]:
        return "changed"  # address or payment accepted, but nobody has a delivery time yet
    if not case["contacted_at"]:
        return "new"
    return "talking" if case["last_customer_at"] else "no_reply"


def tab(case: dict) -> str:
    """A delivered shipment stays with the resolved ones when we booked the slot."""
    now = status(case)
    return "resolved" if now == "delivered" and case["booking"] else TAB[now]


def is_done(case: dict) -> bool:
    return tab(case) in ("resolved", "returned", "closed")


def waiting_since(case: dict) -> str | None:
    """When the customer wrote the message that nobody has answered. None when nobody is waiting."""
    return case["last_customer_at"] if case["unread"] and not is_done(case) else None


def next_step(case: dict) -> str:
    state = case["state"]
    again = parse_iso(case.get("call_again_at"))
    if case["needs_human"] and again:
        return f"Call again {again.astimezone(IST):%-d %b, %H:%M}"
    if case["needs_human"]:
        return case["needs_human"]["action"]
    if case["takeover"]:
        return "Reply to customer" if case["unread"] else "Finish, then hand back"
    if is_done(case) and dispute_open(case):
        return "Decide the dispute"
    if state in ACTIVE and not case["last_customer_at"]:
        if case["reminder_sent_at"]:
            return "Goes to the desk if no reply"
        return "Agent waits for address" if state == COLLECTING_ADDRESS else "Agent waits for a reply"
    return {
        NEW: "Send first message",
        WAITING: "Agent waits for a reply",
        COLLECTING_SLOT: "Get day and slot",
        COLLECTING_ADDRESS: "Get address",
        COLLECTING_LANDMARK: "Get landmark",
        CONFIRMING: "Get customer's yes",
        ACTION_PENDING: "Retry TMS write",
        RESOLVED: "Courier run" if case["booking"] else "Get day and slot",
        REFUSED: "None, returning",
        OPTED_OUT: "None, do not contact",
        CLOSED: "None",
    }.get(state, "Review")


def priority(case: dict) -> dict:
    """An additive score from recorded facts, each with its points. It ranks work; it predicts nothing."""
    if is_done(case):
        if not dispute_open(case):
            return {"score": 0, "level": "none", "reasons": []}
        still = {"points": 15, "text": "Customer disputes the courier's reason"}
        return {"score": 15, "level": "low", "reasons": [still]}
    again = parse_iso(case.get("call_again_at"))
    if again and again > utcnow():
        text = f"Call again at {again.astimezone(IST):%-d %b, %H:%M}"
        return {"score": 1, "level": "low", "reasons": [{"points": 1, "text": text}]}
    reasons = []

    def add(points: int, text: str) -> None:
        reasons.append({"points": points, "text": text})

    waiting = parse_iso(case["last_customer_at"]) if case["unread"] else None
    if case["needs_human"]:
        add(40, case["needs_human"]["reason"])
    if waiting and (case["needs_human"] or case["takeover"]):
        minutes = int((utcnow() - waiting) / timedelta(minutes=1))
        add(25 if minutes >= 15 else 15, f"Customer has waited {_span(minutes)} for an answer")
    if case["state"] == ACTION_PENDING:
        add(30, "TMS has not confirmed the change")
    want = (case["pending"] or {}).get("reattempt") or {}
    if want.get("date") and want.get("slot") and not is_done(case):
        left = schedule.minutes_left(want["date"], want["slot"], now_ist())
        if left is not None and left <= 360:
            add(
                20,
                f"The slot they asked for closes in {_span(left)}"
                if left > 0
                else "The slot they asked for has closed",
            )
    if dispute_open(case):
        add(15, "Customer disputes the courier's reason")
    if case["attempt_no"] >= 2:
        add(20, f"Attempt {case['attempt_no']} has already failed")
    if case["reason"] == "ADDRESS_ISSUE" and "ADDRESS_UPDATED" not in case["outcomes"]:
        add(10, "Another attempt will fail until the address is fixed")
    if case["reason"] == "CUSTOMER_REFUSED":
        add(5, "Customer refused at the door")
    if case["state"] == CONFIRMING:
        add(10, "Only the customer's yes is missing")
    if failed := parse_iso(case["attempted_at"]):
        hours = (utcnow() - failed) / timedelta(hours=1)
        if hours >= 24:
            add(15, "Over 24 hours since the failed attempt")
        elif hours >= 2:
            add(8, "Over 2 hours since the failed attempt")
    if (case["amount"] or 0) >= 1500:
        add(5, "Order value of ₹1,500 or more")
    reasons.sort(key=lambda r: -r["points"])
    score = sum(r["points"] for r in reasons)
    return {
        "score": score,
        "level": "high" if score >= 60 else "medium" if score >= 30 else "low",
        "reasons": reasons,
    }


def dispute_open(case: dict) -> bool:
    return (case.get("dispute") or {}).get("status") == "open"


def _span(minutes: int) -> str:
    return f"{minutes} min" if minutes < 90 else f"{minutes // 60} h"


def today_ist():
    return now_ist().date()
