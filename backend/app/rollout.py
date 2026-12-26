"""How far the agent may go on its own, for the whole pilot and for each brand.

shadow     it talks and recommends; nothing it decides reaches the TMS
assisted   a person approves each change before it is sent
automated  it sends a change after the customer's clear yes and all checks

The stricter of the pilot's mode and the brand's mode applies. The kill switch stops every automatic message
and write at once. Evaluation and public demo conversations live in their own sandbox tenants and stay
automated: they are the client's acceptance test, not part of the pilot.
"""

from . import cases
from .clock import iso
from .store import get_store, lock

MODES = ("shadow", "assisted", "automated")
EXEMPT = {"eval", "demo"}
DEFAULT = {
    "mode": "automated",
    "paused": False,
    "version": 0,
    "by": None,
    "at": None,
    "note": "Starting setting",
}


def current() -> dict:
    return {**DEFAULT, **(get_store().get("ROLLOUT", "current") or {})}


def history() -> list[dict]:
    return get_store().query("ROLLOUT#LOG")[::-1]


def change(
    by: str, note: str, mode: str | None = None, paused: bool | None = None, base: int | None = None
) -> dict:
    with lock("rollout"):
        old = current()
        if base is not None and base != old["version"]:
            raise Stale("Someone changed the rollout a moment ago. Look at the new setting first.")
        new = {
            "mode": mode or old["mode"],
            "paused": old["paused"] if paused is None else paused,
            "version": old["version"] + 1,
            "by": by,
            "at": iso(),
            "note": note,
        }
        get_store().put(
            "ROLLOUT#LOG", f"{new['version']:06d}", {**new, "from": {k: old[k] for k in ("mode", "paused")}}
        )
        get_store().put("ROLLOUT", "current", new)
        return new


class Stale(Exception):
    pass


def mode_for(case: dict) -> str:
    """shadow | assisted | automated | paused"""
    if case["source"] in EXEMPT or case.get("evaluated"):
        return "automated"
    now = current()
    if now["paused"]:
        return "paused"
    return min(now["mode"], cases.brand(case["brand"])["mode"], key=MODES.index)


def may_write(case: dict, kind: str) -> bool:
    """The gate in front of every write the agent makes. People write through their own path, under their name."""
    mode = mode_for(case)
    if mode == "automated":
        return True
    # STOP protects the customer everywhere, so it only waits while no write at all is wanted.
    return mode == "assisted" and (kind == "opt_out" or bool(case.get("approval")))
