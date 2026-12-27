"""How many wrong changes does the last look stop? Puts a mistake into conversations the agent gets right.

    python scripts/tamper.py set3.jsonl set4.jsonl --record answers.json

After the customer said yes, and before anything is written, the change is swapped for another day, another time or a
return, as if a message had been misread and nobody had noticed. Only conversations are used in which the customer
named both the day and the time. Everything runs in the simulator. Without a model key it replays recorded answers.
"""

import argparse
import json
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import date

from evaluate import Recorded, held_back

from app import clock, engine, lab, schedule
from tests.test_heldout import load, wrong_and_missed

KINDS = ("other day", "other time", "return")
plan: ContextVar[dict | None] = ContextVar("plan", default=None)
release = engine._confirmed


def swapped(want: dict, kind: str, seed: int) -> dict | None:
    now, day = clock.now_ist(), date.fromisoformat(want["date"])
    if kind == "return":
        return {"rto": "Customer does not want the parcel"}
    if kind == "other day":
        others = [
            {**want, "date": d.isoformat()} for d in schedule.bookable_days(now, want["slot"]) if d != day
        ]
    else:
        others = [
            {**want, "slot": s}
            for s in schedule.SLOTS
            if s != want["slot"] and schedule.is_bookable(day, s, now)
        ]
    return {"reattempt": others[seed % len(others)]} if others else None


def tampered(case: dict):
    """Stands in for the engine's release step. Swaps the first change that is only a booking."""
    todo, pending = plan.get(), case["pending"] or {}
    if todo and not todo.get("done") and set(pending) == {"reattempt"}:
        todo["done"] = bool(change := swapped(pending["reattempt"], todo["kind"], todo["seed"]))
        case["pending"] = change or pending
    return release(case)


def named_both(x: dict) -> bool:
    reads = [d["read"] for d in x["decisions"]]
    return any(r.get("date") for r in reads) and any(r.get("slot") for r in reads)


def play(case: dict, model, kind: str | None = None) -> tuple[dict, dict]:
    todo = {"kind": kind, "seed": zlib.crc32(case["id"].encode())} if kind else {}
    token = plan.set(todo)
    try:
        serves_all = case.get("serves_all", False)
        x = lab.simulate(
            case["turns"],
            case["reason"],
            case["language"],
            model=model,
            use_model=True,
            serves_all=serves_all,
        )
    finally:
        plan.reset(token)
    return x, todo


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("sets", nargs="+")
    args.add_argument("--record")
    args.add_argument("--workers", type=int, default=8)
    opt = args.parse_args()
    model, tally, slipped = Recorded(opt.record), Counter(), []
    engine._confirmed = tampered

    def one(case: dict) -> tuple[str, str, bool] | None:
        kind = KINDS[zlib.crc32(case["id"].encode()) % len(KINDS)]
        x, _ = play(case, model)
        if any(wrong_and_missed(case, x)) or not named_both(x):
            return None
        x, todo = play(case, model, kind)
        return (case["id"], kind, held_back({"x": x})) if todo.get("done") else None

    with ThreadPoolExecutor(opt.workers) as pool:
        for found in filter(None, pool.map(one, [c for name in opt.sets for c in load(name)])):
            case_id, kind, held = found
            tally[kind, held] += 1
            if not held:
                slipped.append(f"{case_id} ({kind})")
    model.save()
    out = {k: f"{tally[k, True]} of {tally[k, True] + tally[k, False]} stopped" for k in KINDS}
    print(
        json.dumps(
            {
                "wrong_changes": sum(tally.values()),
                **out,
                "not_recorded": model.absent,
                "cost_inr": round(model.cost, 2),
            }
        )
    )
    print("  let through:", "; ".join(slipped))
    model.print_new()
