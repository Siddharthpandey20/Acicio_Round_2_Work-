"""Who may use the operations console.

One shared passcode opens a session. The browser gets a random token in an HttpOnly cookie, we keep
only its hash, and changing the passcode or signing out ends sessions at once. Without a passcode the
console stays shut: nothing falls back to open.
"""

import hashlib
import hmac
import re
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import throttle
from .config import settings
from .crypto import fingerprint
from .store import get_store

COOKIE, PATH, HOURS = "rescue_desk", "/api/ops", 12
MIN_PASSCODE = 8
router = APIRouter(prefix=PATH, tags=["operations"])


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _guard_writes(request: Request) -> None:
    # Another site can make a browser send a POST, but not with this header, and we allow no CORS.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-rescue-desk") != "1":
        raise HTTPException(403, "Request refused")


def require_ops(request: Request) -> str:
    """The signed-in operator's name."""
    _guard_writes(request)
    token = request.cookies.get(COOKIE, "")
    session = get_store().get("SESSION", _key(token)) if token else None
    if (
        not session
        or not settings.ops_passcode
        or session["expires"] < time.time()
        or session["passcode"] != fingerprint(settings.ops_passcode)
    ):
        raise HTTPException(401, "Sign in to the desk")
    return session["name"]


class Login(BaseModel):
    passcode: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=40)


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    _guard_writes(request)
    if len(settings.ops_passcode) < MIN_PASSCODE:
        raise HTTPException(503, f"The desk is locked: set OPS_PASSCODE to {MIN_PASSCODE} characters or more")
    who = throttle.client(request)
    name = re.sub(r"[^\w .'-]", "", body.name).strip()
    if not name:
        raise HTTPException(422, "Enter your name")
    # The shared limit is far above what an honest desk needs, so a stranger cannot use it to lock the desk out.
    if not (throttle.take("login", who, 8, 900) and throttle.count("login", 5000, 900)):
        raise HTTPException(429, "Too many wrong passcodes. Try again in 15 minutes.", {"Retry-After": "900"})
    if not hmac.compare_digest(body.passcode.encode(), settings.ops_passcode.encode()):
        raise HTTPException(401, "That passcode is not right")
    throttle.give_back("login", who)
    token = secrets.token_urlsafe(32)
    get_store().put(
        "SESSION",
        _key(token),
        {"name": name, "expires": time.time() + HOURS * 3600, "passcode": fingerprint(settings.ops_passcode)},
    )
    local = request.url.hostname in ("localhost", "127.0.0.1", "testserver")
    response.set_cookie(
        COOKIE, token, max_age=HOURS * 3600, path=PATH, httponly=True, samesite="strict", secure=not local
    )
    return {"name": name}


@router.post("/logout")
def logout(request: Request, response: Response):
    _guard_writes(request)
    if token := request.cookies.get(COOKIE):
        get_store().delete("SESSION", _key(token))
    response.delete_cookie(COOKIE, path=PATH)
    return {"ok": True}
