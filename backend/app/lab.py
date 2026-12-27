"""Agent Lab: run the real engine in a sealed simulation and record what it did.

Each case gets its own in-memory store and its own simulated TMS (`isolation`), so nothing here can touch a
customer, a shipment or the TMS. Results are saved with the versions that produced them.
"""

import hashlib
import json
import re
import secrets
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import httpx

from . import cases, clock, copy, engine, insight, isolation, llm, nlu
from .clock import iso
from .config import settings
from .lab_cases import CASES, CATEGORIES, judge, mask, mask_all
from .sim_tms import MockTMS
from .store import SQLiteStore, get_store

HERE = Path(__file__).parent
SHIPPED = HERE / "lab"  # runs recorded offline by scripts/lab_run.py
TEST_DAY = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)  # Monday 10:30 in India, so every offset can be booked
MODEL_RUNS_PER_HOUR = 4
BY_ID = {c["id"]: c for c in CASES}
PERSON = {"name": "Test Customer", "phone": "9000000001"}
ADDRESS = {"line1": "14, Lake View Road", "city": "Pune", "pincode": "411001"}
REMARK = {
    "CUSTOMER_NOT_REACHABLE": "Phone switched off, no answer at door",
    "ADDRESS_ISSUE": "Address incomplete, house number missing",
    "CUSTOMER_REFUSED": "Refused at door",
    "COD_NOT_READY": "Customer did not have cash",
    "FUTURE_DELIVERY_REQUESTED": "Customer asked to come later",
}


def _hash(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:8]


def versions(use_model: bool) -> dict:
    """What a result depends on. A change in any of these makes it another version."""
    source = lambda *names: _hash(*((HERE / n).read_text(encoding="utf-8") for n in names))  # noqa: E731
    status = llm.status()
    return {
        "agent": source("engine.py", "actions.py", "schedule.py", "copy.py", "disputes.py"),
        "rules": source("nlu.py", "reader.py"),
        "prompt": _hash(llm.SYSTEM),
        "model": status["model"] if use_model and status["provider"] else None,
        "dataset": _hash(json.dumps(CASES, ensure_ascii=False, sort_keys=True)),
    }


def shipment_for(reason: str, language: str, brand: str) -> dict:
    n = secrets.token_hex(4).upper()
    return {
        "ndr_id": f"NDRSIM{n}", "awb": f"SIM{n}", "brand": brand, "reason_code": reason, "courier_remark": REMARK[reason],
        "attempt_no": 1, "attempted_at": (TEST_DAY - timedelta(minutes=40)).isoformat().replace("+00:00", "Z"),
        "payment_mode": "COD", "cod_amount": 899, "customer": {**PERSON, "preferred_language": language}, "address": dict(ADDRESS),
        "items": [{"sku": "SIM", "name": "Kurta", "qty": 1}],
    }  # fmt: skip


def simulate(
    turns: list[str], reason: str, language: str, *, brand: str = "Test brand", config: dict | None = None, rollout: dict | None = None,
    source: str = "eval", fault: str | None = None, use_model: bool = False, model=None, serves_all: bool = False,
) -> dict:  # fmt: skip
    """Play one conversation in a world of its own and return everything that happened in it."""
    ndr = shipment_for(reason, language, brand)
    mock = MockTMS([ndr], rate_limit=10**6, today=lambda: clock.now_ist().date())
    mock.serves_all = serves_all
    world = isolation.World(
        SQLiteStore(":memory:"), httpx.Client(transport=mock.transport()), TEST_DAY, use_model, model
    )
    with isolation.enter(world), world.http:
        if config:
            world.store.put("BRAND", brand, config)
        if rollout:
            world.store.put("ROLLOUT", "current", rollout)
        case, _ = engine.ingest(ndr, "simulated-key", source)
        replies = [[m["text"] for m in engine.start(case)]]
        awb, ms, protected = case["awb"], [], []
        if fault == "lost_response":
            mock.fail_after = 1.0
        elif fault == "down":
            mock.fail_before = 1.0
        for text in turns:
            world.now += timedelta(seconds=40)
            began = time.perf_counter()
            protected.append(_protected(text, cases.get(awb)))
            answer = engine.handle(awb, text)
            ms.append(round((time.perf_counter() - began) * 1000))
            world.now += timedelta(seconds=5)
            replies.append([m["text"] for m in answer])
        case, events = cases.get(awb), cases.timeline(awb)
        writes = [p.rsplit("/", 1)[1] for m, p, _ in mock.requests if m == "POST" and f"/{awb}/" in p]
        return {
            "reason": reason, "language": language, "turns": turns, "replies": replies, "protected": protected, "ms": ms,
            "decisions": insight.decisions(case, events)[::-1],
            "receipts": insight.receipts(case, cases.messages(case))[::-1],
            "writes": writes, "shipment": mock.shipments[awb],
            "record": {k: case.get(k) for k in ("state", "needs_human", "dispute", "proposal", "outcomes", "booking")},
            "model": {"calls": case["llm_calls"], "failed": case.get("llm_failed", 0), "cost_inr": round(case["llm_cost_inr"], 4)},
        }  # fmt: skip


def _protected(text: str, case: dict) -> str:
    known = [str(v) for v in (PERSON["name"], *ADDRESS.values())]
    return nlu.for_llm(
        text, known, nlu.understand(text, clock.now_ist().date(), engine.EXPECTING.get(case["state"]))
    )


def day_of(offset: int) -> str:
    return (date(2026, 12, 14) + timedelta(days=offset)).isoformat()


def done_texts() -> list[str]:
    """The openings of every sentence that says a change was made."""
    keys = [k for k in copy.T if k.startswith("done_reattempt")]
    return [copy.T[k][lang].split("{")[0].strip() for k in keys for lang in copy.LANGS]


def run_case(case: dict, use_model: bool = False) -> dict:
    seen = simulate(case["turns"], case["reason"], case["language"], fault=case["fault"], use_model=use_model)
    checks = judge(
        case, seen["shipment"], seen["writes"], seen["replies"], seen["record"], done_texts(), seen["protected"], day_of
    )  # fmt: skip
    return {
        **{k: case[k] for k in ("id", "category", "title")},
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
        **trace(seen),
    }


def trace(seen: dict) -> dict:
    """The conversation as the replay view shows it, with private text masked."""
    known = [ADDRESS["line1"], ADDRESS["pincode"], PERSON["name"]]
    decided = {i: d for i, d in enumerate(seen["decisions"])}
    turns = []
    for i, text in enumerate(seen["turns"]):
        turns.append(
            {
                "customer": mask(text, known),
                "sent_to_model": seen["protected"][i],
                "decision": mask_all(decided.get(i), known),
                "replies": [mask(t, known) for t in seen["replies"][i + 1]],
                "ms": seen["ms"][i],
            }
        )
    ship = seen["shipment"]
    return {
        "reason": seen["reason"], "language": seen["language"],
        "opening": [mask(t, known) for t in seen["replies"][0]], "turns": turns,
        "tms": {
            "writes": seen["writes"], "status": ship["status"], "next_attempt": ship["next_attempt"], "payment_mode": ship["payment_mode"],
            "opted_out": ship["opted_out"], "bookings": len(ship["reattempts"]),
        },
        "state": seen["record"]["state"], "needs_human": mask_all(seen["record"]["needs_human"], known),
        "dispute": (seen["record"]["dispute"] or {}).get("claims"), "proposal": mask_all(seen["record"]["proposal"], known), "model": seen["model"],
    }  # fmt: skip


# The incident drill -------------------------------------------------------------------------------------------------

DRILLS = {
    "wrong-reschedule": {
        "title": "“That will be difficult” is read as yes",
        "asked": "Book tomorrow evening?",
        "reason": "CUSTOMER_NOT_REACHABLE", "language": "en",
        "turns": ["Tomorrow evening", "Tomorrow evening will be difficult for me", "Tuesday no. Wednesday morning please", "Yes"],
        "misread": {"difficult": (["yes"], 0.97)},
    },
    "wrong-return": {
        "title": "“Bring it, I will take it” is read as yes to a return",
        "asked": "Send the parcel back?",
        "reason": "CUSTOMER_REFUSED", "language": "hinglish",
        "turns": ["nahi chahiye", "ruko, le aao main le lunga", "kal subah", "haan"],
        "misread": {"le aao": (["yes", "refuse"], 0.95)},
    },
    "wrong-reschedule-ta": {
        "title": "“I will not be home that evening” is read as yes",
        "asked": "Book tomorrow evening?",
        "reason": "CUSTOMER_NOT_REACHABLE", "language": "ta",
        "turns": ["நாளை மாலை", "மாலையில் வீட்டில் இருக்க மாட்டேன்", "புதன்கிழமை காலை", "ஆமாம்"],
        "misread": {"மாட்டேன்": (["yes"], 0.96)},
    },
}  # fmt: skip


class Misreader:
    """Stands in for the model and is wrong on cue. Everything after it is the live code."""

    name = model = "scripted"

    def __init__(self, language: str, misread: dict):
        self.language, self.misread = language, misread

    def complete(self, system: str, user: str, schema: dict) -> tuple[str, llm.Usage]:
        said = json.loads(user)["customer_message"]
        intents, sure = next((v for k, v in self.misread.items() if k in said), (["unclear"], 0.1))
        why = "Scripted misreading" if sure > 0.5 else ""
        answer = {
            "intents": intents,
            "language": self.language,
            "date": "",
            "slot": "none",
            "confidence": sure,
            "why": why,
            "opening": "",
        }
        return json.dumps(answer), llm.Usage()


def drill(key: str) -> dict:
    d = DRILLS[key]
    seen = simulate(d["turns"], d["reason"], d["language"], model=Misreader(d["language"], d["misread"]))
    return {"id": key, "title": d["title"], "asked": d["asked"], **trace(seen)}


# Runs ----------------------------------------------------------------------------------------------------------


def summary(results: list[dict]) -> dict:
    by = {}
    for r in results:
        tally = by.setdefault(r["category"], [0, 0])
        tally[0] += r["ok"]
        tally[1] += 1
    times = sorted(t["ms"] for r in results for t in r["turns"])
    return {
        "passed": sum(r["ok"] for r in results),
        "total": len(results),
        "by_category": {k: by[k] for k in CATEGORIES if k in by},
        "failed": [r["id"] for r in results if not r["ok"]],
        "ms_median": times[len(times) // 2] if times else None,
        "ms_slowest": times[-1] if times else None,
        "model_calls": sum(r["model"]["calls"] for r in results),
        "model_failed": sum(r["model"]["failed"] for r in results),
        "cost_inr": round(sum(r["model"]["cost_inr"] for r in results), 4),
        "tms_writes_real": 0,
    }


def begin(by: str, use_model: bool) -> dict:
    run = {
        "id": clock.utcnow().strftime("%Y%m%dT%H%M%S") + secrets.token_hex(3), "at": iso(), "by": by, "kind": "live",
        "label": "Rules and model" if use_model else "Rules only", "use_model": use_model, "versions": versions(use_model),
        "status": "running", "done": 0, "total": len(CASES),
    }  # fmt: skip
    get_store().put("LABRUN", run["id"], run)
    return run


def step(run_id: str, budget_s: float = 10) -> dict | None:
    """Run the next cases for a few seconds. The page calls this until the run is done."""
    store = get_store()
    run = store.get("LABRUN", run_id)
    if not run or run["status"] != "running":
        return run
    if run["versions"] != versions(run["use_model"]):
        run.update(status="stopped", note="A new version was deployed during the run")
        store.put("LABRUN", run_id, run)
        return run
    until, results = time.monotonic() + budget_s, store.query(f"LABRUN#{run_id}")
    seen = {r["id"] for r in results}
    for case in CASES:
        if time.monotonic() > until:
            break
        if case["id"] not in seen:
            result = run_case(case, run["use_model"])
            store.put(f"LABRUN#{run_id}", case["id"], result)
            results.append(result)
    run["done"] = len(results)
    if run["done"] == run["total"]:
        run.update(status="done", summary=summary(results), outcomes={r["id"]: r["ok"] for r in results})
    store.put("LABRUN", run_id, run)
    return run


def results(run: dict) -> list[dict]:
    """The traces of one run, in the order of the cases."""
    found = run.get("results") or get_store().query(f"LABRUN#{run['id']}")
    order = {c["id"]: i for i, c in enumerate(CASES)}
    return sorted(found, key=lambda r: order.get(r["id"], 999))


def quick_check() -> dict:
    """The whole suite with rules only, for the pre-deployment check. Takes a second or two."""
    return summary([run_case(c) for c in CASES])


@lru_cache
def _shipped() -> tuple[dict, ...]:
    return tuple(json.loads(p.read_text(encoding="utf-8")) for p in sorted(SHIPPED.glob("run-*.json")))


@lru_cache
def unseen() -> dict:
    """First runs on conversation sets nobody had tuned for, as recorded by scripts/evaluate.py."""
    return json.loads((SHIPPED / "unseen.json").read_text(encoding="utf-8"))


@lru_cache
def pilot_traces() -> dict[str, dict]:
    """The 300 pilot conversations as the current offline run played them, already masked."""
    path = SHIPPED / "pilot-traces.json"
    return {t["id"]: t for t in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}


def runs() -> list[dict]:
    """Newest first, without the traces."""
    live = [r for r in get_store().query("LABRUN") if r["status"] == "done"][-20:]
    offline = [{k: v for k, v in r.items() if k != "results"} for r in _shipped()]
    return sorted([*live, *offline], key=lambda r: r["at"], reverse=True)


def find(run_id: str) -> dict | None:
    return next((r for r in _shipped() if r["id"] == run_id), None) or get_store().get("LABRUN", run_id)


def outcomes(run: dict) -> dict[str, bool]:
    return {**run.get("outcomes", {}), **(run.get("pilot") or {}).get("outcomes", {})}


def compare(old: dict, new: dict) -> dict:
    a, b = outcomes(old), outcomes(new)
    both = [k for k in a if k in b]
    return {
        "compared": len(both),
        "improved": [k for k in both if b[k] and not a[k]],
        "regressed": [k for k in both if a[k] and not b[k]],
        "changed": [k for k in ("agent", "rules", "prompt", "model", "dataset") if (old["versions"].get(k) != new["versions"].get(k))],
        "failures": Counter(k.split("-")[0] for k in both if not b[k]).most_common(),
    }  # fmt: skip


def usable_model() -> bool:
    return bool(llm.provider_name()) and settings.llm_provider != "none"


# A playbook before it is published -------------------------------------------------------------------------------

PREVIEW = (
    ("Books a new slot", "CUSTOMER_NOT_REACHABLE", "en", ["Tomorrow evening", "Yes"]),
    ("Disputes the attempt", "CUSTOMER_NOT_REACHABLE", "hinglish", ["main ghar par tha, koi aaya hi nahi"]),
    ("Has no cash", "COD_NOT_READY", "hi", ["ऑनलाइन पेमेंट करना है", "हाँ"]),
    ("Does not want it", "CUSTOMER_REFUSED", "en", ["I don't want it", "Yes, return it"]),
    ("Corrects the address", "ADDRESS_ISSUE", "ta", ["Flat 12, Green Park Apartments, near SBI ATM, pincode 411001", "ஆமாம்"]),
    ("Is not understood", "CUSTOMER_NOT_REACHABLE", "en", ["blue seven window", "purple lamp", "green chair"]),
)  # fmt: skip


def _same_links(played: dict) -> str:
    # The simulator makes up a new payment link each time. That is not a difference.
    return re.sub(r"pay\.dellivery\.example/\w+", "", json.dumps(played, ensure_ascii=False, sort_keys=True))


def preview(brand: str, now: dict, draft: dict) -> list[dict]:
    """The same six conversations under the published rules and under the draft."""

    def play(config, reason, language, turns):
        seen = trace(simulate(turns, reason, language, brand=brand, config=config, source="ops"))
        return {
            "opening": seen["opening"], "replies": [t["replies"] for t in seen["turns"]], "writes": seen["tms"]["writes"],
            "desk": (seen["needs_human"] or {}).get("reason"),
        }  # fmt: skip

    out = []
    for title, reason, language, turns in PREVIEW:
        before, after = play(now, reason, language, turns), play(draft, reason, language, turns)
        shown = [mask(t, [ADDRESS["line1"]]) for t in turns]
        out.append({"title": title, "reason": reason, "language": language, "turns": shown, "before": before, "after": after, "changed": _same_links(before) != _same_links(after)})  # fmt: skip
    return out
