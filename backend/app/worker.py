"""Background work: pull NDRs, make first contact, remind once, finish unconfirmed writes.

One `tick` does a bounded amount of everything. Locally a thread calls it in a loop; on AWS an
EventBridge schedule does. All progress is in the store, so ticks can be lost or repeated.
"""

import logging
import threading
import time

from . import actions, cases, engine, rollout, voice
from .clock import iso, parse_iso, utcnow
from .config import log_failure, settings
from .crypto import fingerprint
from .store import LockTimeout, get_store, lock
from .tms import TMSClient, TMSError, TMSRejected, rows

log = logging.getLogger("rescue.worker")
FULL_PASS_EVERY_S = 300


def tick(budget_s: float = 45) -> dict:
    try:
        with lock("worker", wait_s=0, lease_s=budget_s + 120):
            return _tick(time.monotonic() + budget_s)
    except LockTimeout:
        return {"skipped": "another worker is running"}


def _tick(deadline: float) -> dict:
    done = {
        "retried": 0,
        "reminded": 0,
        "handed_off": 0,
        "called": 0,
        "contacted": 0,
        "ingested": 0,
        "webhooks": 0,
        "errors": 0,
    }

    def guard(fn, *args):
        try:
            return fn(*args)
        except Exception:  # one bad case must not stop the rest
            done["errors"] += 1
            log_failure(log, f"worker step {getattr(fn, '__name__', '?')} failed")
            return None

    now, calling = iso(), voice.connected()
    known, paused = cases.all_cases(max_age_s=0), rollout.current()["paused"]
    for case in known:
        if time.monotonic() > deadline:
            return done
        awb = case["awb"]
        if case["state"] == cases.ACTION_PENDING and case["flags"].get("retry", {}).get("at", "") > now:
            continue  # tried a moment ago. Asking a failing TMS every minute would only use up the shared limit
        if (
            case["state"] == cases.ACTION_PENDING
            or (
                # An unfinished write can be left behind by a crash or an opt-out.
                case["state"] in (cases.OPTED_OUT, cases.CONFIRMING) and actions.open_actions(awb)
            )
            or (case["flags"].get("stop_unsent") and rollout.may_write(case, "opt_out"))
        ):
            guard(engine.resume_pending, awb)
            done["retried"] += 1
        elif paused and case["source"] not in rollout.EXEMPT:
            continue
        elif case["next_reminder_at"] and case["next_reminder_at"] <= now:
            done["reminded"] += guard(engine.remind, awb) == "reminded"
        elif case["handoff_at"] and case["handoff_at"] <= now:
            done["handed_off"] += guard(engine.hand_off_silent, awb) == "handed_off"
        elif calling and (case["needs_human"] or {}).get("silent") and not voice.refusal(case):
            done["called"] += voice.after_silence(awb)

    if settings.tms_api_key:
        done["webhooks"] = guard(_drain_webhooks, deadline) or 0
        done["ingested"] = guard(_sync, deadline) or 0
    if (
        settings.auto_outreach
        and not paused
        and (done["ingested"] or any(c["state"] == cases.NEW for c in known))
    ):
        for case in cases.all_cases(max_age_s=0):
            if time.monotonic() > deadline:
                break
            if case["state"] == cases.NEW and case["source"] == "ops":
                guard(engine.start, case)
                done["contacted"] += 1
    return done


def _drain_webhooks(deadline: float) -> int:
    """Webhooks only say "look at this shipment". The TMS itself is always re-read."""
    n = 0
    for hook in get_store().query("HOOK"):
        if time.monotonic() > deadline:
            break
        try:
            if case := engine.fetch_and_ingest(hook["awb"], settings.tms_api_key, "ops"):
                if settings.auto_outreach and not rollout.current()["paused"]:
                    engine.start(case)
        except TMSRejected as exc:
            if exc.status in (401, 403):
                break
        except TMSError as exc:
            log.warning("webhook lookup postponed: %s", exc.message)
            break
        get_store().delete("HOOK", hook["awb"])
        n += 1
    return n


def sync_state() -> dict:
    default = {"status": "open", "page": 1, "pass_started_at": None, "last_full_pass_at": None, "error": None}
    return {**default, **(get_store().get("SYNC", fingerprint(settings.tms_api_key)) or {})}


def _sync(deadline: float) -> int:
    """Walk the paginated feed a few pages at a time, resuming where the last tick stopped."""
    state = sync_state()
    last = parse_iso(state["last_full_pass_at"])
    if state["page"] == 1 and state["status"] == "open" and last:
        if (utcnow() - last).total_seconds() < FULL_PASS_EVERY_S:
            return 0
    client = TMSClient(settings.tms_api_key, background=True, deadline_s=max(5, deadline - time.monotonic()))
    new = 0
    for _ in range(settings.sync_pages_per_tick):
        if time.monotonic() > deadline:
            break
        if state["page"] == 1 and state["status"] == "open":
            state["pass_started_at"] = iso()
        try:
            body = client.list_ndr(state["status"], state["page"]).body
            batch = rows(body)
        except TMSError as exc:
            state["error"] = exc.message
            break
        state["error"] = None
        for ndr in batch:
            try:
                if state["status"] == "open":
                    new += engine.ingest(ndr, settings.tms_api_key, "ops")[1]
                else:
                    _note_closed(ndr)
            except Exception as exc:
                # One bad record must not stop the others from being read.
                log.warning("skipped an NDR that could not be read: %s", type(exc).__name__)
                state["skipped"] = state.get("skipped", 0) + 1
        finished = _last_page(body, batch)
        state["page"] = 1 if finished else state["page"] + 1 - _closed_since(state, body, len(batch))
        if finished and state["status"] == "open":
            state["status"] = "closed"
        elif finished:
            state["status"], state["last_full_pass_at"] = "open", iso()
            break
    get_store().put("SYNC", fingerprint(settings.tms_api_key), state)
    return new


def _last_page(body, batch: list) -> bool:
    if not batch:
        return True
    if isinstance(body, dict) and "next_page" in body:
        return body["next_page"] is None
    if isinstance(body, dict) and body.get("total") and body.get("page") and body.get("per_page"):
        return body["page"] * body["per_page"] >= body["total"]
    return len(batch) < 50


def _closed_since(state: dict, body, size: int) -> int:
    """Rows that close while we page pull later rows forward, past us. Step back as many pages as that hides.
    Reading a row twice changes nothing."""
    total = body.get("total") if isinstance(body, dict) else None
    before, state["total"] = state.get("total") if state["page"] > 1 else None, total
    if not (total and before and total < before and size):
        return 0
    return min(state["page"], -(-(before - total) // size))


def _note_closed(ndr: dict) -> None:
    """The TMS closed this NDR. Record what it says; stop chasing the customer if we had not finished."""
    case = cases.get(ndr.get("awb", ""))
    if not case or case["ndr_id"] != ndr.get("ndr_id", case["ndr_id"]):
        return
    status = str(
        ndr.get("shipment_status")
        or ndr.get("outcome")
        or ndr.get("resolution")
        or ndr.get("status")
        or "closed"
    ).lower()
    if case["tms_status"] == status:
        return
    with lock(case["awb"]):
        case = cases.get(case["awb"])
        case["tms_status"] = status
        engine.withdraw(case, "TMS", "The TMS closed this NDR")
        if not case["outcomes"] and case["state"] in cases.ACTIVE | {cases.NEW}:
            case["state"], case["next_reminder_at"], case["handoff_at"] = cases.CLOSED, None, None
        cases.event(case, "tms", "tms_closed", "NDR closed in TMS", detail=status)
        cases.save(case)


def run_forever(stop: threading.Event) -> None:
    log.info("worker started")
    while not stop.is_set():
        try:
            result = tick()
            if "skipped" not in result and any(result.values()):
                log.info("worker %s", result)
        except Exception:
            log_failure(log, "worker tick failed")
        stop.wait(settings.worker_interval_s)
