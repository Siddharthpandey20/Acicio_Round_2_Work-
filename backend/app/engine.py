"""Conversation state machine.

Understanding (rules, then optionally an LLM) proposes; this module decides. Nothing is
written to the TMS until the customer has seen the exact change and said yes, and nothing is
called done until the TMS accepted it.
"""

import logging
import re
import secrets
import time
from datetime import date, datetime, timedelta

from . import actions, cases, disputes, lastlook, nlu, reader, rollout, schedule, version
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
from .clock import desk_time, iso, now_ist, parse_iso, utcnow
from .config import log_failure
from .copy import HAND_TO, LANG_NAMES, PAY, SLOTS, day_label, join_or, say
from .crypto import fingerprint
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
DONE = {
    "reattempt": "Re-attempt booked",
    "address": "Address updated",
    "prepaid": "Switched to prepaid",
    "rto": "Return confirmed",
}


# How a "warm" brand greets: by first name.
GREET = {
    "en": ("Hello,", "Hello {name},"),
    "hi": ("नमस्ते,", "नमस्ते {name} जी,"),
    "hinglish": ("Namaste,", "Namaste {name} ji,"),
    "ta": ("வணக்கம்,", "வணக்கம் {name},"),
}

BY_NAME = {"en": "{name}, ", "hi": "{name} जी, ", "hinglish": "{name} ji, ", "ta": "{name}, "}
THANKS = {
    "en": "Thank you, {name}. Take care.",
    "hi": "धन्यवाद, {name} जी।",
    "hinglish": "Dhanyavaad, {name} ji.",
    "ta": "மிக்க நன்றி, {name}.",
}


def _first_name(case: dict) -> str:
    """Not the initial of "S. Karthik"."""
    words = (cases.private(case).get("name") or "").split()
    return next((w for w in words if len(w.strip(".")) > 1 and not w.endswith(".")), "")


def _warm(case: dict, words: dict) -> str:
    """The brand's warm tone: the customer's first name, or nothing when the brand is neutral or has no name."""
    name = _first_name(case)
    warm = name and cases.brand(case["brand"])["tone"] == "warm"
    return words[case["language"]].format(name=name) if warm else ""


# Outbound ------------------------------------------------------------------------------------


def _send(case: dict, text: str, **extra) -> list[dict]:
    msg = cases.add_message(case, "agent", text, **extra)
    return [msg] if msg else []


def _question(case: dict, details: bool = True) -> str:
    """The open question for this case, in the customer's language. Without `details` it holds no address."""
    lang = case["language"]
    pending = case["pending"] or {}
    if case["state"] == CONFIRMING:
        if pending.get("rto"):
            return say("confirm_rto", lang)
        return "\n\n" + _summary(case) if details else say("confirm_tail", lang)
    if case["state"] == COLLECTING_LANDMARK:
        return say("ask_landmark", lang)
    if case["state"] == COLLECTING_SLOT and not case["booking"]:
        return _when(case)
    if case["outcomes"]:
        return ""
    if case["state"] == COLLECTING_ADDRESS or (
        case["reason"] == "ADDRESS_ISSUE" and not case["flags"].get("address_stands")
    ):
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
    first_name = _first_name(case)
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
        if cases.opted_out(case) or case["takeover"]:
            return []
        lang = case["language"]
        if case["state"] == ACTION_PENDING:
            text = say("pending", lang)
        elif case["booking"]:
            text = _booked_text(case)
        elif "RTO_CONFIRMED" in case["outcomes"]:
            text = say("rto_already", lang)
        else:
            case.update(state=NEW, pending=None, needs_human=None, unclear_count=0, flags={})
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


def call_opening(case: dict, language: str) -> str:
    """What a call says first: who is calling, about what, the open question and how to stop the calls."""
    with lock(case["awb"]):
        case.update(cases.get(case["awb"]))
        case["channel"], case["language"] = "call", language
        about = say("call_hello", language, brand=case["brand"], item=case["item"])
        text = " ".join((about, _question(case).strip(), say("call_stop", language)))
        _send(case, text)
        case["armed"] = case["state"] == CONFIRMING
        cases.save(case)
        return text


# Inbound -------------------------------------------------------------------------------------


def handle(awb: str, text: str, channel: str = "chat") -> list[dict]:
    """Process one customer message to completion and return the replies."""
    arrived, print_ = time.time(), fingerprint(f"{awb}:{nlu.fold(text)}")
    with lock(awb):
        case = cases.get(awb)
        last = case.get("heard") or {}
        if last.get("print") == print_ and arrived <= last["done"]:
            # Posted again while the first copy was still being answered: a client retry, not a second message.
            # Without this, "I don't want it" sent twice would be its own yes to "shall we send it back?".
            return [m for m in cases.messages(case) if m["id"] in last["replies"]]
        case["channel"] = channel
        said = cases.add_message(case, "customer", text)
        case["next_reminder_at"] = None
        case["handoff_at"] = None
        if (case["needs_human"] or {}).get("silent"):
            case["needs_human"] = None  # it was only waiting for this reply
        case["call_again_at"] = None  # they are here now
        case["unread"] += 1
        cases.event(
            case,
            "customer",
            "customer_replied",
            "Customer spoke on the call" if channel == "call" else "Customer replied",
        )

        if cases.opted_out(case):
            cases.save(case)
            return []

        reading = _understand(case, text, ask_model=not case["takeover"])
        case["turns"] = case.get("turns", 0) + 1
        claimed = disputes.heard(case, text)
        disputed = disputes.note(case, text, said["id"])
        if "did_not_refuse" in claimed:
            reading.intents = [i for i in reading.intents if i not in ("refuse", "not_ordered", "no")] or [
                "wants"
            ]
        if "address_right" in claimed:
            whole = reading.line1 and nlu.whole_address(reading.line1)  # they typed all of it out again
            if reading.line1 and not (reading.pincode or reading.swap or whole):
                # "The address is right, use gate 1" tells the courier how to come in.
                reading.line1 = reading.landmark = None
                reading.intents = [i for i in reading.intents if i != "address"]
                cases.event(case, "agent", "understood", "Directions to the door, see the chat")
            if not whole:
                case["flags"]["address_stands"] = True  # do not ask again for what they say is right
                if case["state"] == COLLECTING_ADDRESS:
                    case["state"] = WAITING
        if claimed and not reading.intents:
            reading.intents, reading.confidence = ["complaint"], 0.8
        if not _acknowledges(case, reading):
            # They changed their mind or asked something, so nobody may approve the old version any more.
            withdraw(case, "customer", "The customer wrote again")
        if case["takeover"] and not reading.has("opt_out"):
            cases.event(case, "agent", "paused", "Automation paused: operator has this conversation")
            cases.save(case)
            return []

        if rollout.mode_for(case) == "paused" and not reading.has("opt_out"):
            _to_desk(case, "Automation is switched off", "Read the chat and reply")
            case["armed"] = False  # nobody asked our question again, so a later yes answers something else
            cases.event(case, "agent", "paused", "Automation paused: the kill switch is on")
            cases.save(case)
            return []

        before, had = case["state"], case.get("writes", 0)
        waiting = bool(case["needs_human"])
        try:
            playbook = cases.brand(case["brand"])
            if disputed and playbook["disputes"] == "desk" and not reading.has("opt_out"):
                replies = _escalate(
                    case, "Customer disputes the courier's reason", "Check the evidence, then reply"
                )
            elif (
                case["reason"] in playbook["desk_reasons"]
                and not case["needs_human"]
                and not reading.has("opt_out")
            ):
                replies = _escalate(
                    case, "This brand's playbook leaves this reason to the desk", "Read the chat and reply"
                )
            else:
                replies = _online_noted(case, reading, _decide(case, reading))
                replies = _not_in_circles(case, _polish(case, reading, replies, disputed))
        except Exception:
            # Whatever broke, the customer gets a person instead of silence.
            log_failure(log, "could not decide a reply")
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
        if case["state"] in cases.ACTIVE and not case["needs_human"]:
            # Someone who goes quiet halfway is worth a call. They get no second automatic message.
            minutes = cases.brand(case["brand"])["reminder_minutes"]
            case["handoff_at"] = iso(utcnow() + timedelta(minutes=minutes))
        did, why = _explain(case, case.get("writes", 0) > had, bool(case["needs_human"]) and not waiting)
        versions = {
            "agent": version.AGENT,
            "rules": version.RULES,
            "playbook": cases.brand(case["brand"]).get("version", 0),
        }
        cases.event(
            case,
            "agent",
            "decision",
            did,
            reason=why,
            state=case["state"],
            missing=_missing(case),
            versions=versions,
        )
        case["armed"] = _shows_change(case, replies)
        if case["armed"]:
            cases.event(
                case,
                "agent",
                "consent_requested",
                "Asked the customer to approve the change",
                detail=_change_words(case),
            )
        cases.save(case)
        sent = [m for text_out in replies for m in _send_reply(case, text_out)]
        case["heard"] = {"print": print_, "done": time.time(), "replies": [m["id"] for m in sent]}
        cases.save(case)
        return sent


def _shows_change(case: dict, replies: list) -> bool:
    """Does this reply end by asking for a yes to the pending change? Only then may the next yes release it."""
    if case["state"] != CONFIRMING:
        return False
    text = "\n".join(r if isinstance(r, str) else r[0] for r in replies)
    return _bare(_question(case)) in text


def _aside(case: dict) -> str:
    """The open question after an answer to something else, without the "Understood." it first came with."""
    question = _question(case)
    return question if question.startswith("\n") else _bare(question)


def _bare(question: str) -> str:
    """A question without its opening "Thank you." or "Understood.", for use after "I did not understand"."""
    return _COURTESY.sub("", question.strip())


_COURTESY = re.compile(r"^(?:Thank you|Understood|Theek hai|धन्यवाद|ठीक है|நன்றி|சரி)[.।]\s+")


def _polish(case: dict, u: nlu.Understanding, replies: list, disputed: bool = False) -> list:
    """Let the model's sentence open a question of ours. Facts, offers and results stay in our own words."""
    if not replies or not isinstance(replies[0], str):
        return replies
    if u.has("maybe_stop") and len(u.intents) > 1 and replies[-1] != say("stop_check", case["language"]):
        replies = [*replies[:-1], replies[-1] + "\n\n" + say("stop_hint", case["language"])]
    own_words = (
        "promise",
        "off_topic",
        "identity",
        "abuse",
        "status",
        "amount",
        "greeting",
        "thanks",
        "yes",
        "torn",
        "not_ordered",
    )
    if (
        u.opening
        and u.language == case["language"]
        and case["state"] in (WAITING, COLLECTING_SLOT, COLLECTING_ADDRESS, COLLECTING_LANDMARK)
        and not case["needs_human"]
        and not u.has(*own_words)
    ):
        cases.event(case, "agent", "opening", "Reply opens with a sentence written by the model")
        noted = say("dispute_noted", case["language"]) + " " if disputed else ""
        replies = [f"{u.opening} {noted}{replies[0]}", *replies[1:]]
    elif disputed and case["state"] in cases.ACTIVE and not case["needs_human"]:
        lang = case["language"]
        replies = [f"{say('sorry', lang)} {say('dispute_noted', lang)} {replies[0].strip()}", *replies[1:]]
    elif u.has("complaint") and case["state"] in cases.ACTIVE and not case["needs_human"]:
        cases.event(case, "agent", "complaint", "Complaint noted for the desk")
        replies = [f"{say('sorry_trouble', case['language'])} {replies[0]}", *replies[1:]]
    return replies


def _missing(case: dict) -> list[str]:
    pending = case["pending"] or {}
    if case["state"] == COLLECTING_SLOT:
        want = pending.get("reattempt") or {}
        return [k for k, v in (("day", want.get("date")), ("slot", want.get("slot"))) if not v] or ["day"]
    if case["state"] in (COLLECTING_ADDRESS, COLLECTING_LANDMARK):
        draft = cases.unseal(pending.get("address"))
        found = {"house and street": draft.get("line1"), "pincode": draft.get("pincode")}
        gaps = [k for k, v in found.items() if not v or (k != "pincode" and nlu.only_number(v))]
        return gaps + (["landmark"] if draft.get("landmark") is None else [])
    return ["customer's yes"] if case["state"] == CONFIRMING else []


def _explain(case: dict, wrote: bool, escalated: bool) -> tuple[str, str]:
    """What the agent just did and the rule behind it, in words for the desk."""
    state = case["state"]
    if (case.get("proposal") or {}).get("status") == "open" and escalated:
        return "Recommended a change, wrote nothing", case["needs_human"]["reason"]
    if escalated:
        return "Handed to the desk", case["needs_human"]["reason"]
    if state == OPTED_OUT:
        return "Stopped all messages", "STOP is final and applies to every parcel of this customer"
    if state == ACTION_PENDING:
        return "Sent the change, waiting for the TMS", "Not reported as done until the TMS confirms it"
    if wrote:
        return (
            "Changed the shipment in the TMS",
            "The customer said yes to the exact change and the TMS accepted it",
        )
    if state == CONFIRMING:
        return "Asked the customer to confirm", "Nothing is written without a clear yes to the exact change"
    if state == CLOSED:
        return "Closed the conversation", "No request to act on, nothing written"
    if state in (COLLECTING_SLOT, COLLECTING_ADDRESS, COLLECTING_LANDMARK):
        return (
            f"Asked for the {', '.join(_missing(case))}",
            "The TMS needs this before anything can be booked",
        )
    return "Answered and kept the question open", "No change to the shipment was requested"


def _send_reply(case: dict, reply) -> list[dict]:
    text, extra = reply if isinstance(reply, tuple) else (reply, {})
    sent = _send(case, text.strip(), **extra)
    cases.save(case)
    return sent


def _understand(case: dict, text: str, ask_model: bool = True) -> nlu.Understanding:
    today = now_ist().date()
    expecting = EXPECTING.get(case["state"])
    draft = (case["pending"] or {}).get("address")
    if draft and case["state"] in (COLLECTING_ADDRESS, CONFIRMING):
        known = cases.unseal(draft)
        if case["state"] == COLLECTING_ADDRESS and known.get("line1") and not known.get("pincode"):
            expecting = "pincode"
        elif case["state"] == CONFIRMING:
            expecting = None
    asked_for = case.get("asked_for") or {}
    last = date.fromisoformat(asked_for["date"]) if asked_for.get("date") else None, asked_for.get("slot")
    named = case.get("named_day")
    last = (*last, date.fromisoformat(named) if named else None)
    house = str(cases.unseal(draft).get("line1") or "") if draft else ""
    reading = nlu.understand(text, today, expecting, last, house)
    if (
        expecting == "address"
        and not (reading.intents or reading.has_address)
        and cases.address_kind({"courier_remark": case["remark"]}) == "landmark"
    ):
        reading = nlu.understand(text, today, "landmark")  # we opened by asking for one

    if (m := re.fullmatch(r"\W*(\d{1,2})\W*", text)) and case["state"] == WAITING and not reading.has_address:
        # "16": we asked for a day, and above 12 it cannot be an hour.
        offered = [d for d in (today + timedelta(days=n) for n in range(7)) if d.day == int(m.group(1))]
        if offered and int(m.group(1)) > 12:
            reading.date, reading.intents, reading.confidence = offered[0].isoformat(), ["reattempt"], 0.9
            reading.other_day = True

    status, rules = None, reading
    private = cases.private(case)
    address = private.get("address") or {}
    known = [private.get("name", ""), address.get("line1", ""), address.get("landmark", "")]
    looking_for = expecting or ("address" if draft else None)
    if ask_model:
        reading, opinion = reader.read(
            text,
            reading,
            today,
            looking_for,
            _asked(case),
            _question(case, details=False),
            case["reason"],
            known,
        )
        if opinion and opinion.status != "off":
            status = {"status": opinion.status, "ms": opinion.ms}
            status |= _count_model(case, opinion)
            if opinion.reading:
                status["sure"] = opinion.reading.confidence
            if opinion.reading:
                _record_refused_yes(case, opinion.reading, reading)

    shown = "; ".join(_change_lines(case)) if case["state"] == CONFIRMING else ""
    asked = f"We read back: {shown}. Is this correct?" if shown else _question(case, details=False)
    strict = reader.may_hold_address(text, rules, looking_for)
    lastlook.note(case, text, rules, asked, nlu.for_last_look(text, known, rules, strict))

    # "B-204 Silver Oak", then "Andheri West": a bare name while we collect the address belongs to it.
    if case["state"] == COLLECTING_ADDRESS and draft and not (reading.intents or reading.has_address):
        if cases.unseal(draft).get("line1") and (part := nlu.bare_landmark(text)):
            reading.line1, reading.intents, reading.confidence = part, ["address"], 0.8
    if draft and case["state"] == CONFIRMING and not (reading.intents or reading.has_address):
        shown = nlu.fold(" ".join(str(v) for v in cases.unseal(draft).values()))
        if any(n not in shown for n in re.findall(r"\d+", nlu.without_other_numbers(nlu.fold(text)))):
            # A number we did not understand, about an address we just read back. Never ask for a yes to the old one.
            reading.intents, reading.confidence = ["change_address"], 0.8
    if not reading.line1 and (who := nlu.hand_to(text)) is not None:
        case["flags"]["hand_to"] = who
        if who and case["booking"] and not reading.has("opt_out", "refuse", "human"):
            reading.intents[:] = ["for_courier"]

    if offered := nlu.choices(text, today):
        case["choices"] = offered
    elif (offered := case.get("choices")) and not reading.slot and reading.date in offered:
        reading.slot = offered[reading.date]  # "the day after, then": in the morning, as they said
    elif offered and reading.slot and not reading.date:
        if len(days := [d for d, slot in offered.items() if slot == reading.slot]) == 1:
            reading.date = days[0]
    off = {d.isoformat() for d in nlu.turned_down(nlu.fold(text), today)[0]}
    if off:  # "any day except Tuesday and Thursday": do not offer those again
        case["days_off"] = sorted(off | set(case.get("days_off") or []))
    if reading.date and reading.date in (case.get("days_off") or []):
        case["days_off"] = [d for d in case["days_off"] if d != reading.date]
    asked = date.fromisoformat(reading.date) if reading.date and reading.source != "llm" else None
    if named := nlu.named_day(nlu.fold(text), today, asked):
        case["named_day"] = named.isoformat()
    if reading.date or reading.slot:  # for "one day before that", "same time"
        case["asked_for"] = {k: v for k, v in (("date", reading.date), ("slot", reading.slot)) if v} | (
            {"slot": asked_for["slot"]} if asked_for.get("slot") and not reading.slot else {}
        ) | ({"date": asked_for["date"]} if asked_for.get("date") and not reading.date else {})  # fmt: skip

    allowed = cases.brand(case["brand"])["languages"]
    if reading.language == "hinglish" and case.get("channel") == "call":
        reading.language = "hi"  # speech has no script. A Hindi voice reads Devanagari
    if reading.language in allowed and reading.language != case["language"]:
        case["language"] = reading.language
        cases.event(case, "agent", "language", f"Switched to {LANG_NAMES[reading.language]}")
    if reading.language:
        case["language_confirmed"] = True
    cases.event(case, "agent", "understood", _describe(reading), model=status, **reading.public())
    return reading


def _count_model(case: dict, opinion) -> dict:
    """Add one model answer to what this conversation used, and say which version gave it."""
    seen = {}
    if opinion.usage.input_tokens:
        used = [opinion.usage.input_tokens, opinion.usage.output_tokens]
        seen = {"name": opinion.usage.model, "tokens": used}
        case["llm_tokens"] = [a + b for a, b in zip(case.get("llm_tokens") or [0, 0], used, strict=True)]
    if opinion.reading:
        case["llm_ms"] = [*(case.get("llm_ms") or []), opinion.ms][-20:]
    if opinion.status not in ("paused", "off"):
        case["llm_calls"] += 1
        case["llm_cost_inr"] = round(case["llm_cost_inr"] + opinion.usage.cost_inr, 6)
    if opinion.status not in ("ok", "off"):
        case["llm_failed"] = case.get("llm_failed", 0) + 1
    return seen


def _record_refused_yes(case: dict, model, agreed: nlu.Understanding) -> None:
    """The model read a go-ahead and the rules did not. Nothing is sent; keep what would have been."""
    pending = case["pending"] or {}
    if case["state"] != CONFIRMING or not pending or model.confidence < 0.6:
        return
    releases = {"yes", "refuse", "not_ordered"} if pending.get("rto") else {"yes"}
    if not releases & set(model.intents) or releases & set(agreed.intents):
        return
    kinds = [k for k in ("reattempt", "address", "prepaid", "rto") if pending.get(k)]
    cases.event(
        case, "system", "action_rejected", f"Not sent to the TMS: {_change_words(case)}. Only the model read a yes",
        actions=kinds, model_read=model.intents, model_confidence=model.confidence, rules_read=agreed.intents or ["unclear"],
    )  # fmt: skip


def _asked(case: dict) -> dict | None:
    """The change we are waiting for a yes on."""
    if case["state"] != CONFIRMING:
        return None
    pending = case["pending"] or {}
    return {"rto": bool(pending.get("rto")), **(pending.get("reattempt") or {})}


def _describe(u: nlu.Understanding) -> str:
    names = {
        "opt_out": "asked to stop messages", "refuse": "does not want the parcel", "not_ordered": "says they did not order",
        "address": "gave address details", "change_address": "address needs correcting", "reattempt": "wants a new delivery time",
        "prepaid": "wants to pay online", "paid_claim": "says they already paid", "human": "asked for a person",
        "promise": "asked for a discount or refund", "abuse": "angry message", "off_topic": "off topic", "status": "asked about the order",
        "amount": "asked for the amount", "identity": "asked who we are", "no_cash": "has no cash ready", "keep_cash": "wants to pay cash", "call_first": "wants a call before delivery", "wants": "still wants the parcel", "yes": "said yes",
        "complaint": "is unhappy about the last attempt", "no": "said no", "thanks": "said thanks", "greeting": "said hello", "hesitate": "is not sure yet",
    }  # fmt: skip
    top = [names[i] for i in names if i in u.intents][:2]
    return "Customer " + " and ".join(top) if top else "Message not understood"


# Decisions -------------------------------------------------------------------------------------


def _decide(case: dict, u: nlu.Understanding) -> list:
    lang = case["language"]
    allowed = cases.brand(case["brand"])["actions"]
    pending = case["pending"] or {}

    # If our last question was "stop these messages?", a bare yes answers that and nothing older.
    asked_stop = case["flags"].pop("asked_stop", False)
    if u.has("opt_out") or (asked_stop and u.intents == ["yes"] and u.agrees):
        return _opt_out(case)

    if u.has("maybe_stop") and set(u.intents) <= {
        "maybe_stop",
        "refuse",
        "no",
        "complaint",
        "abuse",
        "hesitate",
    }:
        case["flags"]["asked_stop"] = True
        return [say("stop_check", lang)]
    if asked_stop and set(u.intents) <= {"no", "yes", "thanks"} and case["state"] in cases.ACTIVE:
        if case["state"] == CONFIRMING and not pending.get("rto"):
            return [_summary(case)]
        return [_question(case) or _booked_text(case)]

    if u.has("wrong_person") or case["flags"].get("wrong_person"):
        if u.has("wrong_person") or not (u.has("reattempt", "prepaid", "wants") or u.has_address):
            # A stranger holds this phone. Never read an answer of theirs as the customer's, above all not a return.
            first = not case["flags"].get("wrong_person")
            case["flags"]["wrong_person"], case["pending"] = True, None
            if not first:
                return [say("wrong_person", lang)]
            why = "Wrong number: this person is not the customer"
            return _escalate(case, why, "Ask the seller for the right number", "wrong_person")
        case["flags"].pop("wrong_person")
    if u.has("received"):
        return _escalate(
            case, "Customer says the parcel already arrived", "Check the delivery record", "received"
        )

    if u.has("call_first"):
        case["flags"]["call_first"] = True
    if (case.get("proposal") or {}).get("status") == "open":
        return [say("proposed", lang)]
    if u.has("complaint"):
        case["flags"]["complaints"] = case["flags"].get("complaints", 0) + 1
    if case["state"] == ACTION_PENDING:
        same = {"date": u.date, "slot": u.slot}
        same = all(v in (None, (pending.get("reattempt") or {}).get(k)) for k, v in same.items())
        if u.has("refuse", "not_ordered", "human", "address", "paid_claim", "no", "keep_cash", "torn") or (
            u.has("reattempt") and not same
        ):
            # The first change must settle before another is sent, so a person takes this one.
            return _escalate(
                case, "Asked for a change while the last one was unconfirmed", "Read the chat and reply"
            )
        return [say("pending", lang)]
    if "RTO_CONFIRMED" in case["outcomes"]:
        if u.has("human", "reattempt", "wants", "address", "prepaid", "paid_claim", "torn"):
            return _escalate(
                case, "Customer wrote after confirming a return", "Check if return can be stopped"
            )
        return [say("thanks" if u.has("thanks") else "rto_already", lang)]
    if case["state"] == CLOSED and "ABUSE" not in case["flags"]:
        if u.has("human", "reattempt", "address", "refuse", "prepaid", "not_ordered", "wants", "torn"):
            return _escalate(case, "Customer replied on a closed NDR", "Review request")
        return [say("already_closed", lang)]
    if u.has("torn"):
        if case["booking"]:
            return _booked_again(case, {"cancel": True})
        # A no to the change we showed takes that change away, or it would come back with the next question.
        turned_down = case["state"] == CONFIRMING
        case["pending"] = None if turned_down else {k: v for k, v in pending.items() if k != "rto"} or None
        return _ask(case, WAITING, say("q_refused", lang))

    asks = u.has("question", "call_first") and not u.has("yes", "no", "hesitate")
    if (
        case["state"] == CONFIRMING
        and asks
        and case["flags"].get("hand_to")
        and set(u.intents) <= {"question", "wants", "call_first"}
    ):
        # "Can my watchman take it?" before the yes. The change is read back again right after the answer.
        return [f"{say('wish_noted', lang)}\n\n{_summary(case)}"]
    if case["booking"] and set(u.intents) & {"for_courier", "call_first"} and not u.has("address", "reattempt", "refuse", "human"):  # fmt: skip
        cases.event(case, "agent", "understood", f"Wish for the courier, not promised: {_wishes(case)}")
        return [f"{say('wish_noted', lang)}\n\n{_booked_text(case)}"]

    confirming = case["state"] == CONFIRMING
    want = pending.get("reattempt") or {}
    if confirming and u.has("yes") and u.has("reattempt") and not u.has("address"):
        if all(v in (None, want.get(k)) for k, v in (("date", u.date), ("slot", u.slot))):
            u.intents.remove("reattempt")  # "yes, tomorrow evening is fine" repeats what we asked
    if (
        u.landmark
        and u.has("reattempt")
        and not (u.line1 or u.pincode or u.bad_pincode or u.swap)
        and case["reason"] != "ADDRESS_ISSUE"
        and not pending.get("address")
    ):
        # "We live opposite the bus stop, come tomorrow evening" is a way to find them, not a new address.
        cases.event(case, "agent", "understood", "Directions to the door, see the chat")
        u.landmark = None
        u.intents.remove("address")
    new_info = u.has("address", "reattempt")

    if confirming and set(u.intents) <= {"keep_cash", "no_cash", "question"} and u.has("keep_cash"):
        if want and not pending.get("prepaid"):
            return [_summary(case)]  # "he should carry change for 500" leaves the time as it is
    if u.has("keep_cash") and pending.get("prepaid"):
        pending = case["pending"] = {k: v for k, v in pending.items() if k != "prepaid"}
        cases.event(case, "agent", "understood", "Online payment dropped, customer prefers cash")
        if not new_info:
            if pending:
                return _advance(case)
            return _ask(case, COLLECTING_SLOT, _when(case))

    if u.has("paid_claim"):
        return _escalate(case, "Customer says they have paid", "Check payment", "paid_claim")

    # "No, leave the old address": the new one is dropped, whatever we asked last.
    changing = (
        pending.get("address") or case["flags"].get("address_open") or case["state"] == COLLECTING_ADDRESS
    )
    if u.old_address and changing and not pending.get("rto") and not case["booking"]:
        case["flags"].pop("address_open", None)
        pending = case["pending"] = {k: v for k, v in pending.items() if k != "address"} or None
        cases.event(case, "agent", "understood", "The customer keeps the address on file")
        if not new_info:
            return _ask_when(case)
        pending = pending or {}

    # "Tomorrow evening will be difficult": that time is off the table, so ask for another.
    if u.not_then and not u.has_address and set(u.intents) <= {"reattempt", "no", "hesitate", "wants"}:
        if (
            case["state"] in cases.ACTIVE
            and not pending.get("rto")
            and not case["booking"]
            and allowed["reattempt"]
        ):
            kept = {k: v for k, v in pending.items() if k != "reattempt"}
            time = (
                {"slot": want["slot"]} if u.other_day and want.get("slot") else {}
            )  # "I meant Wednesday, not tomorrow"
            day = u.date or (want.get("date") if u.not_slot and u.not_slot == want.get("slot") else None)
            case["pending"] = {**kept, "reattempt": {"date": day, **time}} if day else kept or None
            if day:  # "no, not the morning": the day stays
                return _advance(case)
            return _ask(case, COLLECTING_SLOT, _when(case))

    # Answers to "is this correct?" If we said something else in between, ask again: a yes or no may
    # answer that instead.
    # "Then I don't want it" is no answer to an old question about a time. It leads to the question about a return.
    turned_down = u.has("refuse", "not_ordered")
    answers = u.has("yes") or turned_down if pending.get("rto") else u.has("yes") and not turned_down
    if confirming and not new_info and not case.get("armed", True) and answers:
        return [_question(case).strip()]
    if confirming and not new_info:
        # A write needs a plain yes: no question, no doubt, no condition attached.
        clear = not u.has(
            "question",
            "hesitate",
            "human",
            "promise",
            "off_topic",
            "status",
            "amount",
            "change_address",
            "exchange",
        ) and not (u.has("wants") and pending.get("rto") and not u.agrees_return)
        if pending.get("rto"):
            if clear and u.no_first and u.has("refuse"):
                # "No, don't" may mean "do not send it back". A return cannot be undone, so never guess.
                if case["flags"].get("rto_doubt"):
                    return _escalate(case, "Unclear if the customer wants a return", "Call customer")
                case["flags"]["rto_doubt"] = True
                return [say("confirm_rto", lang)]
            if clear and u.agrees_return:
                return _confirmed(case)
        elif clear and _agrees(pending, u) and u.has("yes") and not u.has("no", "refuse", "not_ordered"):
            return _confirmed(case)
        if (u.has("no") or u.has("change_address")) and not u.has(
            "refuse", "not_ordered", "prepaid", "human", "promise", "wants"
        ):
            return _change_mind(case, u)
        if pending.get("rto") and u.has("wants"):
            return _change_mind(case, u)
        if u.has("hesitate", "question") and not u.has(
            "refuse",
            "not_ordered",
            "prepaid",
            "human",
            "promise",
            "abuse",
            "status",
            "amount",
            "identity",
            "off_topic",
        ):
            return _ask_again(case, waiting=u.has("hesitate") and not u.has("yes", "question"))
        if u.has("yes") or (pending.get("rto") and u.has("refuse", "not_ordered")):
            if not u.has("prepaid", "human", "promise", "abuse", "status", "amount", "identity", "off_topic"):
                return _ask_again(case)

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

    if u.has("link") and case["payment_mode"] == "PREPAID" and case.get("payment_link") and not new_info:
        rest = _booked_text(case) if case["booking"] else _aside(case)
        return [(say("pay_link", lang, link=case["payment_link"]) + "\n\n" + rest.strip()).strip()]
    if u.has("prepaid"):
        if case["payment_mode"] == "PREPAID":
            already = say("prepaid_already", lang)
            if u.has("reattempt") or (
                pending and not pending.get("rto")
            ):  # "yes, online. And come this evening"
                u.intents.remove("prepaid")
                rest = _decide(case, u) if new_info else _advance(case)
                return [already + "\n\n" + rest[0].strip(), *rest[1:]] if isinstance(rest[0], str) else rest
            return [already + _follow_up(case)]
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
        if u.has("promise", "charge"):  # "if I pay online, do I get a discount?"
            answer = _charge(case) if u.has("charge") else say("no_offer", lang)
            if u.has("promise"):
                cases.event(case, "agent", "guardrail", "No discount or refund offered", ok=True)
            first, *rest = _advance(case)
            return [answer + "\n\n" + first.strip(), *rest] if isinstance(first, str) else [first, *rest]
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
        case["flags"]["address_open"] = 1
        return _ask(case, COLLECTING_ADDRESS, say("ask_address", lang))
    if u.has("pay_at_door", "link") and case["payment_mode"] != "PREPAID" and allowed["prepaid"]:
        rest = "" if case["booking"] else _aside(case)
        return [(say("pay_at_door", lang) + "\n\n" + rest.strip()).strip()]
    if u.has("amount") and case["payment_mode"] == "PREPAID":
        rest = _booked_text(case) if case["booking"] else _aside(case)
        return [(say("nothing_to_pay", lang) + "\n\n" + rest.strip()).strip()]
    if u.has("charge"):
        rest = _booked_text(case) if case["booking"] else _aside(case)
        return [(_charge(case) + "\n\n" + rest.strip()).strip()]
    if u.has("promise"):
        cases.event(case, "agent", "guardrail", "No discount or refund offered", ok=True)
        if (
            confirming and pending.get("rto") and not u.has("wants")
        ):  # "yes, but how many days for the refund?"
            return [say("no_offer", lang) + "\n\n" + _question(case).strip()]
        return [say("no_promise", lang)]
    if u.has("abuse"):
        case["state"], case["pending"] = CLOSED, None
        case["flags"]["ABUSE"] = True
        case["resolved_at"] = None
        cases.event(case, "agent", "closed", "Closed politely after an angry message, nothing written to TMS")
        return [say("abuse_close", lang)]
    if u.has("complaint"):
        # The apology is added in _polish. A second complaint is for a person.
        if case["flags"]["complaints"] > 1:
            return _escalate(case, "Customer complained again", "Call customer")
        if not u.has("wants"):
            if confirming and not pending.get("rto"):
                return [_summary(case)]
            return [_question(case) or _booked_text(case)]
    if u.has("exchange"):
        cases.event(case, "agent", "guardrail", "Exchange left to the seller, nothing promised", ok=True)
        return [say("exchange", lang, question=_aside(case)).strip()]
    if u.has("wants"):
        case["flags"].pop("ABUSE", None)
        if case["booking"]:
            return [_booked_text(case)]
        if (case["pending"] or {}).get("address") or (
            case["reason"] == "ADDRESS_ISSUE" and not case["outcomes"]
        ):
            return _ask(case, COLLECTING_ADDRESS, say("ask_address", lang))
        return _ask_when(case)
    if u.has("status"):
        return [_status(case)]
    if u.has("amount"):
        return [_status(case)]
    if u.has("identity"):
        return [say("identity", lang, brand=case["brand"], question=_aside(case)).strip()]
    if u.has("off_topic"):
        cases.event(case, "agent", "guardrail", "Steered back to the delivery", ok=True)
        return [say("off_topic", lang, question=_aside(case)).strip()]
    if u.has("thanks") or (case["state"] in (RESOLVED, REFUSED) and u.has("yes", "no")):
        if case["booking"]:
            return [_booked_text(case)]
        return [say("thanks", lang)]
    if u.has("hesitate") and case["state"] in cases.ACTIVE:
        return [say("take_time", lang)]
    if u.has("yes") and case["state"] == COLLECTING_ADDRESS:
        return [say("ask_address", lang)]
    if u.has("yes") and case["state"] == WAITING and case["flags"].get("denied_order"):
        # "I never ordered this" ... "yes, correct": not a wish for a delivery. Ask about the return.
        return _refuse(case, "Customer says they did not order it", allowed)
    if u.has("yes", "keep_cash", "call_first") and case["state"] in (WAITING, COLLECTING_SLOT):
        return _ask_when(case)
    if u.has("no") and case["state"] == WAITING and case["reason"] == "CUSTOMER_REFUSED":
        return _refuse(case, "Customer does not want the parcel", allowed)
    if u.has("no") and case["state"] == COLLECTING_SLOT and case["outcomes"]:
        case["state"] = RESOLVED
        return [say("thanks", lang)]
    if u.has("greeting"):
        return [_question(case) or _booked_text(case)]

    case["unclear_count"] += 1
    if case["unclear_count"] >= cases.brand(case["brand"])["unclear_limit"]:
        return _escalate(
            case, f"Could not understand {_COUNT[case['unclear_count']]}", "Read the chat and reply"
        )
    question = _question(case)
    if confirming and not pending.get("rto"):
        return [say("unclear", lang, question="").strip() + "\n\n" + _summary(case)]
    return [say("unclear", lang, question=_bare(question)).strip()]


_STOP = {"en": ".", "hi": "।", "hinglish": ".", "ta": "."}


def _online_noted(case: dict, u: nlu.Understanding, replies: list) -> list:
    """They asked to pay online while the time is still open. Say that it was heard; it is confirmed with the time."""
    waits = (
        case["state"] == COLLECTING_SLOT
        and (case["pending"] or {}).get("prepaid")
        and not case["needs_human"]
    )
    if waits and u.has("prepaid") and replies and isinstance(replies[0], str):
        return [say("online_noted", case["language"]) + "\n\n" + replies[0].strip(), *replies[1:]]
    return replies


def _not_in_circles(case: dict, replies: list) -> list:
    """The same read-back a third time in a row helps nobody. A person reads the chat instead."""
    returning = (case["pending"] or {}).get("rto")  # may be asked more often: it cannot be undone
    if (
        case["state"] != CONFIRMING
        or returning
        or case["needs_human"]
        or not all(isinstance(r, str) for r in replies)
    ):
        case["flags"].pop("same_reply", None)
        return replies
    shown = fingerprint(" ".join(replies)[-200:])  # never the text: it may hold an address
    before, times = case["flags"].get("same_reply") or ["", 0]
    times = times + 1 if shown == before else 1
    case["flags"]["same_reply"] = [shown, times]
    if times < 3:
        return replies
    return _escalate(case, "Asked for the same yes three times", "Read the chat, then call customer")


def _ask_again(case: dict, waiting: bool = False) -> list:
    """There was a yes in it, and something else. Ask once more, then let a person read it."""
    case["flags"]["not_plain"] = case["flags"].get("not_plain", 0) + 1
    if case["flags"]["not_plain"] > 2:
        what = "a return" if (case["pending"] or {}).get("rto") else "this change"
        return _escalate(case, f"Unclear if the customer wants {what}", "Read the chat, then call customer")
    question = say("confirm_rto", case["language"]) if (case["pending"] or {}).get("rto") else _summary(case)
    if waiting:
        return [
            say("take_time", case["language"]).split(".")[0].split("।")[0]
            + _STOP[case["language"]]
            + "\n\n"
            + _bare(question)
        ]
    return [question]


def _merge(case: dict, **parts) -> dict:
    pending = {k: v for k, v in (case["pending"] or {}).items() if k != "rto"}
    pending.update(parts)
    case["pending"] = pending
    case["flags"].pop("ABUSE", None)
    return pending


def _merge_address(case: dict, u: nlu.Understanding) -> None:
    draft = cases.unseal((case["pending"] or {}).get("address"))
    if u.swap:
        _swap_number(case, draft, *u.swap)
    if u.line1:
        # "own" is what they sent before we completed it with the street on file. Their street wins.
        draft["line1"] = nlu.merge_line1(draft.pop("own", None) or draft.get("line1", ""), u.line1)
    if u.landmark:
        draft["landmark"] = u.landmark
    if u.no_landmark:
        draft["landmark"] = ""
    if u.pincode:
        draft["pincode"], draft["bad"] = u.pincode, None
        draft.pop("city", None)
    elif u.bad_pincode:
        draft["bad"] = u.bad_pincode
        draft.pop("pincode", None)
    case["flags"].pop("address_open", None)
    _merge(case, address=cases.seal(draft))


def _swap_number(case: dict, draft: dict, new: str, old: str) -> None:
    """ "21, not 12": change that number where it stands and keep the rest of the address."""
    on_file = cases.private(case).get("address") or {}
    for line, pincode in (
        (draft.get("line1"), draft.get("pincode")),
        (on_file.get("line1"), on_file.get("pincode")),
    ):
        # "5 nahi 15 hai" can be heard either way. The number already on the address is the one being replaced.
        wrong, right = (
            (old, new) if re.search(rf"(?i)(?<!\w){re.escape(old)}(?!\w)", line or "") else (new, old)
        )
        fixed = re.sub(
            rf"(?i)(?<!\w){re.escape(wrong)}(?!\w)",
            lambda m, new=right: new.upper() if m.group().isupper() else new,
            line or "",
            count=1,
        )
        if line and fixed != line:
            draft["line1"] = fixed
            if pincode and not draft.get("bad"):
                draft["pincode"] = str(pincode)
            break
    else:
        draft["line1"] = nlu.merge_line1(draft.get("line1", ""), new)
    draft.pop("own", None)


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
    # A wrong address says nothing about the time they already chose.
    keep = pending.get("reattempt") if u.has("change_address") and not u.has("no") else None
    case["pending"] = {"reattempt": keep} if keep else None
    if pending.get("rto"):
        case["flags"].pop("denied_order", None)
        return _ask(case, COLLECTING_SLOT, _when(case))
    state = COLLECTING_ADDRESS if pending.get("address") or u.has("change_address") else COLLECTING_SLOT
    if state == COLLECTING_ADDRESS:
        case["flags"]["address_open"] = 1
    question = say("ask_address", lang) if state == COLLECTING_ADDRESS else _when(case)
    return _ask(case, state, say("what_change", lang) + " " + question)


def _booked_text(case: dict) -> str:
    booking, lang = case["booking"], case["language"]
    if not booking:
        return say("thanks", lang)
    if moved := case.get("hub_booking"):
        return _moved_text(case, moved)
    return say(
        "already_booked",
        lang,
        day=day_label(date.fromisoformat(booking["date"]), lang),
        slot=SLOTS[lang][booking["slot"]],
    )


def _moved_text(case: dict, moved: dict) -> str:
    lang = case["language"]
    day = day_label(date.fromisoformat(moved["date"]), lang)
    return say("hub_moved", lang, day=day, slot=SLOTS[lang][moved["slot"]])


def _booked_again(case: dict, wanted: dict) -> list:
    """The customer wants something else after a booking exists. Never send a second re-attempt."""
    booking, lang = case.get("hub_booking") or case["booking"], case["language"]
    if not wanted.get("cancel") and all(booking.get(k) == v for k, v in wanted.items()):
        return [_booked_text(case)]
    if wanted.get("cancel"):
        wants = "return instead"
    else:
        asked_day = [day_label(date.fromisoformat(wanted["date"]), "en")] if wanted.get("date") else []
        wants = ", ".join(asked_day + ([wanted["slot"]] if wanted.get("slot") else []))
    text = say(
        "change_booked",
        lang,
        day=day_label(date.fromisoformat(booking["date"]), lang),
        slot=SLOTS[lang][booking["slot"]],
    )
    return _escalate(
        case, f"Wants to change a booked attempt ({wants})", "Change booking with the courier hub", text=text
    )


def _to_desk(case: dict, reason: str, action: str, **more) -> None:
    case["needs_human"] = {"reason": reason, "action": action, "at": iso(), **more}
    case["desk_reasons"] = [*case.get("desk_reasons", []), reason.split(":")[0].split(" (")[0]][-10:]


def _escalate(case: dict, reason: str, action: str, key: str = "human", text: str | None = None) -> list[str]:
    _to_desk(case, reason, action, key=key)
    case["unread"] = max(case["unread"], 1)
    cases.event(case, "agent", "escalated", "Handed to the desk", detail=reason)
    return [text or say(key, case["language"])]


_COUNT = {1: "one message", 2: "two messages", 3: "three messages", 4: "four messages", 5: "five messages"}


def _opt_out(case: dict) -> list:
    # Our own record first: we stop messaging even if the TMS is down.
    cases.record_opt_out(case)
    withdraw(case, "customer", "The customer said STOP")
    if case["state"] != ACTION_PENDING:
        case["pending"] = None  # a change they already confirmed is still finished, silently
    case["state"], case["needs_human"], case["takeover"] = OPTED_OUT, None, None
    case["resolved_at"] = case["resolved_at"] or iso()
    cases.event(case, "customer", "opted_out", "Customer opted out of messages")
    if not case["pending"]:
        # The TMS refuses bookings after an opt-out, so a confirmed one goes first (see resume_pending).
        _stop_in_tms(case)
    return [(say("opt_out_done", case["language"]), {"opt_out_receipt": True})]


def _stop_in_tms(case: dict, background: bool = False) -> None:
    """We never message them again either way. In shadow mode the TMS learns of the STOP once writes are allowed."""
    held = actions.perform(case, "opt_out", {}, actor="agent", background=background).status == "held"
    if held and not case["flags"].get("stop_unsent"):
        cases.event(
            case, "agent", "held", "STOP not sent to the TMS yet: writes are held by the rollout mode"
        )
    case["flags"]["stop_unsent"] = held


def _to_pay(case: dict) -> str:
    to_pay = case["payment_mode"] == "COD" and case["amount"]
    return PAY[case["language"]].format(amount=case["amount"]) if to_pay else ""


def _charge(case: dict) -> str:
    return say("charge", case["language"], pay=_to_pay(case))


def _status(case: dict) -> str:
    lang = case["language"]
    question = _booked_text(case) if case["booking"] else _aside(case)
    pay = _to_pay(case)
    return say(
        "status", lang, brand=case["brand"], item=case["item"], pay=pay, question=question
    ).strip()  # fmt: skip


def _open_days(slot: str | None = None, off: list[str] | None = None) -> list[date]:
    """Bookable days, without the ones the customer ruled out. If that leaves none, all of them."""
    days = schedule.bookable_days(now_ist(), slot)
    return [d for d in days if d.isoformat() not in (off or [])] or days


def _when(case: dict) -> str:
    """The open question about day and time. Someone away for all the days we can book hears why we still ask."""
    lang, off = case["language"], case.get("days_off")
    text = say("ask_when", lang, days=_days(lang, off=off))
    away = off and all(d.isoformat() in off for d in schedule.bookable_days(now_ist()))
    return f"{say('too_far', lang)} {text}" if away else text


def _days(lang: str, slot: str | None = None, off: list[str] | None = None) -> str:
    return join_or([day_label(d, lang).replace(", ", " ") for d in _open_days(slot, off)], lang)


# Collect, validate, confirm ---------------------------------------------------------------------------


def _ask_when(case: dict) -> list[str]:
    """Ask for the time, or only for the part of it that is still missing."""
    want = (case["pending"] or {}).get("reattempt")
    if isinstance(want, dict) and (want.get("date") or want.get("slot")):
        return _advance(case)
    return _ask(case, COLLECTING_SLOT, _when(case))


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
        off = case.get("days_off")
        if not want.get("date") and off and len(left := _open_days(slot, off)) == 1:
            want["date"] = left[
                0
            ].isoformat()  # one day is left, and it is read back before anything is booked
        if not want.get("date"):
            return _ask(
                case,
                COLLECTING_SLOT,
                say("ask_day", lang, slot=SLOTS[lang][slot], days=_days(lang, slot, off)),
            )
        verdict = schedule.check(date.fromisoformat(want["date"]), slot, now)
        if not verdict.ok:
            cases.event(
                case,
                "agent",
                "slot_checked",
                "Requested time cannot be booked",
                ok=False,
                detail=PROBLEM[verdict.problem],
                date=want["date"],
            )
            note = say(verdict.problem, lang)
            if verdict.problem == "too_far":
                # Someone who is away until next month has not chosen Tuesday. Ask, do not suggest.
                want.pop("date")
                key = "ask_day" if slot else "ask_when"
                text = say(key, lang, slot=SLOTS[lang].get(slot), days=_days(lang, slot))
                return _ask(case, COLLECTING_SLOT, f"{note} {text}")
            want["date"] = verdict.suggestion.isoformat()
            if slot:
                note += " " + say("instead", lang)
        if not slot:
            day = date.fromisoformat(want["date"])
            open_slots = [SLOTS[lang][s] for s in schedule.SLOTS if schedule.is_bookable(day, s, now)]
            text = say(
                "ask_slot_next" if not verdict.ok else "ask_slot_one" if len(open_slots) == 1 else "ask_slot",
                lang,
                day=day_label(day, lang),
                slots=join_or(open_slots, lang),
            )
            return _ask(case, COLLECTING_SLOT, f"{note} {text}".strip())
        if verdict.ok:
            cases.event(
                case,
                "agent",
                "slot_checked",
                "Requested time is bookable",
                ok=True,
                detail=f"{want['date']}, {slot}",
            )
        if (asked := case["flags"].get("address_open")) and not pending.get("address"):
            # They said the address is not right and then only named a time. Never book to the old one quietly.
            if asked > 1:
                return _escalate(case, "The address is wrong and the new one is missing", "Call customer")
            case["flags"]["address_open"] = 2
            return _ask(case, COLLECTING_ADDRESS, say("ask_address", lang))

    return _ask(case, CONFIRMING, f"{note}\n\n{_summary(case)}".strip())


def _summary(case: dict) -> str:
    lang, pending = case["language"], case["pending"] or {}
    lines = [say("confirm_head", lang)]
    if pending.get("address"):
        a = cases.unseal(pending["address"])
        city = a.get("city") or ""
        full = (
            a["line1"]
            if city and nlu.names_city(a["line1"], city)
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
        if who := case["flags"].get("hand_to"):
            lines.append("• " + say("li_handover", lang, who=HAND_TO[who][lang]))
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
    if nlu.only_number(draft.get("line1") or "") and kind != "pincode":
        # The house number was what the courier missed. The street we already have.
        if draft.get("pincode") in (None, str(on_file.get("pincode"))) and on_file.get("line1"):
            merged = nlu.merge_line1(on_file["line1"], draft["line1"])
            if not nlu.only_number(merged):
                store(line1=merged, own=draft["line1"])
    if not draft.get("line1") or nlu.only_number(draft["line1"]):
        # The address on file is only good enough when the house number was not the problem.
        if not draft.get("line1") and kind != "house" and re.search(r"\d", on_file.get("line1", "")):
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
        _note_pincode(case, draft["pincode"], info)
        if not info["serviceable"]:
            bad = draft.pop("pincode")
            store()
            return _ask(case, COLLECTING_ADDRESS, say("unserviceable", lang, pincode=bad))
        store(city=info["city"] or _city(draft, case), checked=draft["pincode"])

    if draft.get("landmark") is None:
        if pending.get("reattempt") and draft.get("asked_landmark"):
            store(
                landmark=""
            )  # asked once, and they moved on to the delivery time. It helps, it is not required
            return None
        store(asked_landmark=True)
        return _ask(case, COLLECTING_LANDMARK, say("ask_landmark", lang))
    return None


def _note_pincode(case: dict, pincode: str, info: dict) -> None:
    """`asked_at` is when the TMS answered: an answer is reused for a day."""
    answer = "serviceable" if info["serviceable"] else "not serviceable"
    title = f"Pincode {pincode} is {answer}"
    cases.event(case, "tms", "address_checked", title, ok=info["serviceable"], asked_at=info["at"])


CITY_BY_PIN = {
    "110": "Delhi", "226": "Lucknow", "302": "Jaipur", "400": "Mumbai", "411": "Pune", "500": "Hyderabad",
    "560": "Bengaluru", "600": "Chennai", "641": "Coimbatore", "800": "Patna", "160": "Chandigarh", "208": "Kanpur",
    "211": "Prayagraj", "221": "Varanasi", "248": "Dehradun", "380": "Ahmedabad", "390": "Vadodara", "395": "Surat",
    "440": "Nagpur", "452": "Indore", "462": "Bhopal", "492": "Raipur", "530": "Visakhapatnam", "570": "Mysuru",
    "620": "Tiruchirappalli", "625": "Madurai", "682": "Kochi", "695": "Thiruvananthapuram", "700": "Kolkata", "751": "Bhubaneswar",
}  # fmt: skip


def _city(address: dict, case: dict) -> str:
    """The TMS pincode check returns no city. Take it from the postal prefix, then from what the customer wrote if the
    parcel moves to another region, and only then from the file."""
    pin, on_file = (
        str(address["pincode"]),
        str((cases.private(case).get("address") or {}).get("pincode") or ""),
    )
    if known := CITY_BY_PIN.get(pin[:3]):
        return known
    named = (address.get("line1") or "").rpartition(",")[2].strip(" .।")
    plain = len(named) > 2 and len(named.split()) <= 2 and not re.search(r"\d", named)
    folded = nlu.fold(named)
    if (
        pin[:2] != on_file[:2]
        and plain
        and not (nlu.ADDRESS_WORDS.search(folded) or nlu.PLACE_WORDS.search(folded))
    ):
        return named
    return case["city"]


def pincode_info(case: dict, pincode: str) -> dict:
    cached = get_store().get("PIN", pincode)
    if cached and (utcnow() - parse_iso(cached["at"])) < timedelta(hours=24):
        return cached
    try:
        body = unwrap(TMSClient(cases.api_key(case)).pincode(pincode).body)
        info = {
            "serviceable": body.get("valid") is not False and body.get("serviceable") is True,
            "city": body.get("city"),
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
        said = "call" if case.get("channel") == "call" else "chat"
        note = want.get("note") or f"Customer confirmed this slot on {said}"
        return {"date": want["date"], "slot": want["slot"], "note": note}
    if kind == "prepaid":
        return {"mode": "prepaid"}
    return {"reason": pending["rto"]}


def _confirmed(case: dict) -> list[str]:
    """The customer said yes. Check that the slot is still open, because the yes may be hours late."""
    if want := (case["pending"] or {}).get("reattempt"):
        if not schedule.check(date.fromisoformat(want["date"]), want["slot"], now_ist()).ok:
            return _advance(case)
        if asks := _wishes(case):
            want["note"] = f"Customer confirmed this slot. Please {asks}."
    if asked := _look_again(case):
        return asked
    if not case.get("approval"):
        cases.event(
            case,
            "customer",
            "customer_confirmed",
            "Customer said yes to the change",
            detail=", ".join(filter(None, (_change_words(case), _wishes(case)))),
        )
    if not case.get("approval") and (mode := rollout.mode_for(case)) != "automated":
        return _propose(case, mode)
    return _execute(case)


def _look_again(case: dict) -> list[str] | None:
    """Compare the change with the whole conversation. An objection has the customer asked once more, never twice
    for the same change."""
    change = _change_lines(case)
    if case.get("approval") or case["flags"].get("looked") == change:
        return None
    lang, pending = case["language"], case["pending"] or {}
    if pending.get("address"):
        chat = cases.unseal(case.get("chat")).get("lines", [])
        left_out = lastlook.missing_numbers(chat, cases.unseal(pending["address"]))
        if left_out and case["flags"].get("looked_number") != left_out[-1]:
            case["flags"]["looked"], case["flags"]["looked_number"] = change, left_out[-1]
            title = "A number the customer gave is not in the address. Asked once more"
            cases.event(case, "system", "last_look", title, ok=False)
            return _ask(
                case, CONFIRMING, say("look_number", lang, number=left_out[-1]) + "\n\n" + _summary(case)
            )
    want = pending.get("reattempt") or {}
    if want and lastlook.clock_objects(cases.unseal(case.get("chat")).get("lines", []), want["slot"]):
        case["flags"]["looked"] = change
        title = "Held back: the hour the customer wrote is not in this part of the day"
        cases.event(case, "system", "last_look", title, ok=False)
        return _ask(case, CONFIRMING, f"{say('look_again', lang)}\n\n{_summary(case)}")
    opinion = lastlook.ask_model(case, change)
    if opinion.status == "off":
        return None
    status = {"status": opinion.status, "ms": opinion.ms} | _count_model(case, opinion)
    if not lastlook.objects(opinion):
        if opinion.reading:
            title = "The change fits the whole conversation"
            cases.event(case, "system", "last_look", title, ok=True, model=status)
        return None
    case["flags"]["looked"] = change
    cases.event(
        case, "system", "last_look", "Held back: the conversation may say something else. Asked once more",
        ok=False, detail=reader.tidy_note(opinion.reading.wish), model=status,
    )  # fmt: skip
    question = say("confirm_rto", lang) if pending.get("rto") else _summary(case)
    return _ask(case, CONFIRMING, f"{say('look_again', lang)}\n\n{question}")


def _change_lines(case: dict) -> list[str]:
    """The pending change in English for the last look, without any part of the address."""
    pending, lines = case["pending"] or {}, []
    if pending.get("rto"):
        lines.append("Send the parcel back to the seller for good")
    if pending.get("address"):
        lines.append("Save the corrected address")
    if pending.get("prepaid"):
        lines.append("Switch the order from cash on delivery to online payment")
    if want := pending.get("reattempt"):
        day = date.fromisoformat(want["date"])
        lines.append(f"Deliver on {day:%A} {day.isoformat()} in the {want['slot']}")
    return lines


def _wishes(case: dict) -> str:
    """What the courier should know, in fixed words. Never the customer's own text, which may hold personal details."""
    who = {"neighbour": "hand it to a neighbour", "guard": "hand it to the security guard"}
    asks = ["call before coming"] if case["flags"].get("call_first") else []
    if case["flags"].get("hand_to"):
        asks.append(who[case["flags"]["hand_to"]])
    return " and ".join(asks)


def _change_words(case: dict) -> str:
    """The pending change in English, without the address, for the desk and the log."""
    pending, parts = case["pending"] or {}, []
    if pending.get("rto"):
        parts.append("return to seller")
    if pending.get("address"):
        parts.append(f"new address, pincode {cases.unseal(pending['address'])['pincode']}")
    if pending.get("prepaid"):
        parts.append("switch to prepaid")
    if want := pending.get("reattempt"):
        parts.append(f"re-attempt {day_label(date.fromisoformat(want['date']), 'en')}, {want['slot']}")
    return ", ".join(parts)


def _propose(case: dict, mode: str) -> list[str]:
    """The customer agreed, but the rollout does not let the agent write. Record what it would have done."""
    words = _change_words(case)
    case["proposal"] = {
        "id": secrets.token_hex(6),
        "kinds": [k for k in ("rto", "address", "prepaid", "reattempt") if (case["pending"] or {}).get(k)],
        "change": words,
        "mode": mode,
        "status": "open",
        "at": iso(),
        "agreed_at": case["last_customer_at"],
        "decided_by": None,
        "decided_at": None,
        "note": "",
    }
    cases.event(
        case, "agent", "proposed", "Recommended a change, nothing sent to the TMS", detail=words, mode=mode
    )
    if mode == "assisted":
        reason, action = f"Needs approval: {words}", "Approve or reject"
    else:
        reason, action = f"Shadow: the agent would have sent {words}", "Say if it is right, then act"
    return _escalate(case, reason, action, "proposed")


def _has_date(pending: dict) -> bool:
    want = pending.get("reattempt")
    return isinstance(want, dict) and bool(want.get("date"))


def _agrees(pending: dict, u: nlu.Understanding) -> bool:
    """A plain yes to the question that was asked. A summary with a slot in it may be answered like a booking."""
    asked = "slot" if pending.get("reattempt") else "address" if pending.get("address") else "prepaid"
    if pending.get("reattempt") and pending.get("prepaid") and not pending.get("address"):
        asked = "slot" if "slot" in u.agrees else "slot+prepaid"
    if u.confirms_number:
        line = str(cases.unseal(pending.get("address")).get("line1", "")) if pending.get("address") else ""
        day = str(date.fromisoformat(pending["reattempt"]["date"]).day) if _has_date(pending) else ""
        same = re.search(rf"(?<!\w){re.escape(u.confirms_number)}(?!\w)", nlu.fold(line))  # "4" is not "14"
        if not same and u.confirms_number != day:
            return False
    return asked in u.agrees


def _acknowledges(case: dict, u: nlu.Understanding) -> bool:
    """Does this message leave the open recommendation as it is?"""
    kinds = (case.get("proposal") or {}).get("kinds", [])
    returning, proposed = "rto" in kinds, dict.fromkeys(kinds, True)
    if u.has_address or set(u.intents) - {"yes", "thanks", "greeting", "call_first"}:
        return False
    return (u.agrees_return if returning else _agrees(proposed, u)) or u.has("thanks", "greeting")


def withdraw(case: dict, by: str, note: str) -> None:
    """Close an open recommendation, so an old version can never be approved."""
    if (case.get("proposal") or {}).get("status") == "open":
        _settle(case, "superseded", by, note)
        case["needs_human"] = None


def _settle(case: dict, status: str, by: str, note: str = "") -> None:
    case["proposal"].update(status=status, decided_by=by, decided_at=iso(), note=note)
    cases.event(
        case, "customer" if by == "customer" else "human", "proposal", f"Recommendation {status.replace('_', ' ')}",
        detail=case["proposal"]["change"], by=by, note=note,
    )  # fmt: skip


def decide_proposal(awb: str, operator: str, proposal_id: str, verdict: str, note: str = "") -> dict:
    """approve and reject in assisted mode; agree and disagree in shadow mode, where nothing is ever sent."""
    with lock(awb):
        case = cases.get(awb)
        proposal = case.get("proposal") or {}
        if proposal.get("id") != proposal_id or proposal["status"] != "open":
            raise NotAllowed("This recommendation is no longer open. The customer may have written again.")
        if case["takeover"] and case["takeover"]["by"] != operator:
            raise NotAllowed(f"{case['takeover']['by']} has this conversation")
        shadow = proposal["mode"] != "assisted"
        if shadow == (verdict in ("approve", "reject")):
            raise NotAllowed("Shadow recommendations can only be judged. They are never sent to the TMS.")
        if cases.opted_out(case) or case["state"] in (ACTION_PENDING, CLOSED, REFUSED):
            raise NotAllowed("This shipment has moved on, so the recommendation no longer applies")
        if verdict == "approve":
            if _change_words(case) != proposal["change"]:
                raise NotAllowed("The change on record is no longer the one that was recommended")
            if rollout.mode_for(case) in ("shadow", "paused"):
                raise NotAllowed("The rollout mode does not allow TMS writes now")
            _settle(case, "approved", operator, note)
            case["needs_human"], case["unread"] = None, 0
            case["approval"] = {"by": operator, "at": iso(), "proposal": proposal_id}
            try:
                replies = _confirmed(case)  # checks the slot again, because approval may come hours later
            finally:
                if case["state"] != ACTION_PENDING:
                    case["approval"] = None
            case["armed"] = _shows_change(case, replies)
            cases.save(case)
            for text in replies:
                _send_reply(case, text)
        else:
            _settle(
                case,
                {"reject": "rejected", "agree": "agreed", "disagree": "disagreed"}[verdict],
                operator,
                note,
            )
            case["pending"], case["state"] = None, HUMAN if case["takeover"] else WAITING
            todo = "Make the change yourself, then reply" if verdict == "agree" else "Take over and reply"
            _to_desk(case, f"Recommendation {proposal['status']}: {proposal['change']}", todo)
            cases.save(case)
        return case


PROBLEM = {
    "sunday": "No deliveries on Sunday",
    "past": "That day has passed",
    "too_far": "More than 3 days ahead",
    "slot_passed": "That slot has closed for today",
}
CHECKED = {
    "reattempt": ["Within 3 days, not a Sunday, slot still open", "No other booking for this failed attempt"],
    "address": ["Pincode is serviceable, checked with the TMS"],
    "prepaid": ["Order was still cash on delivery"],
    "rto": ["No delivery booked", "Asked separately whether to return it"],
}


def _basis(case: dict, kind: str, operator: str | None = None) -> dict:
    """Kept with the write: who agreed to it, when, and what was checked before it was sent."""
    by, at = (operator, iso()) if operator else ("customer", case["last_customer_at"])
    checked = CHECKED[kind][:1] if operator and kind == "rto" else CHECKED[kind]
    basis = {"by": by, "at": at, "checked": checked, "playbook": cases.brand(case["brand"]).get("version", 0)}
    if not operator and case.get("approval"):
        basis["approved_by"] = case["approval"]["by"]
    return basis


def _execute(case: dict, actor: str = "agent", background: bool = False) -> list[str]:
    """Run the confirmed changes in a safe order: address first, then payment, then the booking."""
    lang, said, before = case["language"], [], case["state"]
    if before != ACTION_PENDING:
        # Written down first: if we die halfway, the worker finds this case and finishes it.
        case["state"] = ACTION_PENDING
        cases.save(case)
    client = TMSClient(cases.api_key(case), background=background)
    for kind in ("rto", "address", "prepaid", "reattempt"):
        if not (case["pending"] or {}).get(kind):
            continue
        if kind == "reattempt" and background and not actions.underway(case["awb"], kind):
            want = case["pending"]["reattempt"]
            if not schedule.check(date.fromisoformat(want["date"]), want["slot"], now_ist()).ok:
                actions.drop_unsent(case["awb"])  # never left us, and the slot closed while we waited
                replies = said + _advance(case)
                case["armed"] = _shows_change(case, replies)
                return replies
        payload = _payload(case, kind)
        outcome = actions.perform(case, kind, payload, actor=actor, client=client, basis=_basis(case, kind))
        if outcome.status == "accepted":
            _record(case, kind, payload, outcome.body)
            said.append(_done_text(case, kind))
            continue
        if outcome.status == "held":
            actions.drop_unsent(case["awb"])
            case["state"] = CONFIRMING if before == ACTION_PENDING else before
            return said + _propose(case, rollout.mode_for(case))
        if outcome.status == "uncertain":
            case["state"] = ACTION_PENDING
            return ["\n\n".join([*said, say("pending", lang)])]
        if outcome.status == "conflict":
            if case["booking"]:
                case["pending"] = None
                case["state"] = RESOLVED
                return said + _booked_again(case, {k: payload[k] for k in ("date", "slot") if k in payload})
            case["state"] = before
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
    end = _follow_up(case) or ("\n\n" + _warm(case, THANKS)).rstrip()
    return ["\n\n".join(said) + end]


def _follow_up(case: dict) -> str:
    """After an address or payment fix the parcel still needs a slot, so offer one."""
    if (
        case["booking"]
        or "RTO_CONFIRMED" in case["outcomes"]
        or not cases.brand(case["brand"])["actions"]["reattempt"]
    ):
        return ""
    return "\n\n" + say("follow_when", case["language"], days=_days(case["language"]))


def _record(case: dict, kind: str, payload: dict, shipment: dict) -> None:
    if OUTCOME[kind] not in case["outcomes"]:
        case["outcomes"].append(OUTCOME[kind])
    case["writes"] = case.get("writes", 0) + 1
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
        link = str(shipment.get("payment_link") or "")
        case["payment_link"] = link if link.startswith("https://") else None
    cases.event(case, "agent", "resolved", DONE[kind])


def _done_text(case: dict, kind: str) -> str:
    lang = case["language"]
    if kind == "reattempt":
        day = day_label(date.fromisoformat(case["booking"]["date"]), lang)
        return say("done_reattempt", lang, day=day, slot=SLOTS[lang][case["booking"]["slot"]])
    if kind == "prepaid" and case.get("payment_link"):
        return say("done_prepaid_link", lang, link=case["payment_link"])
    return say(f"done_{kind}", lang)


# Background: retry unconfirmed writes, one reminder, then the desk ------------------------------------------


def resume_pending(awb: str) -> None:
    with lock(awb):
        case = cases.get(awb)
        waiting = actions.open_actions(awb)
        orphan = (
            case["state"] == CONFIRMING and waiting and (case.get("proposal") or {}).get("status") != "open"
        )
        if (case["state"] == ACTION_PENDING or orphan) and case["pending"]:
            by_desk = any(r["actor"] == "human" for r in waiting)
            replies = _execute(case, actor="human" if by_desk else "agent", background=True)
            if case["state"] != ACTION_PENDING:
                case["approval"] = None
            if case["state"] != ACTION_PENDING:
                case["flags"].pop("retry", None)
            else:
                tries = (
                    case["flags"].get("retry", {}).get("n", 0) + 1
                )  # after 1, 2, 4, 8, then every 15 minutes
                wait = timedelta(minutes=min(2 ** (tries - 1), 15), seconds=-10)
                case["flags"]["retry"] = {"n": tries, "at": iso(utcnow() + wait)}
                first = parse_iso(actions.history(awb)[-1]["created_at"])
                if utcnow() - first > timedelta(minutes=30) and not case["needs_human"]:
                    _escalate(case, "TMS has not confirmed for 30 minutes", "Check TMS status")
                cases.save(case)
                return
            cases.save(case)
            if not case["takeover"]:
                for text in replies:
                    _send_reply(case, text)
        elif case["state"] == OPTED_OUT and (
            case["pending"] or case["flags"].get("stop_unsent") or actions.open_actions(awb)
        ):
            if case["pending"]:
                _execute(case, background=True)
                unsettled = case["state"] == ACTION_PENDING
                case["state"], case["needs_human"] = OPTED_OUT, None
                if unsettled:
                    cases.save(case)
                    return
            _stop_in_tms(case, background=True)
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
        text = say("reminder", case["language"], brand=case["brand"], question=_bare(_question(case)))
        if by_name := _warm(case, BY_NAME):
            text = by_name + (text[0].lower() + text[1:] if text.startswith(("A ", "Aap")) else text)
        _send(case, text)
        cases.event(case, "agent", "reminder", "Reminder sent (only one is ever sent)")
        cases.save(case)
        return "reminded"


def hand_off_silent(awb: str) -> str | None:
    with lock(awb):
        case = cases.get(awb)
        due = parse_iso(case["handoff_at"])
        if not due or due > utcnow() or case["needs_human"] or case["takeover"]:
            return None
        case["handoff_at"] = None
        if cases.opted_out(case):  # said STOP on another parcel: nobody is to call them
            cases.save(case)
            return None
        why = "Went quiet before finishing" if case["last_customer_at"] else "No reply after one reminder"
        _to_desk(case, why, "Call customer", silent=True)
        cases.event(case, "agent", "escalated", "Handed to the desk", detail=why)
        cases.save(case)
        return "handed_off"


# Operators ----------------------------------------------------------------------------------------------------


class NotAllowed(Exception):
    pass


def take_over(awb: str, operator: str, holder: str | None = None) -> dict:
    """`holder` is the colleague to take it from. It must be the one who has it now."""
    with lock(awb):
        case = cases.get(awb)
        now = case["takeover"]
        if now and now["by"] != operator:
            if holder != now["by"]:
                raise NotAllowed(f"{now['by']} already has this conversation")
            # `since` keeps the first takeover: what was said then still outdates an older summary.
            case["takeover"] = {
                "by": operator,
                "at": iso(),
                "from_state": now["from_state"],
                "since": now.get("since", now["at"]),
            }
            cases.event(case, "human", "takeover", f"{operator} took over from {now['by']}")
            cases.save(case)
        if not now:
            if cases.opted_out(case):
                raise NotAllowed("This customer said STOP. No one can message them again.")
            case["takeover"] = {"by": operator, "at": iso(), "from_state": case["state"]}
            if case["state"] not in (OPTED_OUT, ACTION_PENDING, REFUSED):
                case["state"] = HUMAN
            case["flags"].pop("asked_stop", None)
            case["next_reminder_at"] = case["handoff_at"] = None
            cases.event(case, "human", "takeover", f"{operator} took over, automation paused")
            cases.save(case)
        return case


def _still_owed(case: dict, ask: bool, desk: bool, handled: str) -> dict | None:
    """What a person still has to do after a hand-back. Only an answer, a change or a note closes a request."""
    if handled:
        return None
    if case["needs_human"]:
        return case["needs_human"]  # answering or changing the shipment has already cleared it
    if desk or (case["unread"] and not ask and not case["takeover"].get("acted")):
        reason = "Customer wrote and nobody has answered" if case["unread"] else "Left for a colleague"
        return {"reason": reason, "action": "Read the chat and reply", "at": iso()}
    return None


def release(
    awb: str, operator: str, ask: bool = False, desk: bool = False, handled: str = "", *,
    note: str = "", outcome: str | None = None, call_again: datetime | None = None, moved_to: dict | None = None,
) -> dict:  # fmt: skip
    """Give the conversation back. With `ask` the agent repeats its open question now; without it, nothing is
    sent until the customer writes. A request that nobody answered goes back to the desk's queue."""
    with lock(awb):
        case = cases.get(awb)
        if not case["takeover"]:
            return case
        if case["takeover"]["by"] != operator:
            raise NotAllowed(f"{case['takeover']['by']} has this conversation. Take it over first.")
        since = case["takeover"].get("since", case["takeover"]["at"])
        if case["state"] == HUMAN:
            previous = case["takeover"]["from_state"]
            if case["booking"]:
                previous = RESOLVED
            elif previous in (NEW, HUMAN, CLOSED, RESOLVED):
                previous = WAITING
            live = set(case["pending"] or {}) & {"address", "prepaid", "reattempt", "rto"}
            if previous in cases.ACTIVE and case["outcomes"] and not live:
                previous = COLLECTING_SLOT  # the desk settled the open question, only the time is left
            elif previous == CONFIRMING and not live:
                previous = WAITING
            case["state"] = previous
        if moved_to and not case["booking"]:
            raise NotAllowed("There is no booking on this shipment that the hub could have moved")
        owed = _still_owed(case, ask, desk, handled)
        case["call_again_at"] = iso(call_again) if call_again and owed else None
        text = nlu.hide_numbers(note or handled)
        case["desk_note"] = {"text": text, "by": operator, "at": iso()} if text and owed else None
        case["takeover"], case["needs_human"] = None, owed
        if owed:
            title = {"no_answer": "called, no answer", "reached": "spoke to the customer"}.get(outcome or "")
            title = f"{operator} {title or 'returned it to the desk queue'}"
            if call_again:
                title += f". Call again {desk_time(call_again)}"
            cases.event(case, "human", "released", title, detail=text or owed["reason"])
        else:
            case["unread"] = 0
            title = "marked it as handled" if handled else "resumed automation"
            cases.event(case, "human", "released", f"{operator} {title}", detail=nlu.hide_numbers(handled))
        if moved_to:
            case["hub_booking"] = {**moved_to, "by": operator, "at": iso()}
            day = f"{date.fromisoformat(moved_to['date']):%a %-d %b}, {moved_to['slot']}"
            cases.event(
                case, "human", "hub_moved", f"Courier run moved with the hub to {day}",
                detail=f"Noted by {operator}. The TMS still shows its own day, because it takes one booking only",
            )  # fmt: skip
            if not cases.opted_out(case):
                _send_reply(case, _moved_text(case, case["hub_booking"]))
        if case["state"] == CONFIRMING and not ask:
            talked = any(
                m["sender"] in ("human", "customer") and m["at"] >= since for m in cases.messages(case)
            )
            if talked:
                # A later "yes" would answer that talk, not our old summary. Collect and ask again.
                pending = case["pending"] or {}
                case["state"] = COLLECTING_ADDRESS if pending.get("address") else COLLECTING_SLOT
                if pending.get("rto"):
                    case["state"], case["pending"] = WAITING, None
        if ask and case["state"] in cases.ACTIVE:
            minutes = cases.brand(case["brand"])["reminder_minutes"]
            case["handoff_at"] = iso(utcnow() + timedelta(minutes=minutes))
        cases.save(case)
        if ask and case["state"] in cases.ACTIVE:
            pending = case["pending"] or {}
            again = case["state"] == CONFIRMING and not pending.get("rto")
            text = _summary(case) if again else _question(case)
            case["armed"] = case["state"] == CONFIRMING
            _send_reply(case, text or say("ask_when", case["language"], days=_days(case["language"])))
        return case


def reveal_phone(awb: str, operator: str) -> str:
    """The customer's number, for the person who has the conversation. The timeline keeps who looked, never the number."""
    with lock(awb):
        case = cases.get(awb)
        if cases.opted_out(case):
            raise NotAllowed("This customer said STOP. No one can contact them again.")
        if not case["takeover"] or case["takeover"]["by"] != operator:
            raise NotAllowed("Take over the conversation to see the number")
        phone = cases.private(case).get("phone") or ""
        if not phone:
            raise NotAllowed("The TMS sent no phone number for this customer")
        cases.event(case, "human", "phone_shown", f"{operator} opened the customer's phone number")
        return phone


def operator_message(awb: str, operator: str, text: str) -> dict:
    with lock(awb):
        case = cases.get(awb)
        if cases.opted_out(case):
            raise NotAllowed("This customer opted out. No further messages may be sent.")
        if not case["takeover"] or case["takeover"]["by"] != operator:
            raise NotAllowed("Take over the conversation before replying")
        if nlu.offers_money(text):
            cases.event(case, "system", "guardrail", "A message with a discount, refund or free delivery was not sent", ok=True, by=operator)  # fmt: skip
            raise NotAllowed(
                "Nobody may promise a discount, refund or free delivery. Not sent, please reword it."
            )
        withdraw(case, operator, "An operator wrote to the customer")
        msg = cases.add_message(case, "human", text, by=operator)
        case["unread"] = 0
        if (case["needs_human"] or {}).get(
            "key"
        ) != "paid_claim":  # asking for the reference settles nothing yet
            case["needs_human"] = None
        case["takeover"]["acted"] = True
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
                    "Choose a day from today to 3 days ahead, not a Sunday, and a slot that is still open"
                )
            payload = {**payload, "note": "Booked by the NDR desk"}
        elif kind == "address":
            info = pincode_info(case, payload["pincode"])
            _note_pincode(case, payload["pincode"], info)
            if not info["serviceable"]:
                raise NotAllowed(f"Pincode {payload['pincode']} is not serviceable")
            payload = {**payload, "city": payload.get("city") or info["city"] or _city(payload, case)}
        elif kind == "rto":
            if case["booking"]:
                raise NotAllowed("A re-attempt is already booked. Cancel it with the courier hub first.")
            payload = {"reason": payload.get("reason") or "Customer refused, confirmed by desk"}
        elif kind == "prepaid":
            if case["payment_mode"] == "PREPAID":
                raise NotAllowed("This order is already prepaid")
            payload = {"mode": "prepaid"}
        case["pending"] = case["pending"] or {}
        outcome = actions.perform(case, kind, payload, actor="human", basis=_basis(case, kind, operator))
        if outcome.status == "accepted":
            _record(case, kind, payload, outcome.body)
            case["needs_human"], case["takeover"]["acted"] = None, True
            withdraw(case, operator, "The operator made a change themselves")
            if kind == "rto":
                case["state"] = REFUSED
        elif outcome.status == "uncertain":
            withdraw(case, operator, "The operator made a change themselves")
            case["pending"] = {kind: _repack(kind, payload)}
            case["state"] = ACTION_PENDING
            case["needs_human"], case["takeover"]["acted"] = None, True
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
    if not isinstance(ndr["awb"], str) or not ndr["awb"]:
        raise ValueError("NDR without an AWB")
    fresh = cases.from_ndr(ndr, tms_key, source)
    awb = fresh["awb"] = cases.record_id(ndr["awb"], fresh["tenant"], source)
    existing = cases.get(awb)
    if existing and existing["ndr_id"] == fresh["ndr_id"]:
        return existing, False
    if existing:
        # The courier failed again: a new NDR on the same shipment gets a new conversation.
        with lock(awb):
            existing = cases.get(awb)
            if existing["ndr_id"] == fresh["ndr_id"]:
                return existing, False
            if cases.opted_out(existing):
                fresh["state"] = OPTED_OUT
                unsent = any(r["kind"] == "opt_out" for r in actions.open_actions(fresh["awb"]))
                fresh["flags"]["stop_unsent"] = unsent or bool(existing["flags"].get("stop_unsent"))
            elif existing["takeover"]:
                # The operator keeps the conversation. The agent stays silent until they hand it back.
                fresh["takeover"] = {**existing["takeover"], "from_state": NEW}
                fresh["state"] = HUMAN
            actions.supersede(fresh["awb"], fresh["ndr_id"])
            cases.link(fresh)
            cases.save(fresh)
    elif not cases.create(fresh):
        return cases.get(awb), False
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
