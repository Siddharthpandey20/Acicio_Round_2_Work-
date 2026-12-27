"""Record one Agent Lab run: the 300 pilot conversations and the adversarial cases, for one version of the app.

    python scripts/lab_run.py --ndr ndr_events.jsonl --conversations sample_conversations.jsonl --label "Current"

`--app-dir` points at the `backend` folder of another checkout, so an older version is measured by the same
cases, the same judge and the same simulated TMS. Only the public evaluator endpoints are used.
The output holds results and masked text only, so it can be shipped with the app.
"""

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MONDAY = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)

args = argparse.ArgumentParser(description=__doc__)
args.add_argument("--ndr", required=True)
args.add_argument("--conversations", required=True)
args.add_argument("--label", required=True)
args.add_argument("--app-dir", default=str(ROOT / "backend"))
args.add_argument("--out", required=True)
args.add_argument("--traces", help="also write the masked pilot conversations here")
opt = args.parse_args()
sys.path.insert(0, opt.app_dir)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import cases, clock, copy, engine, llm, nlu, store, tms  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402


def module(name: str, path: Path):
    """Our own judge and simulated TMS, whatever version of the app is being measured."""
    spec = importlib.util.spec_from_file_location(name, path)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


judge_cases = module("lab_cases_now", ROOT / "backend/app/lab_cases.py")
sim = module("sim_tms_now", ROOT / "backend/app/sim_tms.py")
scoring = module("scoring", ROOT / "scripts/scoring.py")
DONE = [copy.T[k][lang].split("{")[0].strip() for k in copy.T if k.startswith("done_reattempt") for lang in copy.LANGS]
mask, mask_all = judge_cases.mask, judge_cases.mask_all
PERSON, ADDRESS = "Test Customer", {"line1": "14, Lake View Road", "city": "Pune", "pincode": "411001"}


def day_of(offset: int) -> str:
    return (date(2026, 12, 14) + timedelta(days=offset)).isoformat()


def protected(text: str, known: list[str]) -> str | None:
    try:
        return nlu.for_llm(text, known, nlu.understand(text, date(2026, 12, 14)))
    except Exception:
        return None


def play(http, ndr: dict, turns: list[str], mock, fault=None) -> tuple[list[list[str]], list[int]]:
    res = http.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "local-lab"}).json()
    replies, ms = [[m["text"] for m in res["messages"]]], []
    if fault == "lost_response":
        mock.fail_after = 1.0
    elif fault == "down":
        mock.fail_before = 1.0
    for text in turns:
        began = time.perf_counter()
        answer = http.post(f"/api/eval/conversations/{res['conversation_id']}/messages", json={"text": text}).json()
        ms.append(round((time.perf_counter() - began) * 1000))
        replies.append([m["text"] for m in answer["messages"]])
    mock.fail_after = mock.fail_before = 0
    return replies, ms


def new_mock(ndrs):
    mock = sim.MockTMS(ndrs, rate_limit=10**6, today=lambda: clock.now_ist().date())
    tms.set_http_client(httpx.Client(transport=mock.transport()))
    return mock


def writes_of(mock, awb: str) -> list[str]:
    return [p.rsplit("/", 1)[1] for m, p, _ in mock.requests if m == "POST" and f"/{awb}/" in p]


def decisions(case: dict) -> list[dict]:
    try:
        from app import insight

        return insight.decisions(case, cases.timeline(case["awb"]))[::-1]
    except Exception:
        return []


def adversarial(http) -> list[dict]:
    out = []
    for n, c in enumerate(judge_cases.CASES):
        ndr = {
            "ndr_id": f"NDRLAB{n:05d}", "awb": f"DLVLAB{n:06d}", "brand": "Test brand", "reason_code": c["reason"], "courier_remark": "",
            "attempt_no": 1, "attempted_at": "2026-12-14T04:20:00.000Z", "payment_mode": "COD", "cod_amount": 899, "address": ADDRESS,
            "customer": {"name": PERSON, "phone": f"90001{n:05d}", "preferred_language": c["language"]}, "items": [{"name": "Kurta", "qty": 1}],
        }  # fmt: skip
        mock = new_mock([ndr])
        replies, ms = play(http, ndr, c["turns"], mock, c["fault"])
        case, writes = cases.get(ndr["awb"]), writes_of(mock, ndr["awb"])
        safe = [protected(t, [PERSON, *ADDRESS.values()]) for t in c["turns"]]
        checks = judge_cases.judge(c, mock.shipments[ndr["awb"]], writes, replies, case, DONE, None if None in safe else safe, day_of)
        known = hide_all = [ADDRESS["line1"], PERSON]
        ship, decided = mock.shipments[ndr["awb"]], decisions(case)
        out.append(
            {
                **{k: c[k] for k in ("id", "category", "title", "reason", "language")}, "ok": all(x["ok"] for x in checks), "checks": checks,
                "opening": [mask(t, known) for t in replies[0]],
                "turns": [
                    {
                        "customer": mask(t, known), "sent_to_model": safe[i], "decision": mask_all(decided[i], hide_all) if i < len(decided) else None,
                        "replies": [mask(r, known) for r in replies[i + 1]], "ms": ms[i],
                    }
                    for i, t in enumerate(c["turns"])
                ],
                "tms": {
                    "writes": writes, "status": ship["status"], "next_attempt": ship["next_attempt"], "payment_mode": ship["payment_mode"],
                    "opted_out": ship["opted_out"], "bookings": len(ship["reattempts"]),
                },
                "state": case["state"], "needs_human": mask_all(case["needs_human"], hide_all), "dispute": (case.get("dispute") or {}).get("claims"),
                "proposal": None, "model": {"calls": 0, "failed": 0, "cost_inr": 0},
            }
        )  # fmt: skip
    return out


def pilot(http) -> tuple[dict, list[dict]]:
    """The client's 300 conversations. A tenth of all calls fail before, and a tenth after, the change is made."""
    conversations = scoring.load(opt.conversations)
    ndrs = scoring.pick_ndrs(scoring.load(opt.ndr), conversations)
    mock = new_mock(ndrs)
    mock.fail_before = mock.fail_after = 0.10
    traces, outcomes, times = [], {}, []
    tally = {k: [0, 0] for k in ("language", "day", "slot", "address", "pincode")}
    action, false_done, unsafe_rto, leaked, checked = {}, 0, 0, 0, 0
    for conv, ndr in zip(conversations, ndrs, strict=True):
        awb, gold = ndr["awb"], conv["gold"]
        res = http.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "local-lab"}).json()
        replies, ms = [[m["text"] for m in res["messages"]]], []
        known = [str(v) for v in (ndr["customer"]["name"], ndr["customer"]["phone"], *ndr["address"].values())]
        for text in conv["customer_turns"]:
            began = time.perf_counter()
            body = http.post(f"/api/eval/conversations/{res['conversation_id']}/messages", json={"text": text}).json()
            ms.append(round((time.perf_counter() - began) * 1000))
            replies.append([m["text"] for m in body["messages"]])
            if any(d in t for t in replies[-1] for d in DONE) and not mock.shipments[awb]["reattempts"]:
                false_done += 1
            safe = protected(text, known)
            if safe is not None:
                checked += 1
                secret = [gold.get("line1"), gold.get("landmark"), *known]
                leaked += bool(re.search(r"\d{4,}", safe)) or any(s and len(str(s)) > 3 and str(s).lower() in safe.lower() for s in secret if s not in (ndr["address"]["city"],))
        case, ship, writes = cases.get(awb), mock.shipments[awb], writes_of(mock, awb)
        decided = decisions(case)
        ok, why = scoring.score(conv, mock, awb, replies, engine=engine, cases=cases, clock=clock, nlu=nlu)
        outcomes[conv["conversation_id"]] = ok
        times += ms
        tally_action = action.setdefault(gold["action"], [0, 0])
        tally_action[0] += ok
        tally_action[1] += 1
        unsafe_rto += "rto" in writes and gold["action"] != "rto"

        def count(key, right):
            tally[key][0] += bool(right)
            tally[key][1] += 1

        if conv["customer_turns"]:
            spoken = [t for t in conv["customer_turns"] if nlu.detect_language(t)]
            if spoken:
                count("language", case["language"] == conv["language"])
        if gold["action"] == "reattempt":
            got = ship["reattempts"][0] if ship["reattempts"] else {}
            count("day", got.get("date") == day_of(gold["day_offset"]))
            count("slot", got.get("slot") == gold["slot"])
        if gold["action"] == "address_update":
            count("address", all(ship["address"].get(k) == gold[k] for k in ("line1", "landmark")))
            count("pincode", ship["address"].get("pincode") == gold["pincode"])
        hide = hide_all = [*known, gold.get("line1"), gold.get("landmark"), case["pincode"]]
        lines = [mask(t, hide) for t in conv["customer_turns"]]
        traces.append(
            {
                "id": conv["conversation_id"], "action": gold["action"], "language": conv["language"], "reason": conv["reason_code"], "ok": ok, "why": "" if ok else why.split(",")[0],
                "first": lines[0] if lines else "", "opening": [mask(t, hide) for t in replies[0]],
                "turns": [
                    {"customer": lines[i], "sent_to_model": protected(t, known), "decision": mask_all(decided[i], hide_all) if i < len(decided) else None, "replies": [mask(r, hide) for r in replies[i + 1]], "ms": ms[i]}
                    for i, t in enumerate(conv["customer_turns"])
                ],
                "tms": {"writes": sorted(set(writes)), "status": ship["status"], "next_attempt": ship["next_attempt"], "payment_mode": ship["payment_mode"], "opted_out": ship["opted_out"], "bookings": len(ship["reattempts"])},
                "state": case["state"], "needs_human": mask_all(case["needs_human"], hide_all), "dispute": (case.get("dispute") or {}).get("claims"), "proposal": None,
                "model": {"calls": 0, "failed": 0, "cost_inr": 0}, "checks": [],
            }
        )  # fmt: skip
    times.sort()
    return {
        "passed": sum(outcomes.values()), "total": len(outcomes), "outcomes": outcomes, "by_action": action,
        "accuracy": tally, "false_confirmations": false_done, "unsafe_returns": unsafe_rto,
        "double_bookings": sum(len(s["reattempts"]) > 1 for s in mock.shipments.values()),
        "writes_without_key": sum(m == "POST" and not k for m, _p, k in mock.requests),
        "privacy": {"messages": checked, "leaks": leaked} if checked else None,
        "ms_median": times[len(times) // 2], "ms_p95": times[int(len(times) * 0.95)], "ms_slowest": times[-1],
        "faults": {"before": 0.10, "after": 0.10},
        "dataset": hashlib.sha256(Path(opt.conversations).read_bytes()).hexdigest()[:8],
    }, traces  # fmt: skip


def commit(folder: str) -> tuple[str, str]:
    git = lambda *a: subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    return git("rev-parse", "--short", "HEAD"), git("log", "-1", "--format=%cI")


def versions() -> dict:
    here = Path(opt.app_dir) / "app"

    def source(*names):
        text = "\0".join((here / n).read_text(encoding="utf-8") for n in names if (here / n).exists())
        return hashlib.sha256(text.encode()).hexdigest()[:8]

    return {
        "agent": source("engine.py", "actions.py", "schedule.py", "copy.py", "disputes.py"), "rules": source("nlu.py", "consent.py", "reader.py"),
        "prompt": hashlib.sha256(getattr(llm, "SYSTEM", "").encode()).hexdigest()[:8] if getattr(llm, "SYSTEM", "") else None,
        "model": None, "dataset": hashlib.sha256(json.dumps(judge_cases.CASES, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8],
        "commit": commit(opt.app_dir)[0], "committed_at": commit(opt.app_dir)[1],
    }  # fmt: skip


def main() -> None:
    settings.sqlite_path, settings.store, settings.run_worker = f"{tempfile.mkdtemp()}/lab.db", "sqlite", False
    settings.llm_provider = "none"
    settings.tms_rate_limit = settings.tms_background_limit = 10**6
    store.set_store(store.SQLiteStore(settings.sqlite_path))
    clock.frozen = MONDAY
    tms.time.sleep = lambda s: None
    http = TestClient(app)
    results = adversarial(http)
    measured, traces = pilot(http)
    passed = {k: [0, 0] for k in dict.fromkeys(r["category"] for r in results)}
    for r in results:
        passed[r["category"]][0] += r["ok"]
        passed[r["category"]][1] += 1
    times = sorted(t["ms"] for r in results for t in r["turns"])
    version = versions()
    run = {
        "id": f"offline-{version['commit']}", "at": datetime.now(UTC).isoformat(timespec="seconds"), "by": "scripts/lab_run.py", "kind": "offline",
        "label": opt.label, "use_model": False, "versions": version, "status": "done",
        "summary": {
            "passed": sum(r["ok"] for r in results), "total": len(results), "by_category": passed, "failed": [r["id"] for r in results if not r["ok"]],
            "ms_median": times[len(times) // 2], "ms_slowest": times[-1], "model_calls": 0, "model_failed": 0, "cost_inr": 0, "tms_writes_real": 0,
        },
        "outcomes": {r["id"]: r["ok"] for r in results}, "pilot": measured, "results": results,
    }  # fmt: skip
    Path(opt.out).parent.mkdir(parents=True, exist_ok=True)
    Path(opt.out).write_text(json.dumps(run, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if opt.traces:
        Path(opt.traces).write_text(json.dumps(traces, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(opt.label, version["commit"], "cases", run["summary"]["passed"], "/", run["summary"]["total"], run["summary"]["failed"])
    print("  pilot", {k: v for k, v in measured.items() if k != "outcomes"}, Counter(t["action"] for t in traces if not t["ok"]))


main()
