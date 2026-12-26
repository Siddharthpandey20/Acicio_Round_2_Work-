"""TMS client: shared rate limit, bounded retries, and honest reporting of uncertainty.

A write can be accepted by the TMS and still look like a failure to us (500 or timeout
after commit). So a failed write is never reported as "failed", only as "uncertain", and
callers must retry it with the same Idempotency-Key.
"""

import logging
import random
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from . import isolation
from .clock import iso
from .config import settings
from .crypto import fingerprint
from .store import get_store

log = logging.getLogger("rescue.tms")
WINDOW_S = 60.0
READ_BACK_S = 8.0


class TMSError(Exception):
    """Base class. `message` is safe to show to operators."""

    def __init__(self, message: str, attempts: int = 1):
        super().__init__(message)
        self.message = message
        self.attempts = attempts


class TMSRejected(TMSError):
    """The TMS understood the request and refused it (4xx). Retrying will not help.

    `uncertain` is set when an earlier try of the same write got no clear answer, so the
    refusal does not prove that nothing was applied.
    """

    def __init__(self, status: int, code: str, message: str, attempts: int = 1, uncertain: bool = False):
        super().__init__(message, attempts)
        self.status = status
        self.code = code
        self.uncertain = uncertain


class TMSUnavailable(TMSError):
    """No definite answer in time. For writes, `uncertain` says it may still have been applied."""

    def __init__(self, message: str, attempts: int, uncertain: bool):
        super().__init__(message, attempts)
        self.uncertain = uncertain


@dataclass
class TMSResult:
    status: int
    body: Any
    attempts: int
    replayed: bool = False  # the TMS recognised the key and answered from memory


class RateLimiter:
    """Sliding log of the last minute of calls, kept in the store and shared by every process."""

    def __init__(self, key_id: str):
        self.key_id = key_id
        self.shares_with_worker = bool(settings.tms_api_key) and key_id == fingerprint(settings.tms_api_key)

    def acquire(self, background: bool, deadline: float) -> bool:
        if isolation.current():
            return True  # a simulated TMS has no budget to share
        while True:
            wait = get_store().update("RATE", self.key_id, lambda doc: self._try(doc, background))
            if wait <= 0:
                return True
            if time.monotonic() + wait > deadline:
                return False
            time.sleep(wait + random.uniform(0, 0.05))

    def _try(self, doc: dict | None, background: bool):
        now = time.time()
        doc = doc or {"calls": [], "blocked_until": 0}
        if doc["blocked_until"] > now:
            return None, doc["blocked_until"] - now
        calls = [c for c in doc["calls"] if c[0] > now - WINDOW_S]
        mine = [c for c in calls if c[1] == background]
        total = settings.tms_rate_limit
        # Only the pilot's own key is polled in the background, so only that key keeps a reserve.
        reserve = settings.tms_background_reserve if self.shares_with_worker else 0
        share = settings.tms_background_limit if background else total - reserve
        waits = [
            group[len(group) - cap][0] + WINDOW_S - now
            for group, cap in ((calls, total), (mine, share))
            if len(group) >= cap
        ]
        if waits:
            return None, max(waits) + 0.01
        calls.append([now, background])
        return {"calls": calls, "blocked_until": 0}, 0

    def block(self, seconds: float) -> None:
        until = time.time() + seconds

        def fn(doc):
            doc = doc or {"calls": [], "blocked_until": 0}
            return {**doc, "blocked_until": max(doc["blocked_until"], until)}, None

        get_store().update("RATE", self.key_id, fn)


def _base_url(key_id: str) -> str:
    """The address that knows this key. Most keys are never recorded and belong to the first one."""
    if isolation.current() or not settings.tms_fallback_url:
        return settings.tms_base_url
    if key_id not in _home:
        _home[key_id] = (get_store().get("TMSHOST", key_id) or {}).get("url") or settings.tms_base_url
    return _home[key_id]


_home: dict[str, str] = {}
_http: httpx.Client | None = None
_http_lock = threading.Lock()


def _client() -> httpx.Client:
    global _http
    if world := isolation.current():
        return world.http
    with _http_lock:
        if _http is None:
            _http = httpx.Client(
                timeout=httpx.Timeout(settings.tms_timeout_s, connect=5),
                limits=httpx.Limits(max_connections=64),
            )
        return _http


def set_http_client(client: httpx.Client | None) -> None:
    global _http
    _http = client


MAX_PAUSE_S = 120.0  # a wrong Retry-After must not stop every process for a day


def _retry_after(res: httpx.Response) -> float:
    raw = res.headers.get("retry-after", "")
    try:
        return min(MAX_PAUSE_S, max(0.0, float(raw)))
    except ValueError:
        pass
    try:
        return min(MAX_PAUSE_S, max(0.0, parsedate_to_datetime(raw).timestamp() - time.time()))
    except (TypeError, ValueError):
        return 5.0


def _error_parts(res: httpx.Response) -> tuple[str, str]:
    try:
        body = res.json()
    except ValueError:
        return f"http_{res.status_code}", f"TMS returned HTTP {res.status_code}"
    err = body.get("error", body) if isinstance(body, dict) else body
    if isinstance(err, dict):
        code = err.get("code") or err.get("type") or err.get("error") or f"http_{res.status_code}"
        return str(code), str(err.get("message") or err.get("detail") or code)
    code = body.get("code") if isinstance(body, dict) else None
    message = body.get("message") if isinstance(body, dict) else None
    return str(code or err)[:80], str(message or err)[:300]


def _remember(call: str, problem: str) -> None:
    """The last failures, for the integration page. Never a key, a shipment number or a body."""

    def fn(doc):
        items = [{"at": iso(), "call": call, "problem": problem}, *((doc or {}).get("items") or [])]
        return {"items": items[:20]}, None

    get_store().update("TMSLOG", "errors", fn)


def new_sandbox_tenant(name: str) -> str:
    for attempt in range(4):
        try:
            res = _client().post(settings.tms_base_url + "/v1/sandbox/tenants", json={"name": name})
            if res.status_code < 300:
                return res.json()["api_key"]
        except httpx.TransportError as exc:
            log.info("sandbox tenant attempt=%d outcome=%s", attempt + 1, type(exc).__name__)
        time.sleep(random.uniform(0.2, 0.5 * 2**attempt))
    raise TMSUnavailable("The TMS sandbox did not create a tenant", 4, False)


_deadline: ContextVar[float | None] = ContextVar("tms_deadline", default=None)


@contextmanager
def deadline(seconds: float) -> Iterator[None]:
    """A shorter limit for everything inside, for a caller who cannot wait. What is not settled by then is finished by
    the worker with the same key, as after any lost answer."""
    token = _deadline.set(seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


class TMSClient:
    def __init__(self, api_key: str, background: bool = False, deadline_s: float | None = None):
        self._key = api_key
        self.key_id = fingerprint(api_key)
        self.background = background
        # One client serves one turn, and everything it does shares this deadline.
        self.expires = time.monotonic() + (
            deadline_s or _deadline.get() or settings.tms_deadline_s * (3 if background else 1)
        )
        self.patient = _deadline.get() is None
        self.limiter = RateLimiter(self.key_id)

    def _request(
        self, method: str, path: str, *, params=None, json=None, idempotency_key: str | None = None
    ) -> TMSResult:
        write = method != "GET"
        if write and not idempotency_key:
            raise ValueError("TMS writes must carry an Idempotency-Key")
        headers = {"Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        # A write leaves time to read the shipment back; a read gets at least one fair try.
        now = time.monotonic()
        deadline = (
            self.expires - (READ_BACK_S if self.patient else 3) if write else max(self.expires, now + 2)
        )
        attempts, uncertain, last = 0, False, "no attempt was possible"
        base = _base_url(self.key_id)
        other = "" if isolation.current() or base == settings.tms_fallback_url else settings.tms_fallback_url

        while attempts < 7:
            if not self.limiter.acquire(self.background, deadline):
                last = "rate limit budget exhausted"
                break
            attempts += 1
            delay = random.uniform(0.2, min(6.0, 0.5 * 2**attempts))
            try:
                res = _client().request(method, base + path, params=params, json=json, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last = type(exc).__name__  # never reached the TMS, so nothing was applied
            except httpx.TransportError as exc:
                last, uncertain = type(exc).__name__, uncertain or write
            else:
                if res.status_code < 300:
                    try:
                        body = res.json() if res.content else {}
                    except ValueError:
                        body = {}
                    replayed = res.headers.get("idempotent-replay") == "true"
                    if base != _base_url(self.key_id):
                        get_store().put("TMSHOST", self.key_id, {"url": base})
                        _home[self.key_id] = base
                    return TMSResult(res.status_code, body, attempts, replayed)
                if res.status_code == 401 and other:
                    base, other = other, ""  # a 401 changed nothing, so the same call may go to the other
                    continue
                if res.status_code == 429:
                    delay = _retry_after(res) + random.uniform(0.05, 0.3)
                    self.limiter.block(delay)
                    last = "rate limited"
                elif res.status_code >= 500 or res.status_code == 408:
                    last, uncertain = f"HTTP {res.status_code}", uncertain or write
                else:
                    raise TMSRejected(
                        res.status_code, *_error_parts(res), attempts=attempts, uncertain=uncertain
                    )
            log.info("tms %s attempt=%d outcome=%s", method, attempts, last)
            if time.monotonic() + delay > deadline:
                break
            if not isolation.current():
                time.sleep(delay)
        _remember(f"{method} {path.split('/')[2]}", last)
        raise TMSUnavailable(f"TMS did not answer ({last})", attempts, uncertain)

    # Reads
    def list_ndr(self, status: str = "open", page: int = 1, per_page: int = 50) -> TMSResult:
        return self._request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page})

    def find_ndr(self, awb: str) -> TMSResult:
        return self._request("GET", "/v1/ndr", params={"awb": awb})

    def shipment(self, awb: str) -> TMSResult:
        return self._request("GET", f"/v1/shipments/{awb}")

    def pincode(self, pincode: str) -> TMSResult:
        return self._request("GET", f"/v1/pincodes/{pincode}")

    # Sandbox
    def new_sandbox_ndr(self, reason: str, language: str, name: str) -> dict:
        body = {"reason_code": reason, "language": language, "customer_name": name}
        key = f"demo-{uuid.uuid4().hex}"
        return unwrap(self._request("POST", "/v1/sandbox/ndr", json=body, idempotency_key=key).body)

    # Writes
    def write(self, awb: str, kind: str, payload: dict, idempotency_key: str) -> TMSResult:
        return self._request(
            "POST", f"/v1/shipments/{awb}/{WRITE_PATHS[kind]}", json=payload, idempotency_key=idempotency_key
        )

    def register_webhook(self, url: str, idempotency_key: str) -> TMSResult:
        return self._request("POST", "/v1/webhooks", json={"url": url}, idempotency_key=idempotency_key)


WRITE_PATHS = {
    "reattempt": "reattempt",
    "address": "address",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}


def rows(body: Any) -> list[dict]:
    """The list inside a collection response, whatever the envelope is called."""
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("data", "items", "ndrs", "ndr", "results", "events"):
            if isinstance(body.get(key), list):
                return body[key]
            if isinstance(body.get(key), dict):
                return [body[key]]
        if "awb" in body:
            return [body]
    return []


def unwrap(body: Any) -> dict:
    if isinstance(body, dict):
        for key in ("shipment", "data", "pincode"):
            if isinstance(body.get(key), dict):
                return body[key]
        return body
    return {}
