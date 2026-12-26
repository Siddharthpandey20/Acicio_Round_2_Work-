"""Replay every gold conversation through the real HTTP evaluator endpoints and score the result.

    python scripts/run_eval.py --ndr ndr_events.jsonl --conversations sample_conversations.jsonl

The TMS is the local fault-injecting double, so this measures the agent and its reliability
logic, not the live sandbox. Scoring reads what was actually written to the TMS, not the chat.
"""

import argparse
import json
import re
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import cases, clock, engine, nlu, store, tms  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from tools.mock_tms import MockTMS  # noqa: E402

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


def score(conv: dict, mock: MockTMS, awb: str, replies: list[list[str]]) -> tuple[bool, str]:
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
        ok, why = _silent(awb)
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


def _silent(awb: str) -> tuple[bool, str]:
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


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--ndr", required=True)
    args.add_argument("--conversations", required=True)
    args.add_argument("--fail-before", type=float, default=0.10, help="share of calls that fail before commit")
    args.add_argument("--fail-after", type=float, default=0.10, help="share of writes that commit but answer 500")
    args.add_argument("--report", default=str(ROOT / "backend/app/eval_report.json"))
    opt = args.parse_args()

    conversations = load(opt.conversations)
    ndrs = pick_ndrs(load(opt.ndr), conversations)
    tmp = tempfile.mkdtemp()
    settings.sqlite_path, settings.store, settings.run_worker = f"{tmp}/eval.db", "sqlite", False
    store.set_store(store.SQLiteStore(settings.sqlite_path))
    settings.tms_rate_limit = 10**6  # throughput is not what this run measures
    clock.frozen = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)  # Monday 10:30 IST, so every offset is bookable
    mock = MockTMS(ndrs, opt.fail_before, opt.fail_after, rate_limit=10**6, today=lambda: clock.now_ist().date())
    tms.set_http_client(httpx.Client(transport=mock.transport()))
    tms.time.sleep = lambda s: None

    tally = defaultdict(lambda: [0, 0])
    failures, understood = [], [0, 0]
    http, began = TestClient(app), time.monotonic()
    for conv, ndr in zip(conversations, ndrs, strict=True):
        awb = ndr["awb"]
        res = http.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "local-eval"})
        cid, replies = res.json()["conversation_id"], [[m["text"] for m in res.json()["messages"]]]
        for turn in conv["customer_turns"]:
            res = http.post(f"/api/eval/conversations/{cid}/messages", json={"text": turn})
            replies.append([m["text"] for m in res.json()["messages"]])
        ok, why = score(conv, mock, awb, replies)
        for key in (f"action:{conv['gold']['action']}", f"language:{conv['language']}", "all"):
            tally[key][0] += ok
            tally[key][1] += 1
        for turn in conv["customer_turns"]:
            understood[0] += nlu.understand(turn, date(2026, 12, 14)).confidence > 0
            understood[1] += 1
        if not ok:
            failures.append({"id": conv["conversation_id"], "gold": conv["gold"]["action"], "language": conv["language"], "why": why})

    double = [a for a, s in mock.shipments.items() if len(s["reattempts"]) > 1]
    no_key = [r for r in mock.requests if r[0] == "POST" and not r[2]]
    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataset": "Dellivery pilot pack v1.1, 300 gold conversations",
        "tms": "local test double (not the live sandbox)",
        "fault_injection": {"fail_before_commit": opt.fail_before, "commit_then_fail": opt.fail_after},
        "engine": "rules only, no LLM",
        "passed": tally["all"][0],
        "total": tally["all"][1],
        "by_action": {k[7:]: v for k, v in sorted(tally.items()) if k.startswith("action:")},
        "by_language": {k[9:]: v for k, v in sorted(tally.items()) if k.startswith("language:")},
        "double_bookings": len(double),
        "writes_without_idempotency_key": len(no_key),
        "customer_turns_understood": understood,
        "tms_requests": len(mock.requests),
    }
    Path(opt.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    for f in failures[:40]:
        print("FAIL", f)
    print(f"{time.monotonic() - began:.1f}s")
    return 1 if failures or double or no_key else 0


if __name__ == "__main__":
    sys.exit(main())
