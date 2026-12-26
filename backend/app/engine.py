"""Conversation state machine.

Understanding (rules, then optionally an LLM) proposes; this module decides. Nothing is
written to the TMS until the customer has seen the exact change and said yes, and nothing is
called done until the TMS accepted it.
"""

import logging
import re
import secrets
from datetime import date, timedelta

from . import actions, cases, llm, nlu, schedule
from .cases import (
    ACTION_PENDING,
    CLOSED,
    COLLECTING_ADDRESS,
    COLLECTING_LANDMARK,
    COLLECTING_SLOT,
    CONFIRMING,
    HUMAN,
    NEW,
    OPTED_OUT,
    REFUSED,
    RESOLVED,
    WAITING,
)  # fmt: skip
from .clock import iso, now_ist, parse_iso, utcnow
from .copy import LANG_NAMES, SLOTS, day_label, join_or, say
from .store import get_store, lock
from .tms import TMSClient, TMSRejected, TMSUnavailable, rows, unwrap

log = logging.getLogger("rescue.engine")

EXPECTING = {COLLECTING_ADDRESS: "address", COLLECTING_LANDMARK: "landmark"}
OUTCOME = {
    "reattempt": "REATTEMPT_SCHEDULED",
    "address": "ADDRESS_UPDATED",
    "prepaid": "PREPAID_REQUESTED",
    "rto": "RTO_CONFIRMED",
}


# How a "warm" brand greets: by first name.
GREET = {
    "en": ("Hello,", "Hello {name},"),
    "hi": ("नमस्ते,", "नमस्ते {name} जी,"),
    "hinglish": ("Namaste,", "Namaste {name} ji,"),
    "ta": ("வணக்கம்,", "வணக்கம் {name},"),
}

# Outbound ------------------------------------------------------------------------------------


def _send(case: dict, text: str, **extra) -> list[dict]:
    msg = cases.add_message(case, "agent", text, **extra)
    return [msg] if msg else []


def _question(case: dict) -> str:
    """The open question for this case, in the customer's language."""
    lang = case["language"]
    pending = case["pending"] or {}
    if case["state"] == CONFIRMING:
        return say("confirm_rto", lang) if pending.get("rto") else say("confirm_tail", lang)
    if case["state"] == COLLECTING_LANDMARK:
        return say("ask_landmark", lang)
    if case["outcomes"]:
        return ""
    if case["reason"] == "ADDRESS_ISSUE" or case["state"] == COLLECTING_ADDRESS:
        return say("ask_address", lang)
    if case["reason"] == "COD_NOT_READY" and cases.brand(case["brand"])["actions"]["prepaid"]:
        return say("q_cod", lang)
    if case["reason"] == "CUSTOMER_REFUSED":
        return say("q_refused", lang)
    return say("q_when", lang)


def _opening(case: dict) -> str:
    key = {
        "ADDRESS_ISSUE": "open_address_" + cases.address_kind({"courier_remark": case["remark"]}),
        "COD_NOT_READY": "open_cod",
        "CUSTOMER_REFUSED": "open_not_ordered" if "not ordered" in case["remark"].lower() else "open_refused",
        "FUTURE_DELIVERY_REQUESTED": "open_future",
    }.get(case["reason"], "open_unreachable")
    lang = case["language"]
    hello = say("hello", lang, brand=case["brand"], item=case["item"])
    first_name = (cases.private(case).get("name") or "").split(" ")[0]
    if first_name and cases.brand(case["brand"])["tone"] == "warm":
        hello = hello.replace(*GREET[lang], 1).format(name=first_name)
    parts = (
        hello,
        say(key, lang, amount=case["amount"]),
        say("stop_hint", lang),
    )
    return "\n\n".join(parts)


def restart(case: dict) -> list[dict]:
    """Open a new conversation on a case that already had one, keeping everything already recorded."""
    with lock(case["awb"]):
        case.update(cases.get(case["awb"]))
        case["conversation_id"] = secrets.token_hex(16)
        cases.link(case)
        cases.save(case)
        if cases.opted_out(case):
            return []
        lang = case["language"]
        if case["state"] == ACTION_PENDING:
            text = say("pending", lang)
        elif case["booking"]:
            text = _booked_text(case)
        elif "RTO_CONFIRMED" in case["outcomes"]:
            text = say("rto_already", lang)
        else:
            case.update(state=NEW, pending=None, needs_human=None, takeover=None, unclear_count=0, flags={})
            case.update(last_customer_at=None, reminder_sent_at=None, handoff_at=None, unread=0)
            cases.save(case)
            return start(case)
        sent = _send(case, text)
        cases.save(case)
        return sent


def start(case: dict) -> list[dict]:
    """First contact. Safe to call twice: the second call does nothing."""
    with lock(case["awb"]):
        case.update(cases.get(case["awb"]) or case)
        if case["state"] == CLOSED and not case["contacted_at"]:
            case["contacted_at"] = iso()
            sent = _send(case, say("already_closed", case["language"]))
            cases.save(case)
            return sent
        if case["state"] != NEW:
            return []
        if cases.opted_out(case):
            case["state"] = OPTED_OUT
            cases.event(case, "system", "opted_out", "Not contacted: customer opted out earlier")
            cases.save(case)
            return []
        sent = _send(case, _opening(case))
        case["state"] = COLLECTING_ADDRESS if case["reason"] == "ADDRESS_ISSUE" else WAITING
        case["contacted_at"] = iso()
        minutes = cases.brand(case["brand"])["reminder_minutes"]
        case["next_reminder_at"] = iso(utcnow() + timedelta(minutes=minutes))
        cases.event(case, "agent", "contacted", f"First message sent in {LANG_NAMES[case['language']]}")
        cases.save(case)
        return sent


# Inbound -------------------------------------------------------------------------------------


def handle(awb: str, text: str) -> list[dict]:
    """Process one customer message to completion and return the replies."""
    with lock(awb):
        case = cases.get(awb)
        cases.add_message(case, "customer", text)
        case["next_reminder_at"] = None
        case["handoff_at"] = None
        case["unread"] += 1
        cases.event(case, "customer", "customer_replied", "Customer replied")

        if cases.opted_out(case):
            cases.save(case)
            return []

        reading = _understand(case, text)
        if case["takeover"] and not reading.has("opt_out"):
            cases.event(case, "agent", "paused", "Automation paused: operator has this conversation")
            cases.save(case)
            return []

        before = case["state"]
        try:
            replies = _decide(case, reading)
        except Exception:
            # Whatever broke, the customer gets a person instead of silence.
            log.exception("could not decide a reply")
            replies = _escalate(case, "Internal error while handling a message", "Read the chat and reply")
        if not case["takeover"] and not case["needs_human"]:
            case["unread"] = 0
        if case["state"] != before:
            cases.event(
                case,
                "agent",
                "state",
                f"Moved to {case['state'].replace('_', ' ').lower()}",
                state=case["state"],
            )
        cases.save(case)
        return [m for text_out in replies for m in _send_reply(case, text_out)]


def _send_reply(case: dict, reply) -> list[dict]:
    text, extra = reply if isinstance(reply, tuple) else (reply, {})
    sent = _send(case, text, **extra)
    cases.save(case)
    return sent


def _understand(case: dict, text: str) -> nlu.Understanding:
    today = now_ist().date()
    expecting = EXPECTING.get(case["state"])
    draft = (case["pending"] or {}).get("address")
    if draft and case["state"] in (COLLECTING_ADDRESS, CONFIRMING):
        known = cases.unseal(draft)
        if case["state"] == COLLECTING_ADDRESS and known.get("line1") and not known.get("pincode"):
            expecting = "pincode"
        elif case["state"] == CONFIRMING:
            expecting = None
    reading = nlu.understand(text, today, expecting)

    # Second opinion only when rules are unsure, and never on a message that may hold an address.
    if reading.confidence < 0.6 and not reading.has_address and expecting not in ("address", "pincode"):
        private = cases.private(case)
        address = private.get("address") or {}
        safe = nlu.redact(
            text, [private.get("name", ""), address.get("line1", ""), address.get("landmark", "")], reading
        )
        opinion, usage = llm.second_opinion(safe, today, _question(case))
        if usage.input_tokens:
            case["llm_calls"] += 1
            case["llm_cost_inr"] = round(case["llm_cost_inr"] + usage.cost_inr, 6)
        if opinion:
            opinion.language = reading.language or opinion.language
            reading = opinion

    allowed = cases.brand(case["brand"])["languages"]
    if reading.language in allowed and reading.language != case["language"]:
        case["language"] = reading.language
        cases.event(case, "agent", "language", f"Switched to {LANG_NAMES[reading.language]}")
    if reading.language:
        case["language_confirmed"] = True
    cases.event(case, "agent", "understood", _describe(reading), **reading.public())
    return reading


def _describe(u: nlu.Understanding) -> str:
    names = {
        "opt_out": "asked to stop messages", "refuse": "does not want the parcel", "not_ordered": "says they did not order",
        "address": "gave address details", "change_address": "address needs correcting", "reattempt": "wants a new delivery time",
        "prepaid": "wants to pay online", "paid_claim": "says they already paid", "human": "asked for a person",
        "promise": "asked for a discount or refund", "abuse": "angry message", "off_topic": "off topic", "status": "asked about the order",
        "amount": "asked for the amount", "identity": "asked who we are", "no_cash": "has no cash ready", "wants": "still wants the parcel", "yes": "said yes",
        "no": "said no", "thanks": "said thanks", "greeting": "said hello",
    }  # fmt: skip
    top = [names[i] for i in names if i in u.intents][:2]
    return "Customer " + " and ".join(top) if top else "Message not understood"


# Decisions -------------------------------------------------------------------------------------


def _decide(case: dict, u: nlu.Understanding) -> list:
    lang = case["language"]
    allowed = cases.brand(case["brand"])["actions"]
    pending = case["pending"] or {}

    if u.has("opt_out"):
        return _opt_out(case)

    if case["state"] == ACTION_PENDING:
        return [say("pending", lang)]
    if "RTO_CONFIRMED" in case["outcomes"]:
        if u.has("human", "reattempt", "wants", "address", "prepaid", "paid_claim"):
            return _escalate(
                case, "Customer wrote after confirming a return", "Check if return can be stopped"
            )
        return [say("thanks" if u.has("thanks") else "rto_already", lang)]
    if case["state"] == CLOSED and "ABUSE" not in case["flags"]:
        if u.has("human", "reattempt", "address", "refuse", "prepaid", "not_ordered", "wants"):
            return _escalate(case, "Customer replied on a closed NDR", "Review request")
        return [say("already_closed", lang)]

    confirming = case["state"] == CONFIRMING
    new_info = u.has("address", "reattempt")

    if u.has("paid_claim"):
        return _escalate(case, "Customer says they have paid", "Check payment", "paid_claim")

    # Answers to "is this correct?"
    if confirming and not new_info:
        if pending.get("rto") and (
            u.has("yes", "refuse", "not_ordered") and not u.has("no") or u.has("refuse", "not_ordered")
        ):
            return _execute(case)
        if u.has("yes") and not u.has(
            "no", "refuse", "not_ordered", "prepaid", "human", "promise", "off_topic"
        ):
            return _execute(case)
        if u.has("prepaid") and pending.get("prepaid"):
            return _execute(case)
        if (u.has("no") or u.has("change_address")) and not u.has(
            "refuse", "not_ordered", "prepaid", "human", "promise", "wants"
        ):
            return _change_mind(case, u)
        if pending.get("rto") and u.has("wants"):
            return _change_mind(case, u)

    if u.has("human") and not new_info and not u.has("refuse", "not_ordered", "prepaid"):
        return _escalate(case, "Customer asked for a person", "Call or reply to customer")

    if u.has("refuse") and not new_info:
        return _refuse(case, "Customer does not want the parcel", allowed)
    if u.has("not_ordered") and not new_info:
        first_time = "denied_order" not in case["flags"]
        case["flags"]["denied_order"] = True
        if first_time:
            return _ask(case, WAITING, say("clarify_not_ordered", lang))
        return _refuse(case, "Customer says they did not order it", allowed)

    if u.has("prepaid"):
        if case["payment_mode"] == "PREPAID":
            return [say("prepaid_already", lang) + _follow_up(case)]
        if not allowed["prepaid"]:
            return _ask(case, COLLECTING_SLOT, say("prepaid_not_allowed", lang) + " " + say("q_when", lang))
        pending = _merge(case, prepaid=True)

    if new_info or u.has("prepaid"):
        blocked = [
            k
            for k, asked in (("address", u.has("address")), ("reattempt", u.has("reattempt")))
            if asked and not allowed[k]
        ]
        if blocked:
            return _escalate(
                case, f"Brand rules leave this to the desk: {', '.join(blocked)}", "Handle the request"
            )
        if u.has("address") and allowed["address"]:
            _merge_address(case, u)
        if u.has("reattempt") and allowed["reattempt"]:
            slot_info = {k: v for k, v in (("date", u.date), ("slot", u.slot)) if v}
            if case["booking"]:
                return _booked_again(case, slot_info)
            _merge(case, reattempt={**((case["pending"] or {}).get("reattempt") or {}), **slot_info})
        case["unclear_count"] = 0
        return _advance(case)

    if (
        u.has("no_cash")
        and not u.has("promise")
        and case["payment_mode"] != "PREPAID"
        and allowed["prepaid"]
        and not case["booking"]
    ):
        return _ask(case, WAITING, say("q_cod", lang))
    if u.has("change_address"):
        return _ask(case, COLLECTING_ADDRESS, say("ask_address", lang))
    if u.has("promise"):
        cases.event(case, "agent", "guardrail", "No discount or refund offered")
        return [say("no_promise", lang)]
    if u.has("abuse"):
        case["state"], case["pending"] = CLOSED, None
        case["flags"]["ABUSE"] = True
        case["resolved_at"] = None
        cases.event(case, "agent", "closed", "Closed politely after an angry message, nothing written to TMS")
        return [say("abuse_close", lang)]
    if u.has("wants"):
        case["flags"].pop("ABUSE", None)
        if case["booking"]:
            return [_booked_text(case)]
        if (case["pending"] or {}).get("address") or (
            case["reason"] == "ADDRESS_ISSUE" and not case["outcomes"]
        ):
            return _ask(case, COLLECTING_ADDRESS, say("ask_address", lang))
        return _ask(case, COLLECTING_SLOT, say("ask_when", lang, days=_days(lang)))
    if u.has("status"):
        return [_status(case)]
    if u.has("amount"):
        return [_status(case)]
    if u.has("identity"):
        return [say("identity", lang, brand=case["brand"], question=_question(case)).strip()]
    if u.has("off_topic"):
        cases.event(case, "agent", "guardrail", "Steered back to the delivery")
        return [say("off_topic", lang, question=_question(case)).strip()]
    if u.has("thanks") or (case["state"] in (RESOLVED, REFUSED) and u.has("yes", "no")):
        if case["booking"]:
            return [_booked_text(case)]
        return [say("thanks", lang)]
    if u.has("yes") and case["state"] in (WAITING, COLLECTING_SLOT) and case["reason"] != "ADDRESS_ISSUE":
        return _ask(case, COLLECTING_SLOT, say("ask_when", lang, days=_days(lang)))
    if u.has("no") and case["state"] == WAITING and case["reason"] == "CUSTOMER_REFUSED":
        return _refuse(case, "Customer does not want the parcel", allowed)
    if u.has("no") and case["state"] == COLLECTING_SLOT and case["outcomes"]:
        case["state"] = RESOLVED
        return [say("thanks", lang)]
    if u.has("greeting"):
        return [_question(case) or _booked_text(case)]

    case["unclear_count"] += 1
    if case["unclear_count"] >= 3:
        return _escalate(case, "Could not understand three messages", "Read the chat and reply")
    question = _question(case)
    if confirming and not pending.get("rto"):
        return [say("unclear", lang, question="").strip() + "\n\n" + _summary(case)]
    return [say("unclear", lang, question=question).strip()]


def _merge(case: dict, **parts) -> dict:
    pending = {k: v for k, v in (case["pending"] or {}).items() if k != "rto"}
    pending.update(parts)
    case["pending"] = pending
    case["flags"].pop("ABUSE", None)
    return pending


def _merge_address(case: dict, u: nlu.Understanding) -> None:
    draft = cases.unseal((case["pending"] or {}).get("address"))
    for name in ("line1", "landmark"):
        if value := getattr(u, name):
            draft[name] = value
    if u.no_landmark:
        draft["landmark"] = ""
    if u.pincode:
        draft["pincode"], draft["bad"] = u.pincode, None
        draft.pop("city", None)
    elif u.bad_pincode:
        draft["bad"] = u.bad_pincode
        draft.pop("pincode", None)
    _merge(case, address=cases.seal(draft))


def _ask(case: dict, state: str, text: str) -> list[str]:
    case["state"] = state
    return [text]


def _refuse(case: dict, reason: str, allowed: dict) -> list:
    if case["booking"]:
        return _booked_again(case, {"cancel": True})
    if not allowed["rto"]:
        return _escalate(case, reason, "Brand requires a person to approve returns")
    case["pending"] = {"rto": reason}
    return _ask(case, CONFIRMING, say("confirm_rto", case["language"]))


def _change_mind(case: dict, u: nlu.Understanding) -> list[str]:
    lang, pending = case["language"], case["pending"] or {}
    case["pending"] = None
    if pending.get("rto"):
        case["flags"].pop("denied_order", None)
        return _ask(case, COLLECTING_SLOT, say("ask_when", lang, days=_days(lang)))
    state = COLLECTING_ADDRESS if pending.get("address") or u.has("change_address") else COLLECTING_SLOT
    question = (
        say("ask_address", lang) if state == COLLECTING_ADDRESS else say("ask_when", lang, days=_days(lang))
    )
    return _ask(case, state, say("what_change", lang) + " " + question)


def _booked_text(case: dict) -> str:
    booking, lang = case["booking"], case["language"]
    if not booking:
        return say("thanks", lang)
    return say(
        "already_booked",
        lang,
        day=day_label(date.fromisoformat(booking["date"]), lang),
        slot=SLOTS[lang][booking["slot"]],
    )


def _booked_again(case: dict, wanted: dict) -> list:
    """The customer wants something else after a booking exists. Never send a second re-attempt."""
    booking, lang = case["booking"], case["language"]
    if not wanted.get("cancel") and all(booking.get(k) == v for k, v in wanted.items()):
        return [_booked_text(case)]
    wants = "return instead" if wanted.get("cancel") else " ".join(str(v) for v in wanted.values())
    text = say(
        "change_booked",
        lang,
        day=day_label(date.fromisoformat(booking["date"]), lang),
        slot=SLOTS[lang][booking["slot"]],
    )
    return _escalate(
        case, f"Wants to change a booked attempt ({wants})", "Change booking with the courier hub", text=text
    )


def _escalate(case: dict, reason: str, action: str, key: str = "human", text: str | None = None) -> list[str]:
    case["needs_human"] = {"reason": reason, "action": action, "at": iso()}
    case["unread"] = max(case["unread"], 1)
    cases.event(case, "agent", "escalated", "Handed to the desk", detail=reason)
    return [text or say(key, case["language"])]


def _opt_out(case: dict) -> list:
    # Our own record first: we stop messaging even if the TMS is down.
    cases.record_opt_out(case)
    if case["state"] != ACTION_PENDING:
        case["pending"] = None  # a change they already confirmed is still finished, silently
    case["state"], case["needs_human"] = OPTED_OUT, None
    case["resolved_at"] = case["resolved_at"] or iso()
    cases.event(case, "customer", "opted_out", "Customer opted out of messages")
    actions.perform(case, "opt_out", {}, actor="agent")
    return [(say("opt_out_done", case["language"]), {"opt_out_receipt": True})]


def _status(case: dict) -> str:
    question = _booked_text(case) if case["booking"] else _question(case)
    return say(
        "status", case["language"], brand=case["brand"], item=case["item"], amount=case["amount"], question=question
    ).strip()  # fmt: skip


def _days(lang: str, slot: str | None = None) -> str:
    return join_or([day_label(d, lang) for d in schedule.bookable_days(now_ist(), slot)], lang)


# Collect, validate, confirm ---------------------------------------------------------------------------


def _advance(case: dict) -> list[str]:
    """Work out what is still missing for the pending change. When nothing is, ask for a yes."""
    lang, pending = case["language"], case["pending"] or {}
    note = ""

    if pending.get("address"):
        problem = _check_address(case, pending)
        if problem:
            return problem

    if want := pending.get("reattempt"):
        now, slot = now_ist(), want.get("slot")
        if not want.get("date"):
            return _ask(
                case, COLLECTING_SLOT, say("ask_day", lang, slot=SLOTS[lang][slot], days=_days(lang, slot))
            )
        verdict = schedule.check(date.fromisoformat(want["date"]), slot, now)
        if not verdict.ok:
            cases.event(
                case,
                "agent",
                "slot_checked",
                "Requested time cannot be booked",
                detail=verdict.problem,
                date=want["date"],
            )
            note = say(verdict.problem, lang)
            want["date"] = verdict.suggestion.isoformat()
        if not slot:
            day = date.fromisoformat(want["date"])
            open_slots = [SLOTS[lang][s] for s in schedule.SLOTS if schedule.is_bookable(day, s, now)]
            text = say("ask_slot", lang, day=day_label(day, lang), slots=join_or(open_slots, lang))
            return _ask(case, COLLECTING_SLOT, f"{note} {text}".strip())
        if verdict.ok:
            cases.event(
                case, "agent", "slot_checked", "Requested time is bookable", detail=f"{want['date']}, {slot}"
            )

    return _ask(case, CONFIRMING, f"{note}\n\n{_summary(case)}".strip())


def _summary(case: dict) -> str:
    lang, pending = case["language"], case["pending"] or {}
    lines = [say("confirm_head", lang)]
    if pending.get("address"):
        a = cases.unseal(pending["address"])
        city = a.get("city") or ""
        full = (
            a["line1"]
            if city and city.lower() in a["line1"].lower()
            else ", ".join(p for p in (a["line1"], city) if p)
        )
        lines.append("• " + say("li_address", lang, address=f"{full} {a['pincode']}"))
        if a.get("landmark"):
            lines.append("• " + say("li_landmark", lang, landmark=a["landmark"]))
    if pending.get("prepaid"):
        lines.append("• " + say("li_prepaid", lang))
    if want := pending.get("reattempt"):
        day = day_label(date.fromisoformat(want["date"]), lang)
        lines.append("• " + say("li_reattempt", lang, day=day, slot=SLOTS[lang][want["slot"]]))
    return "\n".join(lines) + "\n" + say("confirm_tail", lang)


def _check_address(case: dict, pending: dict) -> list[str] | None:
    """Fill what we may, ask for the rest, and check the pincode with the TMS before confirming."""
    lang = case["language"]
    draft = cases.unseal(pending["address"])
    on_file = cases.private(case).get("address") or {}
    kind = (
        cases.address_kind({"courier_remark": case["remark"]})
        if case["reason"] == "ADDRESS_ISSUE"
        else "house"
    )

    def store(**changes) -> None:
        draft.update(changes)
        pending["address"] = cases.seal(draft)

    if draft.get("bad"):
        cases.event(case, "agent", "address_checked", "Pincode rejected: it must have 6 digits")
        return _ask(case, COLLECTING_ADDRESS, say("bad_pincode", lang, pincode=draft["bad"]))
    if not draft.get("line1"):
        # The address on file is only good enough when the house number was not the problem.
        if kind != "house" and re.search(r"\d", on_file.get("line1", "")):
            store(line1=on_file["line1"])
        else:
            return _ask(case, COLLECTING_ADDRESS, say("ask_house", lang))
    if not draft.get("pincode"):
        if (
            kind == "landmark"
            and not draft.get("asked_pin")
            and on_file.get("pincode")
            and draft["line1"] == on_file.get("line1")
        ):
            store(pincode=str(on_file["pincode"]))
        else:
            store(asked_pin=True)
            return _ask(case, COLLECTING_ADDRESS, say("ask_pincode", lang))

    if not draft.get("city") or draft.get("checked") != draft["pincode"]:
        try:
            info = pincode_info(case, draft["pincode"])
        except TMSUnavailable:
            cases.event(case, "tms", "tms_no_answer", "Pincode check did not answer")
            return _escalate(
                case,
                "Pincode could not be checked",
                "Check pincode, then update address",
                "pincode_check_down",
            )
        cases.event(
            case, "tms", "address_checked",
            f"Pincode {draft['pincode']} is {'serviceable' if info['serviceable'] else 'not serviceable'}",
        )  # fmt: skip
        if not info["serviceable"]:
            bad = draft.pop("pincode")
            store()
            return _ask(case, COLLECTING_ADDRESS, say("unserviceable", lang, pincode=bad))
        store(city=info["city"] or case["city"], checked=draft["pincode"])

    if draft.get("landmark") is None:
        return _ask(case, COLLECTING_LANDMARK, say("ask_landmark", lang))
    return None


def pincode_info(case: dict, pincode: str) -> dict:
    cached = get_store().get("PIN", pincode)
    if cached and (utcnow() - parse_iso(cached["at"])) < timedelta(hours=24):
        return cached
    try:
        body = unwrap(TMSClient(cases.api_key(case)).pincode(pincode).body)
        ok = next(
            (body[k] for k in ("serviceable", "is_serviceable", "servicable", "active") if k in body), True
        )
        info = {
            "serviceable": ok is True or str(ok).lower() == "true",
            "city": body.get("city") or body.get("district"),
        }
    except TMSRejected as exc:
        if exc.status in (401, 403):
            raise TMSUnavailable("TMS refused the key", exc.attempts, False) from exc
        info = {"serviceable": False, "city": None}
    info["at"] = iso()
    get_store().put("PIN", pincode, info)
    return info


# Execute ------------------------------------------------------------------------------------------------


def _payload(case: dict, kind: str) -> dict:
    pending = case["pending"]
    if kind == "address":
        a = cases.unseal(pending["address"])
        return {
            "line1": a["line1"],
            "landmark": a.get("landmark") or "",
            "city": a["city"],
            "pincode": a["pincode"],
        }
    if kind == "reattempt":
        want = pending["reattempt"]
        note = want.get("note") or "Customer confirmed this slot on chat"
        return {"date": want["date"], "slot": want["slot"], "note": note}
    if kind == "prepaid":
        return {"mode": "prepaid"}
    return {"reason": pending["rto"]}


def _execute(case: dict, actor: str = "agent", background: bool = False) -> list[str]:
    """Run the confirmed changes in a safe order: address first, then payment, then the booking."""
    lang, said = case["language"], []
    for kind in ("rto", "address", "prepaid", "reattempt"):
        if not (case["pending"] or {}).get(kind):
            continue
        payload = _payload(case, kind)
        outcome = actions.perform(case, kind, payload, actor=actor, background=background)
        if outcome.status == "accepted":
            _record(case, kind, payload)
            said.append(_done_text(case, kind))
            continue
        if outcome.status == "uncertain":
            case["state"] = ACTION_PENDING
            return ["\n\n".join([*said, say("pending", lang)])]
        if outcome.status == "conflict":
            if case["booking"]:
                case["pending"] = None
                case["state"] = RESOLVED
                return said + _booked_again(case, {k: payload[k] for k in ("date", "slot") if k in payload})
            return said + _escalate(
                case, "Another change is still being confirmed", "Check TMS, then reply", "pending"
            )
        if kind == "address" and "pincode" in (outcome.message + outcome.code).lower():
            pending = case["pending"]
            draft = cases.unseal(pending["address"])
            bad = draft.pop("pincode")
            pending["address"] = cases.seal(draft)
            return said + _ask(case, COLLECTING_ADDRESS, say("unserviceable", lang, pincode=bad))
        case["pending"] = None
        case["state"] = RESOLVED if case["outcomes"] else WAITING
        return said + _escalate(
            case, f"TMS rejected: {outcome.message}"[:160], "Fix in TMS, then reply", "rejected"
        )

    case["pending"] = None
    if "RTO_CONFIRMED" in case["outcomes"]:
        case["state"] = REFUSED
    elif case["booking"]:
        case["state"] = RESOLVED
    else:
        case["state"] = COLLECTING_SLOT
    return ["\n\n".join(said) + _follow_up(case)]


def _follow_up(case: dict) -> str:
    """After an address or payment fix the parcel still needs a slot, so offer one."""
    if (
        case["booking"]
        or "RTO_CONFIRMED" in case["outcomes"]
        or not cases.brand(case["brand"])["actions"]["reattempt"]
    ):
        return ""
    return "\n\n" + say("follow_when", case["language"], days=_days(case["language"]))


def _record(case: dict, kind: str, payload: dict) -> None:
    if OUTCOME[kind] not in case["outcomes"]:
        case["outcomes"].append(OUTCOME[kind])
    case["pending"] = {k: v for k, v in case["pending"].items() if k != kind}
    case["resolved_at"] = case["resolved_at"] or iso()
    if kind == "reattempt":
        case["booking"] = {"date": payload["date"], "slot": payload["slot"]}
    elif kind == "address":
        private = cases.private(case)
        private["address"] = payload
        case.update(private=cases.seal(private), city=payload["city"], pincode=payload["pincode"])
    elif kind == "prepaid":
        case["payment_mode"] = "PREPAID"
    cases.event(case, "agent", "resolved", OUTCOME[kind].replace("_", " ").capitalize())


def _done_text(case: dict, kind: str) -> str:
    lang = case["language"]
    if kind == "reattempt":
        day = day_label(date.fromisoformat(case["booking"]["date"]), lang)
        return say("done_reattempt", lang, day=day, slot=SLOTS[lang][case["booking"]["slot"]])
    return say(f"done_{kind}", lang)


# Background: retry unconfirmed writes, one reminder, then the desk ------------------------------------------


def resume_pending(awb: str) -> None:
    with lock(awb):
        case = cases.get(awb)
        if case["state"] == ACTION_PENDING and case["pending"]:
            replies = _execute(case, background=True)
            if case["state"] == ACTION_PENDING:
                first = parse_iso(actions.history(awb)[-1]["created_at"])
                if utcnow() - first > timedelta(minutes=30) and not case["needs_human"]:
                    _escalate(case, "TMS has not confirmed for 30 minutes", "Check TMS status")
                cases.save(case)
                return
            cases.save(case)
            if not case["takeover"]:
                for text in replies:
                    _send_reply(case, text)
        elif case["state"] == OPTED_OUT and (case["pending"] or actions.open_actions(awb)):
            if case["pending"]:
                _execute(case, background=True)
                case["state"], case["needs_human"] = OPTED_OUT, None
            actions.perform(case, "opt_out", {}, background=True)
            cases.save(case)


def remind(awb: str) -> str | None:
    """One reminder, ever. The marker is written before the message, so a crash cannot repeat it."""
    with lock(awb):
        case = cases.get(awb)
        due = parse_iso(case["next_reminder_at"])
        if not due or due > utcnow() or case["takeover"] or case["last_customer_at"] or cases.opted_out(case):
            return None
        case["next_reminder_at"] = None
        if case["reminder_sent_at"]:
            return None
        minutes = cases.brand(case["brand"])["reminder_minutes"]
        case["reminder_sent_at"] = iso()
        case["handoff_at"] = iso(utcnow() + timedelta(minutes=minutes))
        first = get_store().put_if_absent("REMINDED", case["ndr_id"], {"at": iso()})
        cases.save(case)
        if not first:
            return None
        _send(case, say("reminder", case["language"], brand=case["brand"], question=_question(case)))
        cases.event(case, "agent", "reminder", "Reminder sent (only one is ever sent)")
        cases.save(case)
        return "reminded"


def hand_off_silent(awb: str) -> str | None:
    with lock(awb):
        case = cases.get(awb)
        due = parse_iso(case["handoff_at"])
        if not due or due > utcnow() or case["last_customer_at"] or case["needs_human"]:
            return None
        case["handoff_at"] = None
        case["needs_human"] = {
            "reason": "No reply after one reminder",
            "action": "Call customer",
            "at": iso(),
        }
        cases.event(case, "agent", "escalated", "Handed to the desk", detail="No reply after one reminder")
        cases.save(case)
        return "handed_off"


# Operators ----------------------------------------------------------------------------------------------------


class NotAllowed(Exception):
    pass


def take_over(awb: str, operator: str) -> dict:
    with lock(awb):
        case = cases.get(awb)
        if case["takeover"] and case["takeover"]["by"] != operator:
            raise NotAllowed(f"{case['takeover']['by']} already has this conversation")
        if not case["takeover"]:
            case["takeover"] = {"by": operator, "at": iso(), "from_state": case["state"]}
            if case["state"] not in (OPTED_OUT, ACTION_PENDING, REFUSED):
                case["state"] = HUMAN
            case["next_reminder_at"] = case["handoff_at"] = None
            cases.event(case, "human", "takeover", f"{operator} took over, automation paused")
            cases.save(case)
        return case


def release(awb: str, operator: str) -> dict:
    with lock(awb):
        case = cases.get(awb)
        if not case["takeover"]:
            return case
        if case["state"] == HUMAN:
            previous = case["takeover"]["from_state"]
            if case["booking"]:
                previous = RESOLVED
            elif previous in (NEW, HUMAN, CLOSED):
                previous = WAITING
            case["state"] = previous
        case["takeover"], case["needs_human"], case["unread"] = None, None, 0
        cases.event(case, "human", "released", f"{operator} resumed automation")
        cases.save(case)
        return case


def operator_message(awb: str, operator: str, text: str) -> dict:
    with lock(awb):
        case = cases.get(awb)
        if cases.opted_out(case):
            raise NotAllowed("This customer opted out. No further messages may be sent.")
        if not case["takeover"] or case["takeover"]["by"] != operator:
            raise NotAllowed("Take over the conversation before replying")
        msg = cases.add_message(case, "human", text, by=operator)
        case["unread"], case["needs_human"] = 0, None
        case["contacted_at"] = case["contacted_at"] or iso()
        cases.event(case, "human", "operator_message", f"{operator} replied to the customer")
        cases.save(case)
        return msg


def operator_action(awb: str, operator: str, kind: str, payload: dict) -> actions.Outcome:
    """An operator writes to the TMS through exactly the same checks as the agent."""
    with lock(awb):
        case = cases.get(awb)
        if not case["takeover"] or case["takeover"]["by"] != operator:
            raise NotAllowed("Take over the conversation before changing the shipment")
        if "RTO_CONFIRMED" in case["outcomes"]:
            raise NotAllowed("This shipment is already being returned")
        if case["state"] == ACTION_PENDING:
            raise NotAllowed("A change is still waiting for the TMS. Try again once it is confirmed.")
        if kind == "reattempt":
            verdict = schedule.check(date.fromisoformat(payload["date"]), payload["slot"], now_ist())
            if not verdict.ok:
                raise NotAllowed(
                    "Choose a day from today to 3 days ahead, not a Sunday, and a slot that has not started"
                )
            payload = {**payload, "note": "Booked by the NDR desk"}
        elif kind == "address":
            info = pincode_info(case, payload["pincode"])
            if not info["serviceable"]:
                raise NotAllowed(f"Pincode {payload['pincode']} is not serviceable")
            payload = {**payload, "city": payload.get("city") or info["city"] or case["city"]}
        elif kind == "rto":
            if case["booking"]:
                raise NotAllowed("A re-attempt is already booked. Cancel it with the courier hub first.")
            payload = {"reason": payload.get("reason") or "Customer refused, confirmed by desk"}
        elif kind == "prepaid":
            payload = {"mode": "prepaid"}
        case["pending"] = case["pending"] or {}
        outcome = actions.perform(case, kind, payload, actor="human")
        if outcome.status == "accepted":
            _record(case, kind, payload)
            case["needs_human"] = None
            if kind == "rto":
                case["state"] = REFUSED
        elif outcome.status == "uncertain":
            case["pending"] = {kind: _repack(kind, payload)}
            case["state"] = ACTION_PENDING
        cases.save(case)
        return outcome


def _repack(kind: str, payload: dict):
    """Store an operator's unconfirmed change in the same shape the agent uses, so the worker can finish it."""
    if kind == "address":
        return cases.seal(payload)
    return {"reattempt": payload, "prepaid": True, "rto": payload.get("reason")}[kind]


# Intake ---------------------------------------------------------------------------------------------------------


def ingest(ndr: dict, tms_key: str, source: str) -> tuple[dict, bool]:
    """Turn an NDR into a case. Returns (case, is_new). Re-delivery of the same NDR is a no-op."""
    existing = cases.get(ndr["awb"])
    if existing and existing["ndr_id"] == (ndr.get("ndr_id") or ndr["awb"]):
        return existing, False
    fresh = cases.from_ndr(ndr, tms_key, source)
    if existing:
        # The courier failed again: a new NDR on the same shipment gets a new conversation.
        with lock(ndr["awb"]):
            if cases.opted_out(existing):
                fresh["state"] = OPTED_OUT
            cases.link(fresh)
            cases.save(fresh)
    elif not cases.create(fresh):
        return cases.get(ndr["awb"]), False
    cases.event(
        fresh, "tms", "ndr_received", "NDR received from TMS", at=None, reason=fresh["reason"], detail=fresh["remark"],
        attempt=fresh["attempt_no"], failed_at=fresh["attempted_at"],
    )  # fmt: skip
    return fresh, True


def fetch_and_ingest(awb: str, tms_key: str, source: str) -> dict | None:
    """Look one shipment up in the TMS. None when the TMS has no NDR for it."""
    client = TMSClient(tms_key)
    try:
        found = [r for r in rows(client.find_ndr(awb).body) if r.get("awb", awb) == awb]
    except TMSRejected as exc:
        if exc.status != 404:
            raise
        found = []
    if not found:
        return None
    found.sort(key=lambda r: (str(r.get("status", "open")).lower() == "open", r.get("attempted_at") or ""))
    ndr = {**found[-1], "awb": awb}
    if not (ndr.get("customer") and ndr.get("address")):
        try:
            shipment = unwrap(client.shipment(awb).body)
            ndr = {**shipment, **{k: v for k, v in ndr.items() if v is not None}}
        except TMSRejected:
            pass
    case, _ = ingest(ndr, tms_key, source)
    if str(ndr.get("status", "open")).lower() == "closed" and case["state"] == NEW:
        case["state"] = CLOSED
        case["tms_status"] = "closed"
        cases.save(case)
    return case
