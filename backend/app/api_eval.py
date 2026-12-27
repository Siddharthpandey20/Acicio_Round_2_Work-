"""The two public evaluator endpoints. Paths and response shapes are a fixed contract."""

import logging
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import cases, engine
from .store import LockTimeout, lock
from .tms import TMSRejected, TMSUnavailable

log = logging.getLogger("rescue.eval")
router = APIRouter(prefix="/api/eval", tags=["evaluation"])


class StartRequest(BaseModel):
    awb: str = Field(max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=512)

    @field_validator("awb")
    @classmethod
    def an_awb(cls, awb: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", awb.strip()):
            raise ValueError("awb must be 1 to 64 letters, digits, - or _")
        return awb.strip()

    @field_validator("tms_api_key")
    @classmethod
    def printable(cls, key: str) -> str:
        """An HTTP header cannot carry anything else, so such a key was never issued."""
        if not re.fullmatch(r"[\x21-\x7e]+", key.strip()):
            raise HTTPException(401, "The TMS rejected this tms_api_key")
        return key.strip()


class MessageRequest(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def not_endless(cls, text: str) -> str:
        """A very long message is cut in the middle, not refused: a STOP can stand at either end."""
        return text if len(text) <= 4000 else f"{text[:3000]}\n{text[-900:]}"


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
        case, messages = _open(case["awb"])
    except LockTimeout as exc:
        raise HTTPException(409, "This shipment is busy with another message. Please retry.") from exc
    return {"conversation_id": case["conversation_id"], "messages": [{"text": m["text"]} for m in messages]}


def _open(awb: str) -> tuple[dict, list[dict]]:
    with lock(awb):
        case = cases.get(awb)
        cases.link(case)  # a crash right after creating the case can leave it without one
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
    if case is None or cases.replaced(conversation_id, case):
        raise HTTPException(404, "Unknown conversation")
    try:
        replies = engine.handle(case["awb"], body.text)
    except LockTimeout as exc:
        raise HTTPException(409, "The previous message is still being processed") from exc
    return {"messages": [{"text": m["text"]} for m in replies]}
