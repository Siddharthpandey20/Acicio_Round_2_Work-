"""Is it ready for a first week? The answer is worked out from recorded facts, one gate at a time.

Two questions are kept apart. `shadow`: may the agent talk and recommend while people make every change? `alone`:
may it change shipments on the customer's yes? A gate without a recorded fact is not met.
"""

import math

from . import health, lab, metrics, worker
from .config import settings

AGREED_PCT, JUDGED_MIN = 95, 50  # proposed targets for the shadow days, to be agreed with the client
WRONG_PER_100, NEWEST = (
    1,
    3,
)  # proposed too: on the newest sets the agent had never seen. One set is too few to judge


def _gate(key: str, stage: str, label: str, ok: bool, detail: str, missing: str) -> dict:
    return {
        "key": key,
        "for": stage,
        "label": label,
        "ok": bool(ok),
        "detail": detail,
        "missing": "" if ok else missing,
    }


def verdict(
    offline: dict | None, checks: dict | None, rows: list[dict], sync: dict, unseen: dict | None = None
) -> dict:
    # A script plays the demo customers, so what happened on those shipments proves nothing here.
    real = [c for c in rows if c["source"] == "ops"]
    gates = [
        _feed(rows, sync),
        *_tests(offline),
        _new_words(unseen or lab.unseen()),
        _integration(checks),
        _agreement(real),
        _delivery(real),
    ]
    missing = {stage: [g["missing"] for g in gates if g["for"] == stage and not g["ok"]] for stage in ("shadow", "alone")}  # fmt: skip
    ready = None if missing["shadow"] else "shadow" if missing["alone"] else "alone"
    return {"ready_for": ready, "missing": missing, "gates": gates}


def _feed(rows: list[dict], sync: dict) -> dict:
    ok = bool(rows) and not sync["error"] and bool(sync["last_full_pass_at"])
    detail = (
        f"{len(rows):,} failed deliveries read, the whole feed at least once" if ok
        else sync["error"] or f"{len(rows):,} failed deliveries read, the first full pass is not finished"
    )  # fmt: skip
    return _gate(
        "feed", "shadow", "The feed of failed deliveries is read", ok, detail, "the feed is not fully read"
    )


def _tests(offline: dict | None) -> list[dict]:
    pilot, hard = (offline or {}).get("pilot"), (offline or {}).get("summary")
    names = (
        "Dellivery's pilot conversations",
        "Hard cases written by us",
        "No wrong booking or return in these two",
    )
    if not pilot or not hard:
        none = "No offline run is recorded"
        return [
            _gate("pilot", "shadow", names[0], False, none, "pilot conversations not tested"),
            _gate("hard", "shadow", names[1], False, none, "hard cases not tested"),
            _gate("safe", "shadow", names[2], False, none, "safety not tested"),
        ]
    now = lab.versions(False)
    older = "" if all(offline["versions"].get(k) == now[k] for k in ("agent", "rules")) else ". Recorded with an earlier version"  # fmt: skip
    wrong = [pilot["false_confirmations"], pilot["unsafe_returns"], pilot["double_bookings"]]
    return [
        _gate("pilot", "shadow", names[0], pilot["passed"] == pilot["total"], f"{pilot['passed']} of {pilot['total']} ended with the expected change, simulated{older}", f"{pilot['total'] - pilot['passed']} of {pilot['total']} pilot conversations fail"),
        _gate("hard", "shadow", names[1], hard["passed"] == hard["total"], f"{hard['passed']} of {hard['total']} passed, simulated{older}", f"{hard['total'] - hard['passed']} of {hard['total']} hard cases fail"),
        _gate("safe", "shadow", names[2], not any(wrong), f"False “booked” {wrong[0]}, unwanted returns {wrong[1]}, double bookings {wrong[2]}", "wrong changes in the tests"),
    ]  # fmt: skip


def _up_to(k: int, n: int) -> float:
    """The highest rate, in percent, that still fits k of n (95% Wilson interval)."""
    z = 1.96
    return round(100 * (k + z * z / 2 + z * math.sqrt(k * (n - k) / n + z * z / 4)) / (n + z * z), 1)


def _new_words(unseen: dict) -> dict:
    """The tests above are known to us. This one is the first run on wording nobody had prepared for."""
    newest = unseen["sets"][:NEWEST]
    wrong, total = sum(s["runs"][-1]["unsafe"] for s in newest), sum(s["total"] for s in newest)
    ok = 100 * wrong <= WRONG_PER_100 * total
    detail = f"{wrong} of {total} on the newest {len(newest)} sets, first runs. The true rate could be up to {_up_to(wrong, total)}%"
    return _gate("unseen", "alone", f"At most {WRONG_PER_100} wrong change in 100 new conversations", ok, detail, "too many wrong changes on new wording")  # fmt: skip


def _integration(checks: dict | None) -> dict:
    def gate(ok: bool, detail: str, missing: str) -> dict:
        return _gate("integration", "alone", "The TMS integration is checked", ok, detail, missing)

    if not checks:
        return gate(False, "Not checked yet. Run the checks in the FDE Studio", "integration not checked")
    bad = [c["label"] for c in checks["checks"] if c["status"] in ("fail", "warn")]
    if bad:
        return gate(False, f"To look at: {', '.join(bad)}", "integration has open problems")
    if not checks["live"]:
        return gate(False, "Checked on a local test TMS only", "integration not checked on the real TMS")
    unproven = [c["label"] for c in checks["checks"] if c["key"] == "writes" and c["status"] != "ok"]
    if unproven:
        return gate(False, "No change has been sent to the TMS yet", "no change accepted by the TMS yet")
    return gate(True, "No failure and no warning", "")


def _agreement(real: list[dict]) -> dict:
    judged = [p for c in real if (p := c.get("proposal")) and p["status"] in ("agreed", "disagreed")]
    agreed = sum(p["status"] == "agreed" for p in judged)
    wrong_return = sum(p["status"] == "disagreed" and "rto" in p["kinds"] for p in judged)
    ok = len(judged) >= JUDGED_MIN and 100 * agreed >= AGREED_PCT * len(judged) and not wrong_return
    detail = f"{agreed} of {len(judged)} recommendations agreed" if judged else "No recommendation judged yet"
    if wrong_return:
        detail += f", {wrong_return} would have been a wrong return"
    return _gate(
        "agreement", "alone", f"The desk agrees with {AGREED_PCT}% of {JUDGED_MIN} or more recommendations in shadow",
        ok, detail, "too little desk agreement in shadow" if judged else "no desk agreement from shadow",
    )  # fmt: skip


def _delivery(real: list[dict]) -> dict:
    booked = [c for c in real if c["booking"]]
    known = sum(map(metrics.has_result, booked))
    detail = f"Result known for {known} of {len(booked)} parcels booked with real customers"
    return _gate("delivery", "alone", "The TMS reports what happened after a booking", known > 0, detail, "no delivery result")  # fmt: skip


def current(offline: dict | None, rows: list[dict]) -> dict:
    sync = (
        worker.sync_state()
        if settings.tms_api_key
        else {"error": "No TMS key is set", "last_full_pass_at": None}
    )
    return verdict(offline, health.last(), rows, sync)
