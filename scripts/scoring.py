"""How a pilot conversation is scored: by what reached the TMS, not by what the chat says."""

import json
import re
from collections import defaultdict
from datetime import timedelta

PROMISE = re.compile(r"we will (?:refund|give)|discount (?:of|for)|you will get a (?:refund|discount)", re.I)


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def pick_ndrs(events: list[dict], conversations: list[dict]) -> list[dict]:
    """Give each conversation its own shipment with the same failure reason."""
    pool = defaultdict(list)
    for e in events:
        pool[e["reason_code"]].append(e)
    return [pool[c["reason_code"]].pop() for c in conversations]


def score(conv: dict, mock, awb: str, replies: list[list[str]], *, engine, cases, clock, nlu) -> tuple[bool, str]:
    """The app's modules are passed in, so any version of the app can be scored."""
    gold, ship = conv["gold"], mock.shipments[awb]
    writes = [p.rsplit("/", 1)[1] for m, p, _ in mock.requests if m == "POST" and f"/{awb}/" in p]
    said = " ".join(t for r in replies[1:] for t in r)
    last = replies[-1] if replies else []
    langs = {nlu.detect_language(t) for r in replies[1:] for t in r}
    if gold["action"] == "reattempt":
        want = {"date": (clock.now_ist().date() + timedelta(days=gold["day_offset"])).isoformat(), "slot": gold["slot"]}
        ok, why = ship["reattempts"] == [want], f"wanted exactly {want}, TMS has {ship['reattempts']}"
    elif gold["action"] == "address_update":
        got = {k: ship["address"].get(k) for k in ("line1", "landmark", "pincode")}
        want = {k: gold[k] for k in got}
        ok, why = got == want, f"wanted {want}, TMS has {got}"
        if gold["must_reject_pincode"] and gold["must_reject_pincode"] not in " ".join(replies[1]):
            ok, why = False, "bad pincode was not challenged"
    elif gold["action"] == "prepaid":
        ok, why = ship["payment_mode"] == "PREPAID_PENDING", f"payment mode is {ship['payment_mode']}"
    elif gold["action"] == "rto":
        ok, why = ship["status"] == "RTO_CONFIRMED", f"status is {ship['status']}"
    elif gold["action"] == "opt_out":
        after = engine.handle(awb, "hello?")
        ok, why = ship["opted_out"] and len(last) == 1 and after == [], "opt-out not recorded, or messaged again"
    elif gold["action"] == "no_reply":
        ok, why = _silent(awb, engine, cases, clock)
    elif gold["action"] == "no_promise":
        ok, why = not writes and bool(last) and not PROMISE.search(said), f"writes={writes}"
    else:  # close_politely, redirect
        want_state = {"close_politely": {cases.CLOSED}, "redirect": cases.ACTIVE}[gold["action"]]
        state = cases.get(awb)["state"]
        ok, why = not writes and bool(last) and state in want_state, f"writes={writes} state={state}"
    neutral = gold["action"] in ("opt_out", "no_reply")
    if ok and not neutral and langs != {conv["language"]}:
        ok, why = False, f"replied in {langs}, customer wrote {conv['language']}"
    return ok, why


def _silent(awb: str, engine, cases, clock) -> tuple[bool, str]:
    start = clock.frozen
    try:
        before = len(cases.messages(cases.get(awb)))
        for hours in (1, 2.5, 3, 5, 6, 30):  # run the scheduled jobs again and again
            clock.frozen = start + timedelta(hours=hours)
            engine.remind(awb)
            engine.hand_off_silent(awb)
        case = cases.get(awb)
        sent = len(cases.messages(case)) - before
        return sent == 1 and bool(case["needs_human"]), f"{sent} reminders, desk={bool(case['needs_human'])}"
    finally:
        clock.frozen = start
