"""Application entry point: API, background worker and the built console."""

import hmac
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import api_chat, api_eval, api_ops, api_studio, api_voice, auth, worker
from .clock import iso
from .config import settings
from .store import get_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
for noisy in ("httpx", "httpx2", "google_genai", "mangum.http"):  # these log URLs, and chat links are secrets
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("rescue")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Handlers are synchronous and spend their time waiting for the TMS, so allow plenty at once.
    anyio.to_thread.current_default_thread_limiter().total_tokens = 120
    get_store()
    stop = threading.Event()
    if settings.run_worker:
        threading.Thread(target=worker.run_forever, args=(stop,), daemon=True, name="worker").start()
    yield
    stop.set()


app = FastAPI(
    title="Dellivery Rescue Desk",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,  # the two public endpoints are described in the README
)
app.include_router(api_chat.router)
app.include_router(api_voice.router)
app.include_router(auth.router)
app.include_router(api_ops.router)
app.include_router(api_studio.router)
if settings.enable_eval_api:
    app.include_router(api_eval.router)


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    # FastAPI's default echoes the input, which here can be an API key or a customer's message.
    problems = [{"field": ".".join(str(p) for p in e["loc"][1:]), "problem": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": "Invalid request", "problems": problems}, status_code=422)


# Everything the pages need is served from here. No other site may be called, framed or posted to.
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"  # chat links are secrets
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = CSP
    # Only the demo page may ask for the microphone, to let a visitor answer the browser call.
    mic = "(self)" if request.url.path == "/demo" else "()"
    response.headers["Permissions-Policy"] = f"camera=(), microphone={mic}, geolocation=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    get_store().get("HEALTH", "ping")
    return {"ok": True, "eval_api": settings.enable_eval_api, "tms_configured": bool(settings.tms_api_key)}


def _awbs(obj) -> set[str]:
    if isinstance(obj, dict):
        own = {str(v) for k, v in obj.items() if k.lower() == "awb" and isinstance(v, str) and len(v) <= 64}
        return own.union(*(_awbs(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(_awbs(v) for v in obj))
    return set()


@app.post("/api/webhooks/tms/{secret}", status_code=202)
async def tms_webhook(secret: str, request: Request):
    if not settings.webhook_secret or not hmac.compare_digest(
        secret.encode(), settings.webhook_secret.encode()
    ):
        raise StarletteHTTPException(404)
    try:
        body = await request.json()
    except ValueError:
        body = {}
    await anyio.to_thread.run_sync(get_store().put, "TMSLOG", "webhook", {"at": iso()})
    awbs = [a for a in _awbs(body) if a.replace("-", "").replace("_", "").isalnum()][:100]
    for awb in awbs:
        await anyio.to_thread.run_sync(get_store().put, "HOOK", awb, {"awb": awb})
    return {"accepted": len(awbs)}


# The console is a single-page app. Serve real files, and index.html for its routes.
DIST = (
    Path(settings.static_dir)
    if settings.static_dir
    else Path(__file__).resolve().parents[2] / "frontend" / "dist"
)


@app.get("/{path:path}", include_in_schema=False)
def console(path: str):
    if path.startswith("api/"):
        raise StarletteHTTPException(404)
    target = (DIST / path).resolve()
    if path and target.is_relative_to(DIST.resolve()) and target.is_file():
        immutable = path.startswith("assets/")
        return FileResponse(
            target,
            headers={"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"},
        )
    index = DIST / "index.html"
    if not index.is_file():
        return JSONResponse(
            {"detail": "Console not built. Run `npm run build` in frontend/."}, status_code=503
        )
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
