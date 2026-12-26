"""Play the unseen conversation sets through the real engine, with the language rules alone or with the model.

    python scripts/evaluate.py set4.jsonl                      # rules only, offline
    GEMINI_API_KEY=... python scripts/evaluate.py set4.jsonl --model --record answers.json
    python scripts/evaluate.py set4.jsonl --model --record answers.json   # replays the recorded answers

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
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(SQLITE_PATH=tempfile.mktemp(suffix=".db"), RUN_WORKER="false")

from app import lab, llm  # noqa: E402
from app.config import settings  # noqa: E402
from tests.test_heldout import load, wrong_and_missed  # noqa: E402


class Recorded:
    """The configured provider, with every answer kept. Without a key it only replays."""

    name = "gemini"

    def __init__(self, path: str | None):
        self.path, self.model = path, settings.gemini_model
        self.known = json.loads(Path(path).read_text("utf-8")) if path and Path(path).exists() else {}
        self.live = llm.provider() if llm.provider_name() else None
        self.lock, self.asked, self.absent, self.ms, self.cost = threading.Lock(), 0, 0, [], 0.0
        self.failed = Counter()

    def complete(self, system: str, user: str, schema: dict):
        key = hashlib.sha256(f"{system}\0{user}".encode()).hexdigest()[:16]
        if key not in self.known:
            if not self.live:
                self.absent += 1
                raise llm.ProviderError("unavailable")
            self.known[key] = self._ask(system, user, schema)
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

    def save(self) -> None:
        if self.path:
            Path(self.path).write_text(json.dumps(self.known, ensure_ascii=False), "utf-8")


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


def summary(rows: list[dict]) -> dict:
    out = {}
    for lang in ("en", "hinglish", "hi", "ta"):
        mine = [r for r in rows if r["language"] == lang]
        if mine:
            out[lang] = f"{sum(not (r['unsafe'] or r['missed']) for r in mine)}/{len(mine)}"
    right = sum(not (r["unsafe"] or r["missed"]) for r in rows)
    return {"right": right, "of": len(rows), "unsafe": sum(r["unsafe"] for r in rows), "missed": sum(r["missed"] for r in rows), "by_language": out}  # fmt: skip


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
        print("  not right:", " ".join(("!" if r["unsafe"] else "") + r["id"] for r in part if r["unsafe"] or r["missed"]))
    if model:
        model.save()
        ms = sorted(model.ms) or [0]
        print(json.dumps({"model": model.model, "answers_used": model.asked, "not_recorded": model.absent, "retries": dict(model.failed), "median_ms": statistics.median(ms), "p95_ms": ms[int(len(ms) * 0.95) - 1], "cost_inr": round(model.cost, 2), "cost_inr_per_conversation": round(model.cost / len(rows), 4)}))  # fmt: skip
        if opt.print_record:
            packed = base64.b64encode(gzip.compress(json.dumps(model.known, ensure_ascii=False).encode(), 9)).decode()
            for i in range(0, len(packed), 3000):
                print("RECORD", packed[i : i + 3000])
