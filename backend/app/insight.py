"""Explains the agent's work from what was recorded: one entry per customer message, one receipt per write."""

import re

from . import actions, cases

CHECKS = {"slot_checked", "address_checked", "guardrail", "action_conflict", "last_look"}


def decisions(case: dict, events: list[dict]) -> list[dict]:
    """Newest first. A turn starts when the customer writes and ends when the agent has decided."""
    turns, turn, on_call = [], None, False
    for e in events:
        if e["type"] in ("call_answered", "call_ended"):
            on_call = e["type"] == "call_answered"
        elif e["type"] == "customer_replied":
            turn = {"at": e["at"], "read": {}, "checks": [], "writes": []}
            if on_call:
                turn["on_call"] = True
        elif turn is None:
            continue
        elif e["type"] == "understood" and e["data"].get("source"):
            turn["read"] = e["data"]
        elif e["type"] in CHECKS:
            turn["checks"].append(
                {"ok": e["data"].get("ok", False), "text": e["title"], "detail": e["data"].get("detail")}
            )
            # Only the TMS's own answer counts as a check. A number of the wrong length never reached it.
            if e["type"] == "address_checked" and e["actor"] == "tms":
                if pin := re.search(r"\b\d{6}\b", e["title"]):
                    turn["pincode"] = {"pincode": pin[0], "serviceable": e["data"].get("ok", False)}
        elif e["type"] == "action_rejected":
            turn["rejected"] = {"title": e["title"], **e["data"]}
        elif e["type"] in ("tms_accepted", "tms_rejected", "tms_no_answer"):
            turn["writes"].append({"kind": e["data"].get("action"), "result": e["type"].removeprefix("tms_")})
        elif e["type"] == "decision":
            turns.append({**turn, **e["data"], "decided": e["title"]})
            turn = None
    return turns[::-1]


def pincode_check(events: list[dict]) -> dict | None:
    """The latest answer the TMS gave about a pincode of this shipment. None means it was never asked."""
    for e in reversed(events):
        if (
            e["type"] == "address_checked"
            and e["actor"] == "tms"
            and (pin := re.search(r"\d{6}", e["title"]))
        ):
            asked = e["data"].get("asked_at") or e["at"]
            return {"pincode": pin[0], "serviceable": e["data"].get("ok") is True, "at": asked}
    return None


def receipts(case: dict, messages: list[dict]) -> list[dict]:
    """What was asked of the TMS and what it answered. Fields the TMS did not send stay empty."""
    out = []
    for a in actions.history(case["awb"]):
        payload = cases.unseal(a["payload"])
        told = None
        if a["status"] == "accepted" and a["actor"] == "agent" and a["kind"] != "opt_out":
            told = next(
                (m["at"] for m in messages if m["sender"] == "agent" and m["at"] >= a["resolved_at"]), None
            )
        out.append(
            {
                "id": a["id"],
                "awb": a["awb"],
                "kind": a["kind"],
                "status": a["status"],
                "requested": {
                    k: payload[k] for k in ("date", "slot", "pincode", "city", "mode") if payload.get(k)
                },
                "actor": a["actor"],
                "basis": a.get("basis"),
                "attempts": a["attempts"],
                "created_at": a["created_at"],
                "resolved_at": a["resolved_at"],
                "error": a["error"],
                "reconciled": a["reconciled"],
                "tms": a.get("tms"),
                "key_hint": a["idempotency_key"][-8:],
                "customer_told_at": told,
            }
        )
    return out[::-1]
