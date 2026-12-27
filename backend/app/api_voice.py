"""Voice endpoints: the provider's webhooks, which must be signed, and the browser call of the public demo."""

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as NotYet
from typing import Annotated
from urllib.parse import parse_qsl

import anyio.to_thread
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from . import voice
from .api_chat import find
from .config import settings
from .engine import NotAllowed
from .store import LockTimeout

TRIAL_PATIENCE_S = 3.0  # a trial line hangs up after 5 seconds, the way there and back included
_slow = ThreadPoolExecutor(max_workers=8, thread_name_prefix="call")

router = APIRouter(prefix="/api/voice", tags=["voice"])


def _run(fn, *args):
    try:
        return fn(*args)
    except LockTimeout as exc:
        raise HTTPException(409, "Still working on your last answer") from exc


# In the browser. Demo parcels only -------------------------------------------------------------------------------


def _browser_call(call_id: str) -> dict:
    call = voice.find(call_id, "browser")
    if not call:
        raise HTTPException(404, "This call has ended")
    return call


@router.post("/browser/{conversation_id}/ring")
def ring(conversation_id: str):
    try:
        call = _run(voice.rehearse, find(conversation_id))
    except NotAllowed as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"call_id": call["id"]}


@router.post("/browser/calls/{call_id}/answer")
def pick_up(call_id: str):
    _browser_call(call_id)
    return _run(voice.answer, call_id)


class Heard(BaseModel):
    n: int = Field(ge=1, le=50)
    speech: str = Field("", max_length=1000)
    digits: Annotated[str, StringConstraints(pattern=r"^[0-9]?$")] = ""


@router.post("/browser/calls/{call_id}/turn")
def turn(call_id: str, body: Heard):
    _browser_call(call_id)
    return _run(voice.heard, call_id, body.n, body.speech, body.digits)


class HungUp(BaseModel):
    declined: bool = False


@router.post("/browser/calls/{call_id}/end", status_code=204)
def hang_up(call_id: str, body: HungUp):
    _browser_call(call_id)
    _run(voice.finish, call_id, "declined" if body.declined else "completed")


# Twilio ----------------------------------------------------------------------------------------------------------


async def _signed_form(request: Request, path: str) -> dict[str, str]:
    raw = await request.body()
    if len(raw) > 20_000:
        raise HTTPException(413, "Too large")
    form = dict(parse_qsl(raw.decode(errors="replace"), keep_blank_values=True))
    url, query = f"{settings.public_url}/api/voice/twilio/{path}", request.url.query
    signature = request.headers.get("x-twilio-signature", "")
    # A GET carries its fields in the address, and the address is then signed with them.
    if not voice.connected() or not voice.signed(f"{url}?{query}" if query else url, form, signature):
        await _in_thread(voice.refused, path, request.method, bool(signature), [*form, *request.query_params])
        raise HTTPException(403, "Not signed by the phone provider")
    return {**request.query_params, **form}


def _xml(call_id: str, out: dict) -> Response:
    return Response(voice.twiml(call_id, out), media_type="text/xml")


def _phone_call(call_id: str) -> dict:
    call = voice.find(call_id, "phone")
    if not call:
        raise HTTPException(404, "No such call")
    return call


@router.api_route("/twilio/{call_id}/answer", methods=["GET", "POST"], include_in_schema=False)
async def twilio_answer(call_id: str, request: Request):
    form = await _signed_form(request, f"{call_id}/answer")
    return await _in_thread(_twilio_answer, call_id, form)


def _twilio_answer(call_id: str, form: dict) -> Response:
    _phone_call(call_id)
    if form.get("AnsweredBy", "").startswith(("machine", "fax")):
        voice.finish(call_id, "machine")  # no message is left: someone else may listen to it
        return _xml(call_id, {"say": [], "locale": "en-IN", "end": True, "next": 0})
    return _xml(call_id, _run(voice.answer, call_id))


@router.api_route("/twilio/{call_id}/turn/{n}", methods=["GET", "POST"], include_in_schema=False)
async def twilio_turn(call_id: str, n: int, request: Request):
    form = await _signed_form(request, f"{call_id}/turn/{n}")
    return await _in_thread(_twilio_turn, call_id, n, form)


def _twilio_turn(call_id: str, n: int, form: dict) -> Response:
    _phone_call(call_id)
    try:
        sure = float(form["Confidence"]) if form.get("Confidence") else None
    except ValueError:
        sure = None
    said = (call_id, n, form.get("SpeechResult", ""), form.get("Digits", ""), sure)
    if not settings.voice_trial:
        return _xml(call_id, _run(voice.heard, *said))
    try:
        return _xml(call_id, _slow.submit(voice.heard, *said).result(timeout=TRIAL_PATIENCE_S))
    except (NotYet, LockTimeout):  # the turn goes on, and its answer is stored for the next question
        return Response(voice.hold(call_id, n, 0), media_type="text/xml")


@router.api_route(
    "/twilio/{call_id}/turn/{n}/wait/{waited}", methods=["GET", "POST"], include_in_schema=False
)
async def twilio_wait(call_id: str, n: int, waited: int, request: Request):
    await _signed_form(request, f"{call_id}/turn/{n}/wait/{waited}")
    return await _in_thread(_twilio_wait, call_id, n, waited)


def _twilio_wait(call_id: str, n: int, waited: int) -> Response:
    _phone_call(call_id)
    until = time.monotonic() + TRIAL_PATIENCE_S
    while not (out := voice.answered(call_id, n)):
        if time.monotonic() > until:
            return Response(voice.hold(call_id, n, waited), media_type="text/xml")
        time.sleep(0.2)
    return _xml(call_id, out)


@router.post("/twilio/{call_id}/status", include_in_schema=False, status_code=204)
async def twilio_status(call_id: str, request: Request):
    form = await _signed_form(request, f"{call_id}/status")
    if status := voice.TWILIO_STATUS.get(form.get("CallStatus", "")):
        await _in_thread(voice.finish, call_id, status)
    return Response(status_code=204)


async def _in_thread(fn, *args):
    return await anyio.to_thread.run_sync(fn, *args)
