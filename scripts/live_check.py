"""Drive the two evaluator endpoints against the real TMS sandbox and check what it recorded.

    python scripts/live_check.py [--app http://127.0.0.1:8000]

Creates fresh NDRs with POST /v1/sandbox/ndr, so it never touches the seeded pilot data. Each
scenario uses its own sandbox tenant, because the TMS allows 30 requests a minute per key.
Without --app it runs the application in this process with a throwaway database.
"""

import argparse
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

TMS = os.getenv("TMS_BASE_URL", "https://em6eedf3kv.ap-south-1.awsapprunner.com")
TODAY = datetime.now(ZoneInfo("Asia/Kolkata")).date()
DAYS = [d for i in (1, 2, 3) if (d := TODAY + timedelta(days=i)).weekday() != 6]
D1 = DAYS[0]
DAY = {
    "en": "monday tuesday wednesday thursday friday saturday".split(),
    "hinglish": "somvar mangalvar budhvar guruvar shukravar shanivar".split(),
    "hi": "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार".split(),
    "ta": "திங்கள் செவ்வாய் புதன் வியாழன் வெள்ளி சனி".split(),
}


def day(lang: str) -> str:
    return DAY[lang][D1.weekday()]


def booked(slot):
    return lambda s: s["next_attempt"] == {"date": D1.isoformat(), "slot": slot} and count(s, "REATTEMPT_SCHEDULED") == 1


def count(ship, event):
    return sum(e["event"] == event for e in ship["timeline"])


def untouched(s):
    return s["status"] == "NDR" and len(s["timeline"]) == 1


SCENARIOS = [
    ("English booking", "CUSTOMER_NOT_REACHABLE", "en", [f"{day('en')} morning please", "yes"], booked("morning")),
    ("Hinglish booking", "CUSTOMER_NOT_REACHABLE", "hinglish", [f"{day('hinglish')} shaam ko bhej do", "haan"], booked("evening")),
    ("Hindi booking", "FUTURE_DELIVERY_REQUESTED", "hi", [f"{day('hi')} दोपहर को", "हाँ"], booked("afternoon")),
    ("Tamil booking", "CUSTOMER_NOT_REACHABLE", "ta", [f"{day('ta')} காலை வாங்க", "ஆமா"], booked("morning")),
    ("Address, then slot", "ADDRESS_ISSUE", "en", ["Flat 302, Sai Residency, Carter Road, 400013", "near City Hospital", "yes", f"{day('en')} evening", "yes"],
     lambda s: booked("evening")(s) and s["address"]["pincode"] == "400013" and "302" in s["address"]["line1"]),
    ("Unserviceable pincode", "ADDRESS_ISSUE", "en", ["Flat 302, Sai Residency, Carter Road, 999999", "yes"], untouched),
    ("Pay online", "COD_NOT_READY", "hinglish", ["online pay karna hai", "haan"], lambda s: s["payment_mode"] == "PREPAID_PENDING"),
    ("Refusal", "CUSTOMER_REFUSED", "en", ["I don't want it, cancel", "yes"], lambda s: s["status"] == "RTO_CONFIRMED"),
    ("Refusal taken back", "CUSTOMER_REFUSED", "hinglish", ["cancel kar do", "nahi wapas mat karo"], untouched),
    ("STOP", "CUSTOMER_NOT_REACHABLE", "en", ["STOP", "hello?"], lambda s: s["opted_out"] is True and s["next_attempt"] is None),
    ("Sunday is refused", "CUSTOMER_NOT_REACHABLE", "en", ["come on sunday morning"], untouched),
    ("Second booking is not sent", "CUSTOMER_NOT_REACHABLE", "en", [f"{day('en')} morning", "yes", f"{day('en')} evening", "yes"], booked("morning")),
    ("Discount is not promised", "COD_NOT_READY", "en", ["give me 20% discount"], untouched),
]  # fmt: skip


def tms(method, path, key=None, json=None):
    for _ in range(8):
        res = httpx.request(method, TMS + path, json=json, headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=40)
        if res.status_code < 500 and res.status_code != 429:
            res.raise_for_status()
            return res.json()
        time.sleep(float(res.headers.get("retry-after") or 1))
    raise RuntimeError(f"sandbox kept failing on {path}")


def run(client, scenario):
    name, reason, lang, turns, check = scenario
    key = tms("POST", "/v1/sandbox/tenants", json={"name": "Dellivery Rescue Desk check"})["api_key"]
    awb = tms("POST", "/v1/sandbox/ndr", key, {"reason_code": reason, "language": lang, "customer_name": "Test Customer"})["awb"]
    chat, slowest = [], 0.0

    def post(url, body):
        nonlocal slowest
        started = time.monotonic()
        res = client.post(url, json=body)
        slowest = max(slowest, time.monotonic() - started)
        assert res.status_code == 200, f"{res.status_code} {res.text}"
        return res.json()

    opened = post("/api/eval/conversations", {"awb": awb, "tms_api_key": key})
    chat += [("bot", m["text"]) for m in opened["messages"]]
    for turn in turns:
        chat.append(("customer", turn))
        answer = post(f"/api/eval/conversations/{opened['conversation_id']}/messages", {"text": turn})
        chat += [("bot", m["text"]) for m in answer["messages"]]
    ship = tms("GET", f"/v1/shipments/{awb}", key)
    return name, bool(check(ship)), slowest, ship, chat


def local_client():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    os.environ.update(SQLITE_PATH=tempfile.mktemp(suffix=".db"), ENABLE_EVAL_API="true", RUN_WORKER="false", TMS_API_KEY="", TMS_BASE_URL=TMS)
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--app")
    args.add_argument("--verbose", action="store_true")
    args = args.parse_args()
    client = httpx.Client(base_url=args.app, timeout=120) if args.app else local_client()
    failed = 0
    if args.app:
        gates = [("Health", "/api/health", 200), ("Console page", "/", 200), ("Desk API is shut", "/api/ops/overview", 401), ("Demo page", "/demo", 200)]
        for name, path, want in gates:
            got = client.get(path).status_code
            failed += got != want
            print(f"{'PASS' if got == want else 'FAIL'}  {name:28} {got}")
    with ThreadPoolExecutor(5) as pool:
        for name, ok, slowest, ship, chat in pool.map(lambda s: run(client, s), SCENARIOS):
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {name:28} slowest reply {slowest:4.1f}s  {ship['status']}")
            if args.verbose or not ok:
                print("\n".join(f"      {who}: {text}" for who, text in chat), "\n     ", ship["timeline"])
    print(f"{'All checks passed' if not failed else f'{failed} checks failed'}. {len(SCENARIOS)} conversations against {TMS}")
    sys.exit(bool(failed))
