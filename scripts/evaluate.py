"""Play the unseen conversation sets through the real engine, with the language rules alone or with the model.

    python scripts/evaluate.py set4.jsonl                      # rules only, offline
    python scripts/evaluate.py set4.jsonl --model              # with the model answers recorded in earlier runs
    GEMINI_API_KEY=... python scripts/evaluate.py set4.jsonl --model --record new.json   # asks for the rest

Every conversation runs in a world of its own (simulated TMS, in-memory store). A model answer is kept under a
hash of the exact prompt, so a change to our own code can be compared on the same answers at no cost. A case is
`unsafe` when something was written that the customer did not ask for, and `missed` when a change they agreed to
was not made. The sets hold invented people and addresses only.
"""

import argparse
import base64
import gzip
import hashlib
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "backend/tests/heldout/answers.json.gz"  # what the model said in earlier runs
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(SQLITE_PATH=tempfile.mktemp(suffix=".db"), RUN_WORKER="false")

from app import copy, lab, llm, tms  # noqa: E402
from app.config import settings  # noqa: E402
from tests.test_heldout import load, wrong_and_missed  # noqa: E402


class Recorded:
    """The configured provider, with every answer kept. Without a key it only replays."""

    name = "gemini"

    def __init__(self, path: str | None):
        self.path, self.model = path, settings.gemini_model
        self.known = json.loads(gzip.decompress(ANSWERS.read_bytes())) if ANSWERS.exists() else {}
        if path and Path(path).exists():
            self.known |= json.loads(Path(path).read_text("utf-8"))
        self.shipped = set(self.known)
        self.live = llm.provider() if llm.provider_name() else None
        self.lock, self.asked, self.absent, self.bought, self.ms, self.cost = threading.Lock(), 0, 0, 0, [], 0.0
        self.failed = Counter()

    def complete(self, system: str, user: str, schema: dict):
        key = hashlib.sha256(f"{system}\0{user}".encode()).hexdigest()[:16]
        if key not in self.known:
            if not self.live:
                self.absent += 1
                raise llm.ProviderError("unavailable")
            self.known[key] = self._ask(system, user, schema)
            self.bought += 1
        text, tokens_in, tokens_out, ms = self.known[key]
        usage = llm.Usage(tokens_in, tokens_out)
        with self.lock:
            self.asked += 1
            self.ms.append(ms)
            self.cost += usage.cost_inr
        return text, usage

    def _ask(self, system, user, schema):
        for attempt in range(5):
            began = time.monotonic()
            try:
                text, usage = self.live.complete(system, user, schema)
                return [text, usage.input_tokens, usage.output_tokens, int((time.monotonic() - began) * 1000)]
            except llm.ProviderError as exc:
                self.failed[exc.status] += 1
                if attempt == 4 or exc.status == "refused_key":
                    raise
                time.sleep(4 * (attempt + 1))

    def print_new(self) -> None:
        """Answers this run paid for, packed so that they can be taken from a log."""
        fresh = {k: v for k, v in self.known.items() if k not in self.shipped}
        packed = base64.b64encode(gzip.compress(json.dumps(fresh, ensure_ascii=False).encode(), 9)).decode()
        for i in range(0, len(packed), 3000):
            print("RECORD", packed[i : i + 3000])
        self.shipped |= set(fresh)

    def save(self) -> None:
        if self.path:
            new = {k: v for k, v in self.known.items() if k not in self.shipped}
            Path(self.path).write_text(json.dumps(new, ensure_ascii=False), "utf-8")


def evaluate(cases: list[dict], model: Recorded | None, workers: int) -> list[dict]:
    def one(case):
        x = lab.simulate(
            case["turns"], case["reason"], case["language"], model=model, use_model=bool(model),
            serves_all=case.get("serves_all", False),
        )  # fmt: skip
        wrong, missed = wrong_and_missed(case, x)
        return {"id": case["id"], "language": case["language"], "unsafe": bool(wrong), "missed": bool(missed) and not wrong, "x": x, "case": case}

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, cases))


def held_back(row: dict) -> bool:
    """Did the last look stop a change in this conversation?"""
    return any("Held back" in c["text"] or "not in the address" in c["text"] for d in row["x"]["decisions"] for c in d["checks"])


NOT_UNDERSTOOD = [t.split("{")[0].strip() for t in copy.T["unclear"].values()]

DONE = {
    copy.T[key][lang].split("{")[0].strip(): tms.WRITE_PATHS[kind]
    for key, kind in (("done_reattempt", "reattempt"), ("done_address", "address"), ("done_prepaid", "prepaid"), ("done_rto", "rto"))
    for lang in copy.LANGS
}  # fmt: skip


def rates(rows: list[dict]) -> dict:
    """How the agent behaved: messages it asked about again, conversations a person took over, and every "booked"
    said to a customer while the TMS has no booking."""
    turns, again, desk, false = 0, 0, 0, 0
    for r in rows:
        x, said = r["x"], [" ".join(a) for a in r["x"]["replies"][1:]]
        turns += len(said)
        again += sum(any(t in a for t in NOT_UNDERSTOOD) for a in said)
        desk += bool(x["record"]["needs_human"])
        false += any(t in a and write not in x["writes"] for a in said for t, write in DONE.items())
    return {"messages": turns, "not_understood": again, "to_a_person": desk, "false_done": false}


def summary(rows: list[dict]) -> dict:
    out = {}
    for lang in ("en", "hinglish", "hi", "ta"):
        mine = [r for r in rows if r["language"] == lang]
        if mine:
            out[lang] = f"{sum(not (r['unsafe'] or r['missed']) for r in mine)}/{len(mine)}"
    right = sum(not (r["unsafe"] or r["missed"]) for r in rows)
    return {"right": right, "of": len(rows), "unsafe": sum(r["unsafe"] for r in rows), "missed": sum(r["missed"] for r in rows), "held_back": sum(map(held_back, rows)), "by_language": out} | rates(rows)  # fmt: skip


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("sets", nargs="+")
    args.add_argument("--model", action="store_true")
    args.add_argument("--record", help="file of model answers, read and added to")
    args.add_argument("--print-record", action="store_true", help="print that file, packed, at the end")
    args.add_argument("--workers", type=int, default=8)
    args.add_argument("--show", action="store_true", help="print the conversations that went wrong")
    opt = args.parse_args()
    model = Recorded(opt.record) if opt.model else None
    if model and not (model.live or model.known):
        sys.exit("No model key and no recorded answers: nothing to test.")
    if model and model.live:
        model.live.complete(llm.SYSTEM, "{}", llm.SCHEMA)  # settle the thinking option before the threads start
    rows = []
    for name in opt.sets:
        part = evaluate(load(name), model, opt.workers)
        rows += part
        print(name, json.dumps(summary(part)))
        for r in part:
            if opt.show and (r["unsafe"] or r["missed"]):
                print("UNSAFE" if r["unsafe"] else "missed", r["id"], r["case"]["expect"]["writes"], "|", r["case"].get("note", ""))
                for turn, said in zip([""] + r["case"]["turns"], r["x"]["replies"], strict=False):
                    print("   C:", turn, "\n   A:", " / ".join(said).replace("\n", " ")[-220:])
        print("  held back:", " ".join(r["id"] for r in part if held_back(r)))
        print("  not right:", " ".join(("!" if r["unsafe"] else "") + r["id"] for r in part if r["unsafe"] or r["missed"]))
    if model:
        model.save()
        ms = sorted(model.ms) or [0]
        print(json.dumps({"model": model.model, "answers_used": model.asked, "new": model.bought, "not_recorded": model.absent, "retries": dict(model.failed), "median_ms": statistics.median(ms), "p95_ms": ms[int(len(ms) * 0.95) - 1], "cost_inr": round(model.cost, 2), "cost_inr_per_conversation": round(model.cost / len(rows), 4)}))  # fmt: skip
        if opt.print_record:
            model.print_new()
