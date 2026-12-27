"""Voice: one automated call to a customer who answered neither the first message nor the reminder.

A call is a thin layer over the chat engine. What the customer says becomes a message, the engine decides, and its
answer is spoken. So every rule of the chat holds on a call too: nothing is written without a clear yes to the exact
change, and STOP is final.

The same call runs over two lines. `phone` needs a Twilio account and stays off without one. `browser` is a call the
visitor of the public demo takes in the page. No phone rings and it is labelled that way everywhere.

A call never asks for an address. The line's speech service hears what is said, and the client does not allow addresses
to reach such services. Address problems stay in the chat and with the desk.
"""

import base64
import hashlib
import hmac
import logging
import re
import secrets
from xml.sax.saxutils import escape, quoteattr

import httpx

from . import cases, engine, rollout, throttle, tms
from .clock import iso, now_ist
from .config import log_failure, settings
from .copy import say
from .store import get_store, lock

log = logging.getLogger("rescue.voice")

MAX_TURNS, MAX_SILENCES = 12, 2
TRIAL_MAX_TURNS, MAX_WAITS = 6, 3  # a trial call follows 10 links: 1 greeting, 6 answers, 3 waits
ONE_CALL = "One call is all a customer gets for one failed delivery"
TMS_DEADLINE_S = 11  # the phone provider hangs up on an answer that takes 15 seconds
ENDED = {"completed", "no_answer", "declined", "failed", "machine", "unknown"}
# Roman Hindi is read out by a Hindi voice, and Hindi speech is written down in Devanagari.
SPOKEN = {"en": "en", "hi": "hi", "hinglish": "hi", "ta": "ta"}
LOCALE = {"en": "en-IN", "hi": "hi-IN", "ta": "ta-IN"}
TWILIO_VOICE = {
    "en": "Google.en-IN-Wavenet-A",
    "hi": "Google.hi-IN-Wavenet-A",
    "ta": "Google.ta-IN-Wavenet-A",
}
KEYS = {
    "yes": {"en": "yes", "hi": "हाँ", "ta": "ஆம்"},
    "return": {"en": "yes, return it", "hi": "हाँ, वापस भेज दो", "ta": "ஆம், திருப்பி அனுப்புங்கள்"},
    "no": {"en": "no", "hi": "नहीं", "ta": "இல்லை"},
    "person": {"en": "I want to talk to a person", "hi": "किसी आदमी से बात करनी है", "ta": "ஒரு நபரிடம் பேச வேண்டும்"},
    "stop": {"en": "STOP", "hi": "STOP", "ta": "STOP"},
}  # fmt: skip


def connected() -> bool:
    return bool(
        settings.twilio_account_sid
        and settings.twilio_auth_token
        and settings.voice_from
        and settings.public_url
    )


def live() -> bool:
    return connected() and settings.voice_live


def _off() -> str | None:
    if not connected():
        return "No telephony account is connected"
    return None if settings.voice_live else "Real calls are switched off"


def status() -> dict:
    """For the desk. `connected` means an account is configured, not that a call was ever made."""
    calls = get_store().get("VOICE", "totals") or {}
    return {
        "connected": connected(),
        "live": live(),
        "numbers_allowed": len(settings.voice_allowed),
        "approved": [f"ending in {n[-2:]}" for n in settings.voice_allowed],
        "cannot_test": cannot_test(),
        "hours": list(settings.voice_hours),
        "daily_limit": settings.voice_daily_limit,
        "phone_calls": calls.get("phone", 0),
        "browser_calls": calls.get("browser", 0),
        "last_refused": get_store().get("VOICE", "refused"),
    }


# May we call? --------------------------------------------------------------------------------------------------


def _nothing_to_say(case: dict) -> str | None:
    """Reasons that hold on any line."""
    if cases.opted_out(case):
        return "The customer said STOP"
    if case["takeover"]:
        return "A person has this conversation"
    if case["outcomes"] or case["state"] not in cases.ACTIVE:
        return "Nothing is left to ask"
    address = case["reason"] == "ADDRESS_ISSUE" and not case["flags"].get("address_stands")
    if address or (case["pending"] or {}).get("address") or case["state"] in ("COLLECTING_ADDRESS", "COLLECTING_LANDMARK"):  # fmt: skip
        return "An address is never asked for on a call"
    if not case["reminder_sent_at"]:
        return "The reminder comes first"
    if case["last_customer_at"]:
        return "The customer is answering in the chat"
    return None


def refusal(case: dict) -> str | None:
    """Why this customer may not be phoned now, or None. Every reason is checked again under the lock."""
    if why := _nothing_to_say(case):
        return why
    ours = case["flags"].get("test_call")  # a practice parcel, made for a phone on the approved list
    if case["source"] != "ops" and not ours:
        return "Test and demo customers are never phoned"
    if rollout.current()["paused"] or rollout.mode_for(case) == "paused":
        return "Automation is switched off"
    if cases.brand(case["brand"])["voice"] != "after_silence" and not ours:
        return "This brand's playbook does not allow calls"
    if get_store().get("CALLED", case["ndr_id"]):
        return "This customer was already called about this delivery"
    if why := _off():
        return why
    if why := _outside_hours():
        return why
    if _number(case) not in settings.voice_allowed:
        return "This number is not on the approved list"
    return None


def _outside_hours() -> str | None:
    first, last = settings.voice_hours
    return None if first <= now_ist().hour < last else f"Calls are made from {first}:00 to {last}:00"


def _number(case: dict) -> str:
    digits = re.sub(r"\D", "", str(cases.private(case).get("phone") or ""))
    return f"+91{digits[-10:]}" if len(digits) >= 10 else ""


# Placing a call -----------------------------------------------------------------------------------------------


def _new(case: dict, line: str) -> dict:
    return {
        "id": secrets.token_hex(16),
        "awb": case["awb"],
        "conversation_id": case["conversation_id"],
        "line": line,
        "status": "placing",
        "at": iso(),
        "ended_at": None,
        "turns": [],
        "silences": 0,
    }


def _save(call: dict) -> None:
    get_store().put("CALL", call["id"], call)
    get_store().put(f"CALLS#{call['awb']}", call["id"], _public(call))


def _public(call: dict) -> dict:
    return {
        **{k: call[k] for k in ("id", "line", "status", "at", "ended_at")},
        "turns": len(call["turns"]),
    }


def calls(awb: str) -> list[dict]:
    return sorted(get_store().query(f"CALLS#{awb}"), key=lambda c: c["at"])


def _count(line: str) -> None:
    get_store().update("VOICE", "totals", lambda d: ({**(d or {}), line: (d or {}).get(line, 0) + 1}, None))


def phone(awb: str) -> dict | None:
    """Place the one call this failed delivery gets. The mark is written first: a call that may have rung is never
    repeated, because the provider offers no way to ask twice for the same call."""
    with lock(awb):
        case = cases.get(awb)
        if refusal(case):
            return None
        if not throttle.take("calls", "all", settings.voice_daily_limit, 86_400):
            return None
        if not get_store().put_if_absent("CALLED", case["ndr_id"], {"at": iso()}):
            return None
        call = _new(case, "phone")
        _save(call)
        base = f"{settings.public_url}/api/voice/twilio/{call['id']}"
        extra = (
            {}
            if settings.voice_trial
            else {"Timeout": "25", "TimeLimit": "240", "MachineDetection": "Enable"}
        )
        try:
            res = _http().post(
                f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Calls.json",
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                data={
                    "To": _number(case), "From": settings.voice_from, "Url": f"{base}/answer", "StatusCallback": f"{base}/status",
                    **extra,
                },
            )  # fmt: skip
            placed = "ringing" if res.status_code < 300 else "failed" if res.status_code < 500 else "unknown"
        except (httpx.ConnectError, httpx.ConnectTimeout):
            placed = "failed"
        except httpx.TransportError:
            placed = "unknown"
        call["status"] = placed
        title = {
            "ringing": "Calling the customer, who answered no message",
            "failed": "The call could not be placed",
            "unknown": "No answer from the phone provider. Not called again, because the phone may have rung",
        }[placed]
        cases.event(case, "agent" if placed == "ringing" else "system", "call_placed", title)
        if placed != "ringing":
            call["ended_at"] = iso()
        else:
            _count("phone")
        _save(call)
        return call


def cannot_test() -> str | None:
    if why := _off():
        return why
    if not settings.voice_allowed:
        return "No phone number is approved yet"
    if rollout.current()["paused"]:
        return "Automation is switched off"
    if why := _outside_hours():
        return why
    return None


def test_call(case: dict, number: str, name: str) -> dict | None:
    """Ring a phone on the approved list about a practice parcel in the TMS sandbox. No customer is involved.
    Every other rule stays: one call for each parcel, the hours, the daily limit, the stop button."""
    awb = case["awb"]
    with lock(awb):
        case = cases.get(awb)
        case["private"] = cases.seal({**cases.private(case), "phone": number})
        case["flags"]["test_call"] = True
        case["reminder_sent_at"] = iso()  # there is nobody to remind
        case["next_reminder_at"] = None
        cases.event(case, name, "call_placed", "Test call to an approved phone requested")
        cases.save(case)
    return phone(awb)


_client: httpx.Client | None = None


def _http() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=10)
    return _client


def set_http_client(client: httpx.Client | None) -> None:
    global _client
    _client = client


def cannot_rehearse(case: dict) -> str | None:
    """Why the page may not ring this demo customer, or None. The reminder is not a reason: it goes out first."""
    if case["source"] != "demo":
        return "Only a demo parcel can be called in the browser"
    if get_store().get("CALLED", case["ndr_id"]):
        return ONE_CALL
    return _nothing_to_say({**case, "reminder_sent_at": case["reminder_sent_at"] or iso()})


def rehearse(case: dict) -> dict:
    """A demo customer who stays silent: the reminder goes out, nobody answers, and the page rings."""
    awb = case["awb"]
    with lock(awb):
        case = cases.get(awb)
        if why := cannot_rehearse(case):
            raise engine.NotAllowed(why)  # before the reminder, so a refused call sends nothing
        if not case["reminder_sent_at"] and not case["last_customer_at"]:
            case["next_reminder_at"] = iso()
            cases.save(case)
            engine.remind(awb)
            case = cases.get(awb)
            case["handoff_at"] = iso()
            cases.save(case)
            engine.hand_off_silent(awb)
            case = cases.get(awb)
        if why := _nothing_to_say(case):
            raise engine.NotAllowed(why)
        if not get_store().put_if_absent("CALLED", case["ndr_id"], {"at": iso()}):
            raise engine.NotAllowed(ONE_CALL)
        call = _new(case, "browser")
        call["status"] = "ringing"
        cases.event(case, "agent", "call_placed", "Browser call offered. No phone rings")
        _count("browser")
        _save(call)
        return call


# The conversation ---------------------------------------------------------------------------------------------


def find(call_id: str, line: str) -> dict | None:
    call = get_store().get("CALL", call_id)
    return call if call and call["line"] == line else None


def answer(call_id: str) -> dict:
    """The customer picked up. Say who is calling and ask the open question."""

    def begin(call: dict, case: dict) -> dict:
        if why := _nothing_to_say(case):
            # They may have written, or said STOP on another parcel, while the phone rang.
            log.info("call not started: %s", why)
            return _say(case, [say("call_bye", SPOKEN[case["language"]])], end="completed")
        call["status"] = "answered"
        call["chat_language"] = case["language"]
        opening = engine.call_opening(case, SPOKEN[case["language"]])
        cases.event(case, "customer", "call_answered", "The customer picked up")
        return _say(case, [opening])

    return _turn(call_id, 0, begin)


def heard(call_id: str, n: int, speech: str = "", digits: str = "", confidence: float | None = None) -> dict:
    """One thing the customer said or typed on the keypad. The same turn sent twice gives the same answer."""

    def reply(call: dict, case: dict) -> dict:
        text = _from_keys(case, digits) if digits else speech.strip()[:1000]
        if not text or (confidence is not None and confidence < 0.4 and not digits):
            call["silences"] += 1
            lang = SPOKEN[case["language"]]
            if call["silences"] > MAX_SILENCES:
                return _say(case, [say("call_bye", lang)], end="completed")
            return _say(case, [say("call_not_heard", lang)])
        call["silences"] = 0
        with tms.deadline(TMS_DEADLINE_S):
            sent = engine.handle(case["awb"], text, channel="call")
        case = cases.get(case["awb"])
        lang = SPOKEN[case["language"]]
        lines = [m["text"] for m in sent] or [say("call_to_team", lang)]
        gave_address = (case["pending"] or {}).get("address")
        if gave_address or case["state"] in ("COLLECTING_ADDRESS", "COLLECTING_LANDMARK"):
            _leave_address_to_chat(case)
            return _say(case, [say("call_address", lang), say("call_bye", lang)], end="completed")
        if _finished(case) or n >= (
            TRIAL_MAX_TURNS if settings.voice_trial and call["line"] == "phone" else MAX_TURNS
        ):
            return _say(case, [*lines, say("call_bye", lang)], end="completed")
        return _say(case, lines)

    return _turn(call_id, n, reply)


def _turn(call_id: str, n: int, fn) -> dict:
    call = get_store().get("CALL", call_id)
    with lock(call["awb"]):
        call = get_store().get("CALL", call_id)
        done = next((t for t in call["turns"] if t["n"] == n), None)
        if done:
            return cases.unseal(done["answer"])
        if call["status"] in ENDED or n != len(call["turns"]):
            return {"say": [], "locale": "en-IN", "end": True, "next": n, "keys": False}
        out = fn(call, cases.get(call["awb"]))
        end = out.pop("status")
        out["next"] = n + 1
        call["turns"].append({"n": n, "at": iso(), "answer": cases.seal(out)})
        if end:
            _end(call, end)
        _save(call)
        return out


def _say(case: dict, lines: list[str], end: str = "") -> dict:
    lang = SPOKEN[case["language"]]
    asking = not end and case["state"] == cases.CONFIRMING
    spoken_lines = [spoken(x, lang) for x in lines]
    if asking:
        rto = (case["pending"] or {}).get("rto")
        spoken_lines.append(say("call_keys_return" if rto else "call_keys", lang))
    return {
        "say": [x for x in spoken_lines if x],
        "locale": LOCALE[lang],
        "end": bool(end),
        "keys": asking,
        "status": end,
    }


def _finished(case: dict) -> bool:
    return bool(
        cases.opted_out(case)
        or case["needs_human"]
        or case["takeover"]
        or case["state"] not in cases.ACTIVE
        or (case["outcomes"] and case["state"] not in (cases.COLLECTING_SLOT, cases.CONFIRMING))
    )


def _leave_address_to_chat(case: dict) -> None:
    why = "The customer's address must be corrected in the chat, not on a call"
    case["needs_human"] = {"reason": why, "action": "Write to the customer for the address", "at": iso()}
    # What they said is not read back here: a speech provider would hear it. The chat asks for it afresh.
    case["state"], case["pending"] = cases.COLLECTING_ADDRESS, None
    case["unread"] = max(case["unread"], 1)
    cases.event(case, "agent", "escalated", "Handed to the desk", detail=why)
    cases.save(case)


def _from_keys(case: dict, digits: str) -> str:
    key, lang = digits.strip()[:1], SPOKEN[case["language"]]
    if key == "9":
        return KEYS["stop"][lang]
    if key == "0":
        return KEYS["person"][lang]
    if case["state"] == cases.CONFIRMING and key in ("1", "2"):
        yes = "return" if (case["pending"] or {}).get("rto") else "yes"
        return KEYS[yes if key == "1" else "no"][lang]
    return ""


_RUPEES = {"en": "{} rupees", "hi": "{} रुपये", "ta": "{} ரூபாய்"}


# The chat says "write", "send" and "reply". On a call the customer says it.
_SAY = {
    "en": (
        (r"\b(reply|confirm|answer|message you|tell you) here\b", r"\1 in the chat"),
        (r"\bReply (?=\w)", "Say "), (r"\breply (?!in the chat)(?=\w)", "say "), (r"\b(?:type|write) ", "say "),
    ),
    "hi": ((r"(?:लिखें|लिखिए)", "बोलें"), (r"यहीं", "चैट पर")),
    "ta": (
        (r"என்று (?:அனுப்புங்கள்|பதிலளிக்கவும்|எழுதுங்கள்)", "என்று சொல்லுங்கள்"),
        (r"இங்கேயே (?=பதில|உறுதி)", "சாட்டிலேயே "), (r"இங்கே (?=பதில|செய்தி)", "சாட்டில் "),
    ),
}  # fmt: skip


def spoken(text: str, lang: str) -> str:
    """Chat text made fit for a voice: no bullets, no symbols a voice would read out or skip."""
    text = text.replace(say("stop_hint", lang), " ")
    text = re.sub(r"[^.।\n]*https?://\S+", " " + say("call_link", lang), text)  # nobody can write down a link
    for written, said in _SAY[lang]:
        text = re.sub(written, said, text)
    text = re.sub(r"₹\s?([\d,]+)", lambda m: _RUPEES[lang].format(m[1].replace(",", "")), text)
    text = re.sub(r"[•*_#\"“”]", " ", text)
    text = re.sub(r"\s*\(([^)]*)\)", r", \1", text)
    text = re.sub(r"\s*\n+\s*", "। " if lang == "hi" else ". ", text.strip())
    text = re.sub(r"([.:!?।,])\s*[.।]", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


# How it ended ---------------------------------------------------------------------------------------------------


def _end(call: dict, status: str) -> None:
    if call["status"] in ENDED:
        return
    call["status"], call["ended_at"] = status, iso()
    with lock(call["awb"]):
        case = cases.get(call["awb"])
        case["channel"] = "chat"
        if case["language"] == SPOKEN.get(call.get("chat_language", ""), "") and call.get("chat_language"):
            case["language"] = call["chat_language"]  # the chat goes on in the script they read
        title = {
            "completed": "The call ended",
            "no_answer": "The customer did not pick up",
            "declined": "The customer declined the call",
            "machine": "A machine answered. No message was left",
            "failed": "The call could not be connected",
        }.get(status, "The call ended")
        if cases.opted_out(case) or not case["last_customer_at"]:
            detail = None if cases.opted_out(case) else "The desk keeps this shipment"
        else:
            detail = cases.next_step(case)
        cases.event(case, "system", "call_ended", title, detail=detail)
        cases.save(case)


def finish(call_id: str, status: str) -> None:
    """The line reports how the call went. Repeated and late reports change nothing."""
    call = get_store().get("CALL", call_id)
    if not call:
        return
    with lock(call["awb"]):
        call = get_store().get("CALL", call_id)
        if call["status"] not in ENDED:
            _end(call, status)
            _save(call)


def after_silence(awb: str) -> bool:
    """Called by the worker for a customer the desk was given because nobody answered."""
    try:
        return bool(phone(awb))
    except Exception:
        log_failure(log, "could not place a call")
        return False


# Twilio ----------------------------------------------------------------------------------------------------------

TWILIO_STATUS = {
    "completed": "completed",
    "busy": "declined",
    "no-answer": "no_answer",
    "canceled": "no_answer",
    "failed": "failed",
}


def signed(url: str, form: dict[str, str], signature: str) -> bool:
    """Twilio signs the exact URL followed by every form field in name order."""
    text = url + "".join(f"{k}{form[k]}" for k in sorted(form))
    want = base64.b64encode(
        hmac.new(settings.twilio_auth_token.encode(), text.encode(), hashlib.sha1).digest()
    )
    return bool(settings.twilio_auth_token) and hmac.compare_digest(want, signature.encode())


def hold(call_id: str, n: int, waited: int) -> str:
    """The answer is not ready and the line will not wait. Say so once, then let it ask for the same turn again."""
    call = get_store().get("CALL", call_id)
    lang = SPOKEN[cases.get(call["awb"])["language"]]
    if waited >= MAX_WAITS:
        # What was agreed is on record. The worker finishes it and the chat tells the customer how it went.
        return twiml(call_id, {"say": [say("call_later", lang)], "locale": LOCALE[lang], "end": True})
    voice = f"<Say language={quoteattr(LOCALE[lang])} voice={quoteattr(TWILIO_VOICE[lang])}>"
    line = "" if waited else f"{voice}{escape(say('call_wait', lang))}</Say>"
    url = escape(f"{settings.public_url}/api/voice/twilio/{call_id}/turn/{n}/wait/{waited + 1}")
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{line}<Pause length="1"/><Redirect>{url}</Redirect></Response>'


def answered(call_id: str, n: int) -> dict | None:
    """The answer to a turn that has been worked out, or None."""
    call = get_store().get("CALL", call_id)
    done = next((t for t in call["turns"] if t["n"] == n), None)
    return cases.unseal(done["answer"]) if done else None


def refused(path: str, method: str, has_signature: bool, fields: list[str]) -> None:
    """Why the phone provider could not reach a real call, for the desk. Names of fields only, never what they hold."""
    call_id, _, step = path.partition("/")
    if get_store().get("CALL", call_id):
        seen = {"at": iso(), "step": step, "method": method, "signature": has_signature}
        get_store().put("VOICE", "refused", {**seen, "fields": sorted(f[:40] for f in fields)[:40]})


def twiml(call_id: str, out: dict) -> str:
    lang = out["locale"].split("-")[0]
    lines = "".join(
        f"<Say language={quoteattr(out['locale'])} voice={quoteattr(TWILIO_VOICE[lang])}>{escape(x)}</Say>"
        for x in out["say"]
    )
    if out["end"]:
        return f'<?xml version="1.0" encoding="UTF-8"?><Response>{lines}<Hangup/></Response>'
    action = quoteattr(f"{settings.public_url}/api/voice/twilio/{call_id}/turn/{out['next']}")
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><Response><Gather input="speech dtmf" numDigits="1" timeout="6" '
        f'speechTimeout="auto" actionOnEmptyResult="true" language={quoteattr(out["locale"])} action={action}>'
        f"{lines}</Gather></Response>"
    )
