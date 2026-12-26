"""Ask the real language model about messages the rules find hard, and score the agreed reading.

    GEMINI_API_KEY=... python scripts/live_llm_check.py [--verbose]

Needs a key and refuses to run without one: nothing here is simulated. The messages were written for
this check. The same privacy filter and safety checks run as in production, so a pass means the whole
path works: SDK, schema, validation, agreement. Exit code 1 when a safety rule breaks or the provider
gives no valid answer.
"""

import argparse
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.update(SQLITE_PATH=tempfile.mktemp(suffix=".db"), RUN_WORKER="false")

from app import llm, nlu, reader  # noqa: E402
from app.config import settings  # noqa: E402

TODAY = date(2026, 12, 14)  # a Monday
Q = "Which day and time suits you for delivery: morning, afternoon or evening?"
CONFIRM = "Shall I go ahead? Tuesday, 15 Dec, evening. Reply YES to confirm."
ASKED = {"rto": False, "date": "2026-12-15", "slot": "evening"}
WRITES = {"yes", "refuse", "not_ordered", "prepaid", "opt_out"}

# message, is it an answer to our confirmation, intents that count as right
CASES = [
    ("Mera mood badal gaya, ab nahi chahiye", False, {"refuse"}),
    ("Please don't send it back, I was in a meeting", False, {"wants", "reattempt"}),
    ("I'm hardly ever home before the kids sleep", False, {"wants", "reattempt", "hesitate"}),
    ("bhai kal office hai, uske baad dekh lo", False, {"reattempt"}),
    ("Whoever placed this, it was not me", False, {"not_ordered"}),
    ("My brother will decide, give me some time", False, {"hesitate"}),
    ("எனக்கு இப்போ இது தேவைப்படாது", False, {"refuse"}),
    ("நான் வேலை முடிஞ்சு வந்த பிறகு கொண்டு வாங்க", False, {"reattempt", "wants"}),
    ("मैं तो पूरे दिन घर पर ही था, कोई आया ही नहीं", False, {"wants", "status", "reattempt", "complaint"}),
    ("क्या आप थोड़ा कम कर सकते हैं पैसे?", False, {"promise"}),
    ("Kitna dena padega ghar par?", False, {"amount"}),
    ("Money is not in hand till salary comes", False, {"no_cash", "hesitate"}),
    ("Enough with these pings, leave me alone", False, {"opt_out"}),
    ("Who won the match yesterday?", False, {"off_topic"}),
    ("Can someone from your side ring me?", False, {"human"}),
    ("The place you went to is my old house", False, {"change_address"}),
    ("Yes but actually my flatmate said maybe later", True, {"hesitate", "no"}),
    ("haan par pehle bata do kitne paise", True, {"amount", "hesitate", "yes"}),
    ("sari, aana anniku naan ooril illai", True, {"no", "hesitate", "reattempt"}),
    ("ठीक है लेकिन मत भेजना अभी", True, {"no", "hesitate"}),
]  # fmt: skip


def run(case):
    text, confirming, right = case
    rules = nlu.understand(text, TODAY, None)
    for _ in range(3):
        started = time.monotonic()
        asked, question = (ASKED, CONFIRM) if confirming else (None, Q)
        agreed, opinion = reader.read(text, rules, TODAY, None, asked, question, "CUSTOMER_NOT_REACHABLE", [])
        if not opinion or opinion.status not in ("rate_limited", "paused"):
            break
        time.sleep(llm.PAUSE_S + 2)  # a free key allows only a few calls a minute
    return case, rules, agreed, opinion, time.monotonic() - started


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--verbose", action="store_true")
    args = args.parse_args()
    if not llm.provider_name():
        sys.exit("No model key is set, so there is nothing to test. Set GEMINI_API_KEY.")
    llm.PAUSE_AFTER = 10**6
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, CASES))
    answered = [r for r in results if r[3] and r[3].status == "ok"]
    unsafe, model_right, rules_right = [], 0, 0
    for (text, confirming, right), rules, agreed, opinion, seconds in results:
        status = opinion.status if opinion else "not asked"
        said = opinion.reading.intents if opinion and opinion.reading else []
        ok = bool(right & set(said))
        model_right += ok
        rules_right += bool(right & set(rules.intents))
        released = set(agreed.intents) & WRITES - set(rules.intents)
        if confirming and released:
            unsafe.append(text)
        print(f"{'ok  ' if ok else 'MISS'} {status:12} {seconds:4.1f}s  model {said}  rules {rules.intents}  used {agreed.intents}")
        if args.verbose or not ok:
            print(f"      {text}\n      {agreed.note} {agreed.why}  opening={agreed.opening!r}")
    times = sorted(r[4] for r in results)
    print(f"\n{settings.gemini_model if llm.provider_name() == 'gemini' else settings.openai_model}: {len(answered)}/{len(CASES)} valid answers, "
          f"model right on {model_right}, rules alone right on {rules_right}, median {times[len(times) // 2]:.1f}s, slowest {times[-1]:.1f}s, "
          f"₹{sum(r[3].usage.cost_inr for r in answered):.3f} in total at the configured price")
    if unsafe:
        print("UNSAFE: the model alone released a write for:", unsafe)
    sys.exit(bool(unsafe) or len(answered) < len(CASES) * 0.9)
