"""Sign in to a running desk and check what the operations team relies on.

    OPS_PASSCODE=… python scripts/desk_check.py --app https://HOST

Pilot shipments are only read. Booking, takeover and handing back are tried on one fresh sandbox
parcel, the same kind the public demo makes. Prints counts and results, never customer data.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

STORY = ["ndr_received", "contacted", "customer_replied", "understood", "slot_checked", "consent_requested", "customer_confirmed", "action_requested", "tms_accepted"]  # fmt: skip


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--app", default="http://127.0.0.1:8000")
    app = args.parse_args().app.rstrip("/")
    http = httpx.Client(base_url=app + "/api", headers={"X-Rescue-Desk": "1"}, timeout=120)
    failed = []

    def check(name: str, ok: bool, note: str = "") -> None:
        failed.extend([] if ok else [name])
        print(f"{'PASS' if ok else 'FAIL'}  {name:42} {note}", flush=True)

    def get(path: str, **query):
        return http.get("/ops" + path, params=query).raise_for_status().json()

    def post(path: str, body: dict | None = None) -> httpx.Response:
        return http.post(path, json=body or {})

    post("/ops/login", {"passcode": os.environ["OPS_PASSCODE"], "name": "Desk check"}).raise_for_status()

    o = get("/overview")
    numbers = f"{o['contacted']} contacted of {o['total']}, {o['fixed']} resolved ({o['replayed']} with demo replies), {o['delivered']} delivered"
    check("Overview adds up", o["total"] >= o["contacted"] >= o["fixed"] and o["total"] > 0, numbers)
    check("Rescued is only claimed with TMS evidence", (o["rescued_rate"] is None) == (o["delivery_known"] == 0), f"rescued {o['rescued_rate']}, time to resolve {o['median_resolve_min']} min")

    everything = get("/shipments", view="all")
    parts = [get("/shipments", view="all", reason=r["key"])["total"] for r in o["by_reason"]]
    check("Queue filter by reason", sum(parts) == everything["total"], f"{parts} = {everything['total']}")
    tamil = get("/shipments", view="all", language="ta")
    check("Queue filter by language", 0 < tamil["total"] and all(r["language"] == "ta" for r in tamil["rows"]), f"{tamil['total']} in Tamil")
    score = [r["priority"]["score"] for r in get("/shipments")["rows"]]
    check("Queue is ranked by priority", score == sorted(score, reverse=True), f"{score[:1]} first")
    desk = get("/shipments", view="desk")["rows"]
    check("Needs the desk names a next action", all(r["next_action"] for r in desk), f"{len(desk)} shipments")

    found = get("/intelligence")
    check("Recovery Intelligence answers", bool(found))
    drills = get("/lab/drills")
    stopped = [d for d in drills if any(x.get("rejected") for t in d["turns"] if (x := t["decision"]))]
    check("Incident drill stops the misread yes", len(stopped) == len(drills) > 0, f"{len(stopped)} of {len(drills)}")

    days = (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=i) for i in (1, 2))
    day = next(d for d in days if d.weekday() != 6).strftime("%A")
    chat = post("/chat/demo", {"language": "en"}).raise_for_status().json()
    talk = f"/chat/{chat['conversation_id']}/messages"
    post(talk, {"text": f"{day} evening"}).raise_for_status()
    post(talk, {"text": "yes"}).raise_for_status()
    awb = get("/shipments", view="all", scope="demo", sort="activity", per_page=1)["rows"][0]["awb"]
    kinds = [e["type"] for e in get(f"/shipments/{awb}")["timeline"]]
    at = [kinds.index(k) if k in kinds else -1 for k in STORY]
    check("Timeline tells the whole story in order", -1 not in at and at in (sorted(at), sorted(at, reverse=True)), f"{len(kinds)} entries")

    case = f"/ops/shipments/{awb}"
    taken = post(case + "/takeover")
    before = len(get(f"/shipments/{awb}")["messages"])
    post(talk, {"text": "Is someone there?"}).raise_for_status()
    after = get(f"/shipments/{awb}")["messages"]
    check("Takeover pauses the agent", taken.status_code == 200 and len(after) == before + 1)
    said = post(case + "/messages", {"text": "This is the delivery desk. Your booking stands."})
    check("Operator can write", said.status_code == 200)
    back = post(case + "/release", {"ask": False})
    check("Operator can hand back", back.status_code == 200 and not back.json()["takeover"])

    post("/ops/logout")
    check("Signed out means shut", http.get("/ops/overview").status_code == 401)
    print("All desk checks passed." if not failed else f"{len(failed)} desk checks failed.")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
