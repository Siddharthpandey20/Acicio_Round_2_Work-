"""Checks of the systems we depend on, run when someone asks. A tick means we just did it and it worked.

Only reads are made against the TMS. The write calls cannot be tested without changing a shipment, so their line
shows the last change the TMS really accepted.
"""

import time

from . import cases, llm, rollout, worker
from .clock import iso
from .config import settings
from .store import get_store
from .tms import TMSClient, TMSError, rows, unwrap

FIELDS = (
    ("awb", "Shipment number", "Every call", True),
    ("ndr_id", "NDR number", "Tells a new failure from an old one", True),
    ("reason_code", "Failure reason", "Chooses the first message", True),
    ("courier_remark", "Courier remark", "Address questions, disputes", False),
    ("attempt_no", "Attempt number", "Priority", True),
    ("attempted_at", "Attempt time", "Priority, disputes", True),
    ("brand", "Brand", "Chooses the playbook", True),
    ("payment_mode", "Payment mode", "Prepaid offer", True),
    ("cod_amount", "Amount", "Answers “how much?”", True),
    ("customer.phone", "Phone", "Reaching the customer, STOP", True),
    ("customer.name", "Name", "Greeting", False),
    ("customer.preferred_language", "Language", "First message", False),
    ("address.line1", "Address", "Corrections", True),
    ("address.city", "City", "Language when none is given", True),
    ("address.pincode", "Pincode", "Corrections", True),
    ("items", "Items", "Names the order", False),
)


def _get(row: dict, path: str):
    for part in path.split("."):
        row = row.get(part) if isinstance(row, dict) else None
    return row


def last() -> dict | None:
    return get_store().get("CHECKS", "last")


def run(by: str) -> dict:
    out: list[dict] = []

    def step(key: str, label: str, fn) -> bool:
        began = time.monotonic()
        try:
            status, detail = fn()
        except TMSError as exc:
            code = getattr(exc, "status", None)
            status, detail = "fail", "The TMS refused our key" if code in (401, 403) else exc.message
        except Exception as exc:
            status, detail = "fail", f"Failed: {type(exc).__name__}"
        out.append({"key": key, "label": label, "status": status, "detail": detail, "ms": round((time.monotonic() - began) * 1000), "at": iso()})  # fmt: skip
        return status == "ok"

    seen: dict = {"rows": [], "coverage": []}
    client = TMSClient(settings.tms_api_key, deadline_s=25) if settings.tms_api_key else None

    def connect():
        if not client:
            return "fail", "No TMS key is set"
        body = client.list_ndr("open", 1).body
        seen["rows"], seen["total"] = rows(body), body.get("total") if isinstance(body, dict) else None
        if not seen["rows"]:
            return "warn", "The key works, but the feed is empty"
        return "ok", f"Key accepted. {seen['total'] or len(seen['rows'])} open NDRs"

    def pages():
        second = rows(client.list_ndr("open", 2).body)
        if not second:
            return (
                ("ok", "One page is enough")
                if len(seen["rows"]) < 50
                else ("fail", "Page 2 is empty although page 1 is full")
            )
        same = {r["awb"] for r in seen["rows"]} & {r["awb"] for r in second}
        seen["rows"] = seen["rows"] + second
        return (
            ("fail", f"{len(same)} shipments are on both pages")
            if same
            else ("ok", f"Page 2 has {len(second)} other shipments")
        )

    def schema():
        sample, need = seen["rows"], []
        for path, label, used, required in FIELDS:
            have = sum(_get(r, path) not in (None, "", []) for r in sample)
            seen["coverage"].append(
                {
                    "field": path,
                    "label": label,
                    "used": used,
                    "required": required,
                    "have": have,
                    "of": len(sample),
                }
            )
            if required and have < len(sample):
                need.append(label.lower())
        unknown = {r.get("reason_code") for r in sample} - set(cases_reasons())
        if need or unknown:
            return "warn", "; ".join(filter(None, [f"Missing in some rows: {', '.join(need)}" if need else "", f"Unknown reasons: {', '.join(map(str, unknown))}" if unknown else ""]))  # fmt: skip
        return "ok", f"All required fields are filled in {len(sample)} of {len(sample)} rows"

    def shipment():
        body = unwrap(client.shipment(seen["rows"][0]["awb"]).body)
        need = [k for k in ("awb", "status", "next_attempt", "opted_out") if k not in body]
        return (
            ("warn", f"Missing: {', '.join(need)}")
            if need
            else ("ok", "Status, next attempt and opt-out can be read back")
        )

    def pincode():
        pin = str(_get(seen["rows"][0], "address.pincode"))
        answer = unwrap(client.pincode(pin).body)
        if "serviceable" not in answer:
            return "warn", "The answer has no “serviceable” field"
        return "ok", f"{pin[:3]}••• is {'served' if answer['serviceable'] else 'not served'}"

    if step("connect", "Connection and key", connect):
        step("pages", "Pagination", pages)
        step("schema", "Field coverage", schema)
        step("shipment", "Shipment lookup", shipment)
        step("pincode", "Pincode check", pincode)
    else:
        for key, label in (
            ("pages", "Pagination"),
            ("schema", "Field coverage"),
            ("shipment", "Shipment lookup"),
            ("pincode", "Pincode check"),
        ):
            out.append(
                {
                    "key": key,
                    "label": label,
                    "status": "unknown",
                    "detail": "Not run: no connection",
                    "ms": None,
                    "at": iso(),
                }
            )

    def writes():
        done = [c["resolved_at"] for c in cases.all_cases() if c["outcomes"] and c["resolved_at"]]
        waiting = sum(c["state"] == cases.ACTION_PENDING for c in cases.all_cases())
        if waiting:
            return "warn", f"{waiting} changes have no clear answer yet and are being retried"
        if not done:
            return (
                "unknown",
                "No change has been sent yet. A test would change a real shipment, so we do not make one",
            )
        seen["last_write"] = max(done)
        return (
            "ok",
            f"{len(done)} shipment{'s' if len(done) != 1 else ''} changed so far. Not tested now, because a test would change a shipment",
        )

    def budget():
        if not client:
            return "unknown", "No TMS key is set"
        doc = get_store().get("RATE", client.key_id) or {"calls": [], "blocked_until": 0}
        used = sum(c[0] > time.time() - 60 for c in doc["calls"])
        limit = settings.tms_rate_limit
        if doc["blocked_until"] > time.time():
            return "warn", "The TMS asked us to slow down. We are waiting"
        return ("warn" if used >= limit else "ok"), f"{used} of {limit} calls used in the last minute"

    def feed():
        if not client:
            return "unknown", "No TMS key is set"
        sync = worker.sync_state()
        if sync["error"]:
            return "fail", sync["error"]
        if not sync["last_full_pass_at"]:
            return "warn", f"First reading of the whole feed is under way, page {sync['page']}"
        seen["last_sync"] = sync["last_full_pass_at"]
        return "ok", "The whole feed has been read"

    def model():
        s = llm.status()
        if not s["provider"]:
            return "unknown", "Not connected. The agent reads messages with rules only"
        if s["paused"]:
            return "warn", "Paused after failures. Rules answer until it is back"
        return (
            ("ok", f"{s['ok']} valid answers, {s['failed']} failures so far")
            if s["verified"]
            else ("unknown", "Key set, not used yet")
        )

    def storage():
        mark = iso()
        get_store().put("CHECKS", "probe", {"at": mark})
        ok = (get_store().get("CHECKS", "probe") or {}).get("at") == mark
        return ("ok", "Written and read back") if ok else ("fail", "Read back something else")

    step("writes", "Shipment changes", writes)
    step("budget", "Rate limit", budget)

    def hook():
        if not settings.webhook_secret:
            return "unknown", "Not set up. Polling finds every NDR without it"
        got = get_store().get("TMSLOG", "webhook")
        if not got:
            return "unknown", "Set up, no event received yet. Polling finds every NDR without it"
        seen["last_webhook"] = got["at"]
        return "ok", "Events arrive. They are only a hint: the TMS is always read again"

    step("feed", "NDR feed", feed)
    step("hook", "Webhook", hook)
    step("model", "Language model", model)
    step("storage", "Storage", storage)
    result = {
        "at": iso(), "by": by, "checks": out, "coverage": seen["coverage"], "last_write": seen.get("last_write"), "last_sync": seen.get("last_sync"), "last_webhook": seen.get("last_webhook"),
        "live": not any(h in settings.tms_base_url for h in ("127.0.0.1", "localhost")),
    }  # fmt: skip
    get_store().put("CHECKS", "last", result)
    return result


def cases_reasons() -> tuple[str, ...]:
    from .playbooks import REASONS

    return REASONS


def errors() -> list[dict]:
    return (get_store().get("TMSLOG", "errors") or {}).get("items", [])


# Before the agent gets more freedom ------------------------------------------------------------------------------


def gate(by: str) -> dict:
    """The checks that must pass before a looser rollout mode. They run now; an old result does not count."""
    from . import lab

    result, suite = run(by), lab.quick_check()
    status = {c["key"]: c["status"] for c in result["checks"]}
    items = [
        {"key": "suite", "label": "Agent Lab cases", "ok": suite["passed"] == suite["total"], "detail": f"{suite['passed']} of {suite['total']} passed in the simulator, rules only" + (f". Failed: {', '.join(suite['failed'][:5])}" if suite["failed"] else "")},
        *(
            {"key": k, "label": label, "ok": status[k] == "ok", "detail": next(c["detail"] for c in result["checks"] if c["key"] == k)}
            for k, label in (("connect", "TMS connection"), ("schema", "TMS fields"), ("shipment", "TMS read-back"), ("storage", "Storage"))
        ),
        {"key": "pending", "label": "No change is waiting for a TMS answer", "ok": status["writes"] != "warn", "detail": next(c["detail"] for c in result["checks"] if c["key"] == "writes")},
    ]  # fmt: skip
    return {
        "at": iso(),
        "by": by,
        "ok": all(i["ok"] for i in items),
        "items": items,
        "mode": rollout.current()["mode"],
    }
