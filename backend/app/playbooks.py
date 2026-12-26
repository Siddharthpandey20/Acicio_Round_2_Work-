"""Versioned rules for each brand: what the agent may do, how it speaks, when a person decides.

A published version is never edited. Changing or rolling back publishes a new one, with a name, a note and the
differences. Some rules are not settings: `FIXED` cannot be switched off for any brand.
"""

from typing import Any

from . import cases
from .clock import iso
from .copy import LANG_NAMES, LANGS
from .store import get_store, lock

ACTIONS = ("reattempt", "address", "prepaid", "rto")
REASONS = (
    "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
)
MODES = ("shadow", "assisted", "automated")
FIXED = {
    "confirm_before_write": (
        True,
        "The customer must see the exact change and say yes before the TMS is changed",
    ),
    "max_reminders": (1, "One reminder at most. After that the desk has it"),
    "offer_discounts": (False, "The agent never offers a discount, refund, compensation or free delivery"),
    "stop_is_final": (True, "After STOP the customer is not messaged again, by the agent or by the desk"),
    "human_available": (True, "A customer who asks for a person gets one"),
}
FIELDS = tuple(cases.DEFAULT_BRAND)
LABEL = {
    "tone": "Greeting", "actions": "Allowed actions", "languages": "Languages", "reminder_minutes": "Reminder after", "mode": "Rollout mode",
    "desk_reasons": "Reasons left to the desk", "disputes": "Disputed attempts", "unclear_limit": "Unclear messages before the desk",
    "voice": "Voice call after no reply",
}  # fmt: skip


class Invalid(Exception):
    def __init__(self, problems: list[dict]):
        super().__init__("; ".join(p["problem"] for p in problems))
        self.problems = problems


class Stale(Exception):
    pass


def check(config: Any, now: dict | None = None) -> tuple[dict, list[dict], list[str]]:
    """(clean configuration, problems that block publishing, warnings that do not). What is left out keeps its
    value from `now`, the running version."""
    now = now or config_of(cases.DEFAULT_BRAND)
    problems, warnings = [], []

    def bad(field: str, problem: str) -> None:
        problems.append({"field": field, "problem": problem})

    if not isinstance(config, dict):
        return {}, [{"field": "", "problem": "The configuration must be a JSON object"}], []
    clean = {k: config.get(k, now[k]) for k in FIELDS}
    for key, value in config.items():
        if key in FIXED:
            if value != FIXED[key][0] or type(value) is not type(FIXED[key][0]):
                bad(key, f"{key} is fixed for safety. {FIXED[key][1]}.")
        elif key not in FIELDS and key != "name":
            bad(str(key)[:60], f"Unknown setting “{str(key)[:60]}”")

    if clean["tone"] not in ("formal", "warm"):
        bad("tone", "The greeting must be formal or warm")
    actions = clean["actions"]
    if (
        not isinstance(actions, dict)
        or set(actions) - set(ACTIONS)
        or not all(isinstance(v, bool) for v in actions.values())
    ):
        bad("actions", f"Actions must be true or false for: {', '.join(ACTIONS)}")
    else:
        clean["actions"] = {a: actions.get(a, now["actions"][a]) for a in ACTIONS}
        if not any(clean["actions"].values()):
            warnings.append("No action is allowed, so every conversation ends at the desk.")
        elif not clean["actions"]["reattempt"]:
            warnings.append("The agent cannot book a re-attempt. Every slot request goes to the desk.")
    languages = clean["languages"]
    if not isinstance(languages, list) or not languages or [x for x in languages if x not in LANGS]:
        bad("languages", "Choose at least one of English, Hindi, Hinglish and Tamil")
    else:
        clean["languages"] = [x for x in LANGS if x in languages]
        if missing := [LANG_NAMES[x] for x in LANGS if x not in languages]:
            warnings.append(
                f"Customers who write in {', '.join(missing)} will be answered in another language."
            )
    for field, low, high, name in (("reminder_minutes", 15, 1440, "The reminder must come after 15 minutes to 24 hours"), ("unclear_limit", 1, 3, "The desk must get a chat after 1 to 3 unclear messages")):  # fmt: skip
        if (
            not isinstance(clean[field], int)
            or isinstance(clean[field], bool)
            or not low <= clean[field] <= high
        ):
            bad(field, name)
    if clean["mode"] not in MODES:
        bad("mode", "The mode must be shadow, assisted or automated")
    reasons = clean["desk_reasons"]
    if not isinstance(reasons, list) or [r for r in reasons if r not in REASONS]:
        bad("desk_reasons", "Unknown failure reason")
    else:
        clean["desk_reasons"] = [r for r in REASONS if r in reasons]
        if len(clean["desk_reasons"]) == len(REASONS):
            warnings.append("Every reason goes to the desk, so the agent only sends the first message.")
    if clean["voice"] not in ("off", "after_silence"):
        bad("voice", "Voice calls must be off or after_silence")
    if clean["disputes"] not in ("continue", "desk"):
        bad("disputes", "Disputed attempts must be continue or desk")
    return clean, problems, warnings


def diff(old: dict, new: dict) -> list[dict]:
    return [{"field": k, "label": LABEL[k], "from": old[k], "to": new[k]} for k in FIELDS if old[k] != new[k]]


def config_of(doc: dict) -> dict:
    return {k: doc[k] for k in FIELDS}


def _log(name: str) -> str:
    return f"PLAYBOOK#{name}"


def versions(name: str) -> list[dict]:
    """Newest first."""
    return get_store().query(_log(name))[::-1]


def publish(name: str, config: Any, by: str, note: str, base: int, rolled_back_to: int | None = None) -> dict:
    clean, problems, _ = check(config)
    if problems:
        raise Invalid(problems)
    with lock(f"playbook-{name}"):
        now = cases.brand(name)
        if now["version"] != base:
            raise Stale(f"{name} is at version {now['version']} now. Reload it and apply your change again.")
        old = config_of(now)
        changes = diff(old, clean)
        if not changes:
            raise Invalid([{"field": "", "problem": "Nothing changed"}])
        if now["version"] == 0:
            # Keep what was running before the first published change, so there is something to go back to.
            get_store().put_if_absent(_log(name), "000000", {"version": 0, "config": old, "by": None, "at": None, "note": "Starting settings", "changes": [], "rolled_back_to": None})  # fmt: skip
        doc = {
            "version": now["version"] + 1, "config": clean, "by": by, "at": iso(), "note": note, "changes": changes, "rolled_back_to": rolled_back_to,
        }  # fmt: skip
        get_store().put(_log(name), f"{doc['version']:06d}", doc)
        get_store().put(
            "BRAND", name, {**clean, "version": doc["version"], "published_at": doc["at"], "published_by": by}
        )
        return cases.brand(name)


def rollback(name: str, version: int, by: str, base: int) -> dict:
    target = next((v for v in versions(name) if v["version"] == version), None)
    if not target:
        raise Invalid([{"field": "", "problem": f"{name} has no version {version}"}])
    return publish(name, target["config"], by, f"Rolled back to version {version}", base, version)
