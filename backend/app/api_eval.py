"""The two public evaluator endpoints. Paths and response shapes are a fixed contract."""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import cases, crypto, engine
from .store import LockTimeout, lock
from .tms import TMSRejected, TMSUnavailable

log = logging.getLogger("rescue.eval")
router = APIRouter(prefix="/api/eval", tags=["evaluation"])


class StartRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    tms_api_key: str = Field(min_length=1, max_length=512)


class MessageRequest(BaseModel):
    text: str = Field(max_length=4000)


class Message(BaseModel):
    text: str


class StartResponse(BaseModel):
    conversation_id: str
    messages: list[Message]


class MessageResponse(BaseModel):
    messages: list[Message]


@router.post("/conversations", response_model=StartResponse)
def start_conversation(body: StartRequest):
    try:
        case = engine.fetch_and_ingest(body.awb, body.tms_api_key, "eval")
    except TMSRejected as exc:
        if exc.status in (401, 403):
            raise HTTPException(401, "The TMS rejected this tms_api_key") from exc
        raise HTTPException(502, f"The TMS refused the lookup: {exc.message}") from exc
    except TMSUnavailable as exc:
        raise HTTPException(
            503, "The TMS did not answer. Please retry.", headers={"Retry-After": "5"}
        ) from exc
    if case is None:
        raise HTTPException(404, "The TMS has no NDR for this AWB")

    try:
        case, messages = _open(case["awb"], body.tms_api_key)
    except LockTimeout as exc:
        raise HTTPException(409, "This shipment is busy with another message. Please retry.") from exc
    return {"conversation_id": case["conversation_id"], "messages": [{"text": m["text"]} for m in messages]}


def _open(awb: str, key: str) -> tuple[dict, list[dict]]:
    with lock(awb):
        case = cases.get(awb)
        if case["tenant"] != crypto.fingerprint(key):
            # The TMS just honoured this key for this shipment, so it is the one to use from now on.
            tenant, phone = crypto.fingerprint(key), str(cases.private(case)["phone"])
            case.update(tenant=tenant, tms_key=crypto.encrypt(key))
            case["customer_id"] = cases.customer_id(case, phone, tenant)
            cases.save(case)
        if not case.get("evaluated"):
            case["evaluated"] = (
                True  # the client's acceptance test must behave the same in every rollout mode
            )
            cases.save(case)
        if case["last_customer_at"]:
            messages = engine.restart(case)
        else:
            # A repeated start (for example after a client timeout) returns the same conversation.
            messages = engine.start(case) or cases.messages(case)
        return case, messages


@router.post("/conversations/{conversation_id}/messages", response_model=MessageResponse)
def send_message(conversation_id: str, body: MessageRequest):
    case = cases.by_conversation(conversation_id)
    if case is None:
        raise HTTPException(404, "Unknown conversation")
    try:
        replies = engine.handle(case["awb"], body.text)
    except LockTimeout as exc:
        raise HTTPException(409, "The previous message is still being processed") from exc
    return {"messages": [{"text": m["text"]} for m in replies]}
