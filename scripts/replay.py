"""Fill the desk with demo conversations, so a reviewer does not open an empty one.

    OPS_PASSCODE=… python scripts/replay.py --app https://HOST [--count 40]

Plays invented customer replies on untouched pilot shipments with the same failure reason, through the
real agent and TMS client. The server marks those shipments `replay`, and the console says so wherever
they are counted. Needs DEMO_REPLIES=true on the server. Does nothing if replies were played before.
"""

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

UNREACHABLE, ADDRESS, CASH, REFUSED, LATER = (
    "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED", "FUTURE_DELIVERY_REQUESTED",
)  # fmt: skip
WEEK = {
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday".split(),
    "hinglish": "somvar mangalvar budhvar guruvar shukravar shanivar".split(),
    "hi": "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार".split(),
    "ta": "திங்கள் செவ்வாய் புதன் வியாழன் வெள்ளி சனி".split(),
}
# {a} and {b} become the first and the last day the TMS will book, {pin} the pincode on file.
TALKS = [
    (UNREACHABLE, "en", ["Sorry, I was in a meeting. {a} evening works", "yes"]),
    (UNREACHABLE, "hinglish", ["phone silent pe tha, {a} shaam ko bhej do", "haan"]),
    (UNREACHABLE, "hi", ["{b} सुबह भेज दीजिए", "हाँ"]),
    (UNREACHABLE, "ta", ["{a} மாலை வாங்க", "ஆமா"]),
    (UNREACHABLE, "en", ["Sunday morning please", "ok, {a} morning then", "yes"]),
    (UNREACHABLE, "hinglish", ["kal nahi, {b} ko dopahar mein aana", "haan sahi hai"]),
    (UNREACHABLE, "en", ["Your rider never called me! This is the second time", "{a} afternoon", "yes"]),
    (UNREACHABLE, "en", ["Can I talk to a person please"]),
    (UNREACHABLE, "hi", ["कल शाम को घर पर रहूँगा", "ठीक है"]),
    (UNREACHABLE, "en", ["STOP"]),
    (UNREACHABLE, "ta", ["நாளை முடியாது, {b} காலை", "சரி"]),
    (UNREACHABLE, "hinglish", ["abhi pata nahi, baad mein bataunga"]),
    (ADDRESS, "en", ["Flat 12, Lily Residency, Station Road, {pin}", "opposite the post office", "yes", "{a} evening", "yes"]),
    (ADDRESS, "hinglish", ["ghar no 45, gandhi nagar, {pin}", "bade mandir ke paas", "haan", "{a} subah", "haan"]),
    (ADDRESS, "en", ["Flat 7, Palm Court, Lake Road, 41100", "{pin}", "no landmark", "yes"]),
    (ADDRESS, "en", ["House 9, Hill View, Church Street, 999999"]),
    (ADDRESS, "hi", ["मकान नंबर 21, स्टेशन रोड, {pin}", "स्कूल के सामने", "हाँ", "{b} शाम", "हाँ"]),
    (ADDRESS, "ta", ["கதவு எண் 14, காந்தி தெரு, {pin}", "பேருந்து நிலையம் அருகில்", "ஆமா"]),
    (CASH, "en", ["Can I pay online instead?", "yes", "{a} afternoon", "yes"]),
    (CASH, "hinglish", ["cash nahi tha us din, {b} shaam ko aa jao", "haan"]),
    (CASH, "en", ["I already paid by UPI yesterday"]),
    (CASH, "hi", ["ऑनलाइन पेमेंट करना है", "हाँ"]),
    (CASH, "ta", ["ஆன்லைனில் பணம் கட்டலாமா", "ஆமா"]),
    (REFUSED, "en", ["I don't want it anymore", "yes, send it back"]),
    (REFUSED, "hinglish", ["cancel kar do", "nahi nahi, wapas mat karo", "{a} shaam", "haan"]),
    (REFUSED, "en", ["I never ordered this", "Oh, it was my brother. {a} evening please", "yes"]),
    (REFUSED, "en", ["Give me 20% off and I will take it"]),
    (REFUSED, "hi", ["मुझे नहीं चाहिए", "हाँ"]),
    (REFUSED, "ta", ["எனக்கு வேண்டாம்", "ஆமா"]),
    (REFUSED, "hinglish", ["maine order nahi kiya", "nahi, kisi ne nahi kiya", "haan wapas bhej do"]),
    (LATER, "en", ["{b} morning is good", "yes"]),
    (LATER, "hinglish", ["{b} ko dopahar mein", "haan"]),
    (LATER, "hi", ["{a} दोपहर को", "हाँ"]),
    (LATER, "ta", ["{b} மதியம்", "ஆமா"]),
    (LATER, "en", ["{a} evening", "yes", "Actually can you make it {b}?"]),
    (LATER, "en", ["I am travelling, can you come next month?"]),
]  # fmt: skip


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--app", default="http://127.0.0.1:8000")
    args.add_argument("--count", type=int, default=len(TALKS))
    args.add_argument("--wait", type=int, default=240, help="seconds to wait for the first shipments")
    opt = args.parse_args()

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    days = [d for i in (1, 2, 3) if (d := today + timedelta(days=i)).weekday() != 6]
    http = httpx.Client(base_url=opt.app.rstrip("/") + "/api/ops", headers={"X-Rescue-Desk": "1"}, timeout=170)
    http.post("/login", json={"passcode": os.environ["OPS_PASSCODE"], "name": "Demo replay"}).raise_for_status()

    if http.get("/overview").json()["replayed"]:
        print("Demo replies were played before. Nothing to do.")
        return

    def untouched(reason: str) -> list[dict]:
        query = {"reason": reason, "replied": "false", "view": "waiting", "per_page": 100, "sort": "failed_newest"}
        return http.get("/shipments", params=query).json()["rows"]

    until = time.time() + opt.wait
    while min(len(untouched(r)) for r in (UNREACHABLE, ADDRESS, CASH, REFUSED, LATER)) < 15:
        if time.time() > until:
            sys.exit("The desk has too few shipments. Is the worker reading the TMS?")
        time.sleep(10)

    free = {r: untouched(r) for r in {t[0] for t in TALKS}}
    plan = []
    for reason, lang, turns in TALKS[: opt.count]:
        # Prefer a customer whose language on file is the one this reply is in.
        case = min(free[reason], key=lambda c: c["language"] != lang)
        free[reason].remove(case)
        names = {"pin": case["pincode"], "a": WEEK[lang][days[0].weekday()], "b": WEEK[lang][days[-1].weekday()]}
        plan.append((case["awb"], lang, [t.format(**names) for t in turns]))

    def play(item):
        awb, lang, turns = item
        for turn in turns:
            http.post(f"/shipments/{awb}/replay", json={"text": turn}).raise_for_status()
            time.sleep(2)  # leaves room in the TMS limit of 30 calls a minute
        return awb, lang

    with ThreadPoolExecutor(2) as pool:
        for awb, lang in pool.map(play, plan):
            print(f"{awb} {lang}", flush=True)
    http.post("/logout")
    print(f"{len(plan)} demo conversations played.")


if __name__ == "__main__":
    main()
