"""A local stand-in for the Dellivery TMS, built from its documented contract.

For tests and offline development only. It misbehaves on purpose: random 500s, writes that
commit and then lose their response, 429s with Retry-After, and no dedupe without a key.
Run it:  python -m tools.mock_tms ndr_events.jsonl
"""

import json
import random
import sys
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

CITY_BY_PREFIX = {
    "110": "Delhi", "302": "Jaipur", "226": "Lucknow", "800": "Patna", "400": "Mumbai", "411": "Pune", "500": "Hyderabad",
    "560": "Bengaluru", "600": "Chennai", "641": "Coimbatore",
}  # fmt: skip


class MockTMS:
    def __init__(self, ndrs: list[dict], fail_before=0.0, fail_after=0.0, rate_limit=30, seed=7, today=None):
        self.ndrs = {n["awb"]: {**n, "status": n.get("status", "open")} for n in ndrs}
        self.shipments = {
            n["awb"]: {
                "awb": n["awb"], "status": "ndr", "payment_mode": n["payment_mode"], "address": dict(n["address"]),
                "customer": n["customer"], "reattempts": [], "opted_out": False,
            }
            for n in ndrs
        }  # fmt: skip
        self.fail_before, self.fail_after, self.rate_limit = fail_before, fail_after, rate_limit
        self.rng, self.lock = random.Random(seed), threading.RLock()
        self.idempotent: dict[tuple, tuple[int, dict]] = {}
        self.calls: list[float] = []
        self.requests: list[tuple[str, str, str | None]] = []
        self.rate_limited = 0
        self.today = today or (lambda: datetime.now(ZoneInfo("Asia/Kolkata")).date())

    def handle(
        self, method: str, path: str, params: dict, body: dict | None, key: str | None, auth: str
    ) -> tuple[int, dict, dict]:
        with self.lock:
            if auth in ("", "Bearer bad"):
                return 401, {"error": {"code": "unauthorized", "message": "Unknown API key"}}, {}
            now = time.time()
            self.calls = [t for t in self.calls if t > now - 60]
            if len(self.calls) >= self.rate_limit:
                self.rate_limited += 1
                return 429, {"error": {"code": "rate_limited", "message": "Slow down"}}, {"Retry-After": "1"}
            self.calls.append(now)
            self.requests.append((method, path, key))
            if self.rng.random() < self.fail_before:
                return 500, {"error": "internal"}, {}
            if key and (path, key) in self.idempotent:
                status, answer = self.idempotent[(path, key)]
            else:
                status, answer = self._route(method, path.strip("/").split("/")[1:], params, body or {})
                if key and status < 300:
                    self.idempotent[(path, key)] = (status, answer)
            if method == "POST" and self.rng.random() < self.fail_after:
                return 500, {"error": "internal"}, {}
            return status, answer, {}

    def _route(self, method, parts, params, body):
        def bad(code, message, status=422):
            return status, {"error": {"code": code, "message": message}}

        if parts[0] == "pincodes":
            pin = parts[1]
            if len(pin) != 6 or not pin.isdigit():
                return bad("invalid_pincode", "Pincode must have 6 digits", 400)
            city = CITY_BY_PREFIX.get(pin[:3])
            return 200, {"pincode": pin, "serviceable": bool(city), "city": city}
        if parts[0] == "ndr":
            if params.get("awb"):
                hits = [n for n in self.ndrs.values() if n["awb"] == params["awb"]]
                return 200, {"data": hits, "page": 1, "total": len(hits)}
            pool = [n for n in self.ndrs.values() if n["status"] == params.get("status", "open")]
            page, size = int(params.get("page", 1)), min(50, int(params.get("per_page", 50)))
            return 200, {
                "data": pool[(page - 1) * size : page * size],
                "page": page,
                "per_page": size,
                "total": len(pool),
            }
        if parts[0] == "webhooks":
            return 201, {"ok": True}
        shipment = self.shipments.get(parts[1])
        if not shipment:
            return bad("not_found", "Unknown AWB", 404)
        if method == "GET":
            return 200, shipment
        action, ndr = parts[2], self.ndrs[parts[1]]
        if action == "reattempt":
            day = date.fromisoformat(body["date"])
            if not 0 <= (day - self.today()).days <= 3 or day.weekday() == 6:
                return bad("invalid_date", "Date must be within 3 days and not a Sunday")
            shipment["reattempts"].append({"date": body["date"], "slot": body["slot"]})
            shipment["status"] = "reattempt_scheduled"
        elif action == "address":
            if body["pincode"][:3] not in CITY_BY_PREFIX or len(body["pincode"]) != 6:
                return bad("unserviceable_pincode", "Pincode is not serviceable")
            shipment["address"] = {k: body[k] for k in ("line1", "landmark", "city", "pincode")}
        elif action == "payment-mode":
            shipment["payment_mode"] = "PREPAID"
        elif action == "rto":
            shipment["status"] = "rto"
        elif action == "opt-out":
            shipment["opted_out"] = True
            return 200, shipment
        ndr["status"] = "closed"
        return 200, shipment

    # Adapters -----------------------------------------------------------------
    def transport(self) -> httpx.MockTransport:
        def respond(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content) if req.content else None
            status, answer, headers = self.handle(
                req.method, req.url.path, dict(req.url.params), body, req.headers.get("idempotency-key"), req.headers.get("authorization", "")
            )  # fmt: skip
            return httpx.Response(status, json=answer, headers=headers)

        return httpx.MockTransport(respond)

    def app(self) -> FastAPI:
        api = FastAPI()

        @api.api_route("/v1/{path:path}", methods=["GET", "POST"])
        async def any_route(
            path: str,
            request: Request,
            idempotency_key: str | None = Header(None),
            authorization: str = Header(""),
        ):
            body = await request.json() if await request.body() else None
            status, answer, headers = self.handle(
                request.method,
                f"/v1/{path}",
                dict(request.query_params),
                body,
                idempotency_key,
                authorization,
            )
            return JSONResponse(answer, status, headers)

        return api


def fresh(ndrs: list[dict]) -> list[dict]:
    """Shift attempt times so the newest failure is a few minutes old, as the sandbox does."""
    times = [datetime.fromisoformat(n["attempted_at"].replace("Z", "+00:00")) for n in ndrs]
    shift = datetime.now(times[0].tzinfo) - max(times) - timedelta(minutes=5)
    return [
        {**n, "attempted_at": (t + shift).isoformat().replace("+00:00", "Z")}
        for n, t in zip(ndrs, times, strict=True)
    ]


if __name__ == "__main__":
    import uvicorn

    with open(sys.argv[1], encoding="utf-8") as fh:
        seed = fresh([json.loads(line) for line in fh])
    uvicorn.run(MockTMS(seed, fail_before=0.08, fail_after=0.05).app(), port=8099, log_level="warning")
