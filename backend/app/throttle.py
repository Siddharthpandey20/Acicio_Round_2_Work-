"""Small shared counters for things strangers can repeat: wrong passcodes and demo chats."""

import time

from fastapi import Request

from .crypto import fingerprint
from .store import get_store


def client(request: Request) -> str:
    return fingerprint(request.client.host if request.client else "unknown")


def take(what: str, who: str, limit: int, window_s: float) -> bool:
    """Use one of `limit` tries. Check and count are one step, so parallel requests cannot share a try."""
    now = time.time()

    def fn(doc):
        recent = [t for t in (doc or {"at": []})["at"] if t > now - window_s]
        return ({"at": [*recent, now]}, True) if len(recent) < limit else (None, False)

    return get_store().update("THROTTLE", f"{what}#{who}", fn)


def count(what: str, limit: int, window_s: int) -> bool:
    """The same for large limits shared by everybody: one number per window instead of a list of times."""
    window = int(time.time() // window_s)

    def fn(doc):
        n = doc["n"] if doc and doc["window"] == window else 0
        return ({"window": window, "n": n + 1}, True) if n < limit else (None, False)

    return get_store().update("THROTTLE", f"{what}#all", fn)


def give_back(what: str, who: str) -> None:
    get_store().update(
        "THROTTLE", f"{what}#{who}", lambda doc: ({"at": (doc or {"at": []})["at"][:-1]}, None)
    )
