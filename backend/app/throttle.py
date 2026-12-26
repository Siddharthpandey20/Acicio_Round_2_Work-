"""Small shared counters for things strangers can repeat: wrong passcodes and demo chats."""

import time

from fastapi import Request

from .crypto import fingerprint
from .store import get_store


def client(request: Request) -> str:
    return fingerprint(request.client.host if request.client else "unknown")


def allowed(what: str, who: str, limit: int, window_s: float) -> bool:
    doc = get_store().get("THROTTLE", f"{what}#{who}") or {"at": []}
    return sum(t > time.time() - window_s for t in doc["at"]) < limit


def count(what: str, who: str, window_s: float) -> None:
    now = time.time()

    def fn(doc):
        return {"at": [t for t in (doc or {"at": []})["at"] if t > now - window_s][-500:] + [now]}, None

    get_store().update("THROTTLE", f"{what}#{who}", fn)
