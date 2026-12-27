"""API behind Recovery Intelligence, Agent Lab, Playbooks and the FDE Studio. Signed-in desk only."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import (
    cases,
    disputes,
    engine,
    health,
    intelligence,
    lab,
    llm,
    metrics,
    playbooks,
    readiness,
    rollout,
    throttle,
    voice,
)
from .api_chat import new_demo_case
from .api_ops import Desk, _load, _run, shipment
from .auth import require_ops
from .config import settings
from .lab_cases import CASES, CATEGORIES
from .store import lock
from .tms import TMSClient, TMSError, unwrap

router = APIRouter(prefix="/api/ops", tags=["studio"], dependencies=[Depends(require_ops)])
Scope = Literal["pilot", "eval", "demo", "all"]
Note = Annotated[str, Field(min_length=3, max_length=300)]


# Recovery Intelligence -----------------------------------------------------------------------------------------


@router.get("/intelligence")
def report(scope: Scope = "pilot"):
    return intelligence.report(scope)


@router.get("/shipments/{awb}/evidence")
def evidence(awb: str):
    """Reads the shipment from the TMS now, so the list is what the TMS has, not what we hope it has."""
    case = _load(awb)
    try:
        seen = unwrap(TMSClient(cases.api_key(case), deadline_s=8).shipment(cases.tms_awb(case)).body)
    except TMSError:
        seen = None
    return {
        "dispute": intelligence.dispute_row(case) if case.get("dispute") else None,
        "evidence": disputes.evidence(case, seen),
    }


class Verdict(BaseModel):
    verdict: Literal["customer_supported", "courier_supported", "not_established"]
    note: Note


@router.post("/shipments/{awb}/dispute")
def decide_dispute(awb: str, body: Verdict, name: Desk):
    def decide():
        with lock(awb, wait_s=10):
            case = cases.get(awb)
            if (case.get("dispute") or {}).get("status") not in ("open", "decided"):
                raise engine.NotAllowed("There is no dispute on this shipment")
            disputes.decide(case, name, body.verdict, body.note)
            cases.save(case)

    _load(awb)
    _run(decide)
    return shipment(awb)


class ProposalVerdict(BaseModel):
    id: str = Field(max_length=40)
    verdict: Literal["approve", "reject", "agree", "disagree"]
    note: str = Field("", max_length=300)


@router.post("/shipments/{awb}/proposal")
def decide_proposal(awb: str, body: ProposalVerdict, name: Desk):
    _load(awb)
    _run(engine.decide_proposal, awb, name, body.id, body.verdict, body.note)
    return shipment(awb)


# Agent Lab -------------------------------------------------------------------------------------------------------


@router.get("/lab")
def lab_home():
    return {
        "cases": [
            {k: c[k] for k in ("id", "category", "title", "reason", "language", "turns", "fault")}
            for c in CASES
        ],
        "categories": CATEGORIES,
        "runs": lab.runs(),
        "versions": lab.versions(lab.usable_model()),
        "model": llm.status()["model"] if lab.usable_model() else None,
        "pilot": [
            {k: t[k] for k in ("id", "action", "language", "reason", "ok", "first")}
            for t in lab.pilot_traces().values()
        ],
    }


class RunRequest(BaseModel):
    use_model: bool = False


@router.get("/lab/unseen")
def lab_unseen():
    return lab.unseen()


@router.post("/lab/runs")
def start_run(body: RunRequest, name: Desk):
    if body.use_model:
        if not lab.usable_model():
            raise HTTPException(409, "No language model is connected")
        if not throttle.take("lab-model", "all", lab.MODEL_RUNS_PER_HOUR, 3600):
            raise HTTPException(
                429,
                f"The model costs money, so at most {lab.MODEL_RUNS_PER_HOUR} such runs an hour. Rules-only runs have no limit.",
            )
    return lab.begin(name, body.use_model)


@router.post("/lab/runs/{run_id}/step")
def step_run(run_id: str):
    def go():
        with lock(f"lab-{run_id}", wait_s=20):
            return lab.step(run_id)

    run = _run(go)
    if not run:
        raise HTTPException(404, "No such run")
    return run


@router.get("/lab/runs/{run_id}")
def read_run(run_id: str):
    run = lab.find(run_id)
    if not run:
        raise HTTPException(404, "No such run")
    return {**{k: v for k, v in run.items() if k != "results"}, "results": lab.results(run)}


@router.get("/lab/pilot/{conversation}")
def pilot_trace(conversation: str):
    found = lab.pilot_traces().get(conversation)
    if not found:
        raise HTTPException(404, "No such conversation")
    return found


@router.get("/lab/compare")
def compare(old: str, new: str):
    a, b = lab.find(old), lab.find(new)
    if not a or not b or not lab.outcomes(a) or not lab.outcomes(b):
        raise HTTPException(404, "Both runs must be finished")
    return lab.compare(a, b)


class Simulation(BaseModel):
    turns: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=0, max_length=8)
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ]
    language: Literal["en", "hi", "hinglish", "ta"] = "en"
    brand: str | None = Field(None, max_length=80)
    fault: Literal["lost_response", "down"] | None = None
    use_model: bool = False


@router.post("/lab/simulate")
def simulate(body: Simulation):
    """The whole conversation is replayed each time, so the simulator keeps nothing between requests."""
    if body.use_model:
        if not lab.usable_model():
            raise HTTPException(409, "No language model is connected")
        if not throttle.take("lab-simulate", "all", 60, 3600):
            raise HTTPException(
                429, "That is a lot of model calls. Switch the model off, or try again later."
            )
    config = playbooks.config_of(cases.brand(body.brand)) if body.brand else None
    seen = lab.simulate(
        body.turns, body.reason, body.language, brand=body.brand or "Test brand", config=config, source="ops", fault=body.fault, use_model=body.use_model,
    )  # fmt: skip
    return lab.trace(seen)


@router.get("/lab/drills")
def drills():
    """What happens when the model is wrong. A scripted model misreads one message, the rest is the live code."""
    return [lab.drill(key) for key in lab.DRILLS]


# Playbooks -------------------------------------------------------------------------------------------------------


def _playbook(name: str) -> dict:
    now = cases.brand(name)
    return {
        "name": name, "version": now["version"], "published_at": now["published_at"], "published_by": now["published_by"],
        "config": playbooks.config_of(now), "versions": playbooks.versions(name),
        "shipments": sum(c["brand"] == name for c in cases.all_cases()),
    }  # fmt: skip


def _known(name: str) -> None:
    if name not in {c["brand"] for c in cases.all_cases()}:
        raise HTTPException(404, "No shipment of this brand has been read yet")


@router.get("/playbooks")
def all_playbooks():
    count: dict[str, int] = {}
    for c in cases.all_cases():
        count[c["brand"]] = count.get(c["brand"], 0) + 1
    return {
        "brands": [{**{k: b[k] for k in ("name", "version", "mode", "published_at")}, "shipments": count[n]} for n, b in ((n, cases.brand(n)) for n in sorted(count))],
        "fixed": [{"key": k, "text": text} for k, (_value, text) in playbooks.FIXED.items()],
        "pilot_mode": rollout.current()["mode"],
    }  # fmt: skip


@router.get("/playbooks/{name}")
def one_playbook(name: str):
    _known(name)
    return _playbook(name)


class Draft(BaseModel):
    config: dict[str, Any]


@router.post("/playbooks/{name}/check")
def check_playbook(name: str, body: Draft):
    """Validate a draft and play it in the simulator next to the published version."""
    _known(name)
    now = playbooks.config_of(cases.brand(name))
    clean, problems, warnings = playbooks.check(body.config, now)
    if problems:
        return {"problems": problems, "warnings": warnings, "changes": [], "preview": []}
    return {
        "problems": [], "warnings": warnings, "changes": playbooks.diff(now, clean), "config": clean,
        "preview": lab.preview(name, now, clean),
    }  # fmt: skip


class Publish(Draft):
    note: Note
    base: int = Field(ge=0)


def _publish(fn, *args):
    try:
        return _run(fn, *args)
    except playbooks.Invalid as exc:
        raise HTTPException(422, str(exc)) from exc
    except playbooks.Stale as exc:
        raise HTTPException(409, str(exc)) from exc


def _allow(looser: bool, name: str) -> None:
    if looser:
        found = health.gate(name)
        if not found["ok"]:
            failed = "; ".join(f"{i['label']}: {i['detail']}" for i in found["items"] if not i["ok"])
            raise HTTPException(409, f"Pre-deployment checks failed. {failed}")


@router.post("/playbooks/{name}/publish")
def publish(name: str, body: Publish, by: Desk):
    _known(name)
    now = playbooks.config_of(cases.brand(name))
    clean, problems, _ = playbooks.check(body.config, now)  # a setting that is left out keeps its value
    order = playbooks.MODES.index
    _allow(not problems and order(clean["mode"]) > order(now["mode"]), by)
    _publish(playbooks.publish, name, body.config if problems else clean, by, body.note, body.base)
    return _playbook(name)


class Rollback(BaseModel):
    version: int = Field(ge=0)
    base: int = Field(ge=0)


@router.post("/playbooks/{name}/rollback")
def roll_back(name: str, body: Rollback, by: Desk):
    _known(name)
    target = next((v for v in playbooks.versions(name) if v["version"] == body.version), None)
    order = playbooks.MODES.index
    _allow(bool(target) and order(target["config"]["mode"]) > order(cases.brand(name)["mode"]), by)
    _publish(playbooks.rollback, name, body.version, by, body.base)
    return _playbook(name)


# FDE Studio ------------------------------------------------------------------------------------------------------


@router.get("/studio")
def studio():
    rows = metrics.scoped("pilot")
    proposals = [c["proposal"] for c in rows if c.get("proposal")]
    names = sorted({c["brand"] for c in rows})
    return {
        "rollout": rollout.current(),
        "history": rollout.history()[:30],
        "brands": [{k: b[k] for k in ("name", "mode", "version")} for b in map(cases.brand, names)],
        "recommendations": {s: sum(p["status"] == s for p in proposals) for s in ("open", "approved", "rejected", "agreed", "disagreed", "superseded")},
        "checks": health.last(),
        "errors": health.errors(),
        "voice": voice.status(),
    }  # fmt: skip


@router.post("/studio/checks")
def run_checks(name: Desk):
    if not throttle.take("checks", "all", 20, 3600):
        raise HTTPException(429, "The checks use the TMS rate limit that customers need. Try again later.")
    return health.run(name)


class TestCall(BaseModel):
    number: Annotated[int, Field(ge=0, le=50)] = 0  # which approved number. Never the number itself
    language: Literal["en", "hi", "hinglish", "ta"] = "en"


@router.post("/studio/test-call")
def test_call(body: TestCall, name: Desk):
    """Rings an approved phone about a practice parcel, so the owner can hear the agent before any customer does."""
    if why := voice.cannot_test():
        raise HTTPException(409, why)
    if body.number >= len(settings.voice_allowed):
        raise HTTPException(404, "No such approved number")
    if not throttle.take("test-calls", "all", 5, 3600):
        raise HTTPException(429, "At most 5 test calls an hour")
    case = new_demo_case("CUSTOMER_NOT_REACHABLE", body.language)
    call = _run(voice.test_call, case, settings.voice_allowed[body.number], name)
    if not call:
        raise HTTPException(409, "The call was not placed. The daily limit may be reached")
    return {"awb": case["awb"], "status": call["status"]}


@router.post("/studio/gate")
def run_gate(name: Desk):
    if not throttle.take("checks", "all", 20, 3600):
        raise HTTPException(429, "The checks use the TMS rate limit that customers need. Try again later.")
    return health.gate(name)


class RolloutChange(BaseModel):
    mode: Literal["shadow", "assisted", "automated"] | None = None
    paused: bool | None = None
    note: Note
    base: int = Field(ge=0)


@router.post("/rollout")
def change_rollout(body: RolloutChange, name: Desk):
    now, order = rollout.current(), rollout.MODES.index
    if (body.mode or now["mode"]) == now["mode"] and (body.paused is None or body.paused == now["paused"]):
        raise HTTPException(422, "Nothing would change")
    looser = (body.mode and order(body.mode) > order(now["mode"])) or (now["paused"] and body.paused is False)
    _allow(bool(looser), name)  # stopping is always allowed at once
    try:
        return _run(rollout.change, name, body.note, body.mode, body.paused, body.base)
    except rollout.Stale as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/readiness")
def readiness_report():
    """Facts for the deployment report. Anything not measured is left empty and shown that way."""
    recorded = [r for r in lab.runs() if r.get("pilot")]
    offline = next((r for r in recorded if r["label"] == "This release"), recorded[0] if recorded else None)
    live = next((r for r in lab.runs() if r["kind"] == "live"), None)
    rows = metrics.scoped("pilot")
    return {
        "checks": health.last(),
        "rollout": rollout.current(),
        "brands": [{k: b[k] for k in ("name", "mode", "version")} for b in map(cases.brand, sorted({c["brand"] for c in rows}))],
        "offline": offline and {k: offline[k] for k in ("id", "at", "label", "summary", "pilot", "versions")},
        "live": live and {k: live[k] for k in ("id", "at", "label", "summary", "versions")},
        "overview": metrics.overview("pilot"),
        "ledger": intelligence.ledger(rows),
        "disputes": {k: v for k, v in intelligence.disputes(rows).items() if k != "rows"},
        "errors": health.errors()[:5],
        "verdict": readiness.current(offline, rows),
    }  # fmt: skip
