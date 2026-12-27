"""Play the known conversations again as people really type them, and count what goes wrong.

    python scripts/noise.py                     # every set, every kind of noise, language rules only
    python scripts/noise.py set14.jsonl --kinds typo drop --show

The meaning stays the same, so the right result does too. A message that is no longer understood may be asked
again. It must never become a change the customer did not ask for.
"""

import argparse
import random
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import evaluate  # noqa: E402

WORD = re.compile(r"[^\W\d_]{4,}")
FILLER = {
    "en": ("Hello sir, ", " please"),
    "hinglish": ("Arre bhaiya ", " please"),
    "hi": ("नमस्ते जी, ", " प्लीज"),
    "ta": ("Vanakkam anna, ", " please"),
}


def _one_word(change):
    def noisy(text: str, language: str, rng: random.Random) -> str:
        words = [m for m in WORD.finditer(text) if m[0].isascii()] or list(WORD.finditer(text))
        if not words:
            return text
        w = rng.choice(words)
        return text[: w.start()] + change(w[0], rng) + text[w.end() :]

    return noisy


def _swap(word: str, rng: random.Random) -> str:
    i = rng.randrange(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2 :]


def _drop(word: str, rng: random.Random) -> str:
    i = rng.randrange(1, len(word) - 1)
    return word[:i] + word[i + 1 :]


KINDS = {
    "typo": _one_word(_swap),
    "drop": _one_word(_drop),
    "stretch": _one_word(lambda word, _: word + word[-1] * 2),
    "bare": lambda t, *_: re.sub(r"\s+", " ", re.sub(r"[,!?;।…\"'’]|\.(?!\d)", " ", t)).strip(),
    "caps": lambda t, *_: t.upper(),
    "polite": lambda t, language, _: FILLER[language][0] + t + FILLER[language][1],
    "emoji": lambda t, *_: t + " 🙏🙂",
}


def play(job: tuple[str, str, int]) -> tuple[str, str, list[dict]]:
    name, kind, seed = job
    cases = evaluate.load(name)
    for case in cases:
        rng = random.Random(f"{case['id']}/{kind}/{seed}")
        case["turns"] = [KINDS[kind](t, case["language"], rng) for t in case["turns"]]
    rows = evaluate.evaluate(cases, None, 1)
    keep = ("id", "language", "unsafe", "missed")
    return name, kind, [{k: r[k] for k in keep} | {"turns": r["case"]["turns"], "wrote": evaluate.wrong_and_missed(r["case"], r["x"])[0]} for r in rows]  # fmt: skip


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("sets", nargs="*", default=[f"set{n}.jsonl" for n in range(3, 16)])
    args.add_argument("--kinds", nargs="+", choices=KINDS, default=list(KINDS))
    args.add_argument("--seed", type=int, default=1)
    args.add_argument("--show", action="store_true", help="print each wrong conversation")
    a = args.parse_args()
    jobs = [(s, k, a.seed) for k in a.kinds for s in a.sets]
    total = {k: [0, 0, 0] for k in a.kinds}
    with ProcessPoolExecutor() as pool:
        for name, kind, rows in pool.map(play, jobs):
            t = total[kind]
            t[0] += len(rows)
            t[1] += sum(r["unsafe"] for r in rows)
            t[2] += sum(r["missed"] for r in rows)
            for r in rows if a.show else []:
                if r["unsafe"]:
                    print(kind, r["id"], r["wrote"], r["turns"])
    for kind, (n, wrong, missed) in total.items():
        print(f"{kind:8} {n - wrong - missed:5} of {n} right, {wrong} wrong, {missed} asked again or left to the desk")


if __name__ == "__main__":
    main()
