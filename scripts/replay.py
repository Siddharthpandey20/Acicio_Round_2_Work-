"""Give the pilot some customer replies by replaying the pack's sample conversations.

    python scripts/replay.py --conversations sample_conversations.jsonl --count 80

Each conversation is played on a real, untouched pilot shipment with the same failure reason,
through the real engine and TMS client. The shipments are marked `replay`, and the console says so.
Run it with the same environment variables as the server.
"""

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import cases, engine  # noqa: E402
from app.store import lock  # noqa: E402


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--conversations", required=True)
    args.add_argument("--count", type=int, default=80)
    opt = args.parse_args()
    with open(opt.conversations, encoding="utf-8") as fh:
        talks = [t for t in map(json.loads, fh) if t["customer_turns"]]
    random.Random(4).shuffle(talks)

    free: dict[str, list[dict]] = {}
    for case in cases.all_cases(0):
        if case["source"] == "ops" and not case["last_customer_at"] and case["state"] in cases.ACTIVE | {cases.NEW}:
            free.setdefault(case["reason"], []).append(case)
    done = 0
    for talk in talks:
        if done >= opt.count:
            break
        # Prefer a customer whose language on file matches what the sample customer writes.
        pool = sorted(free.get(talk["reason_code"], []), key=lambda c: c["language"] != talk["language"])
        if not pool:
            continue
        case = pool[0]
        free[talk["reason_code"]].remove(case)
        engine.start(case)
        with lock(case["awb"]):
            case = cases.get(case["awb"])
            case["source"] = "replay"
            cases.save(case)
        for turn in talk["customer_turns"]:
            engine.handle(case["awb"], turn)
        done += 1
        print(f"{done:3} {case['awb']} {talk['language']:9} {cases.get(case['awb'])['state']}", flush=True)


if __name__ == "__main__":
    main()
