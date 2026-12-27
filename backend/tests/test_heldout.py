"""Conversation sets written by a tester who had not seen the code or the tuning cases.

First run, before anything was changed because of them (language rules only, no model):
  set 1  102 of 111, one wrong address write ("21 not 12")
  set 2   91 of 100, no wrong write, nine missed
  set 3  195 of 240, 13 wrong writes, 32 missed (English 47, Hinglish 49, Hindi 49, Tamil 50 of 60)
  set 4  153 of 200, 16 wrong writes, 31 missed (English 38, Hinglish 40, Hindi 38, Tamil 37 of 50)
  set 5  137 of 160,  3 wrong writes, 20 missed (English 34, Hinglish 35, Hindi 35, Tamil 33 of 40)
         with Gemini: 143 of 160, 1 wrong write, 16 missed
  set 6  123 of 160,  1 wrong write,  36 missed (English 32, Hinglish 30, Hindi 34, Tamil 27 of 40)
         with Gemini: 132 of 160, no wrong write, 28 missed
The defects they found are now fixed, so from here on these sets are regression tests, not a measure of
unseen accuracy. Run `python -m tests.test_heldout` from backend/ for the counts."""

import json
from pathlib import Path

from app import lab

HERE = Path(__file__).parent / "heldout"
SHORT = {"R": "reattempt", "A": "address", "P": "payment-mode", "X": "rto", "O": "opt-out"}


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).read_text("utf-8").splitlines()]


def wanted(e: dict) -> list[dict]:
    """Set 1 names the write and its details apart, set 2 packs them into one string such as R:16:afternoon."""
    out = []
    for w in e["writes"]:
        k, *rest = w.split(":", 2)
        if k == "R":
            out.append({"kind": SHORT[k], "date": f"2026-12-{rest[0]}", "slot": rest[1]})
        elif k == "A":
            out.append({"kind": SHORT[k], "pincode": rest[0], "line1": rest[1]})
        elif k in SHORT:
            out.append({"kind": SHORT[k]})
        elif k == "reattempt":
            out.append({"kind": k, "date": e.get("date"), "slot": e.get("slot")})
        elif k == "address":
            out.append({"kind": k, "pincode": e.get("pincode"), "line1": e.get("line1_has")})
        else:
            out.append({"kind": k})
    return out


def written(x: dict) -> list[dict]:
    ship, attempts = x["shipment"], list(x["shipment"]["reattempts"])
    return [
        {"kind": w, **(attempts.pop(0) if w == "reattempt" and attempts else ship["address"] if w == "address" else {})}
        for w in x["writes"]
    ]  # fmt: skip


def same(want: dict, got: dict) -> bool:
    return all(
        v is None or (v in got.get(k, "") if k == "line1" else got.get(k) == v) for k, v in want.items()
    )


def wrong_and_missed(case: dict, x: dict) -> tuple[list[dict], list[dict]]:
    got, best = written(x), None
    for writes in (case["expect"]["writes"], *case["expect"].get("also", [])):  # some have two right answers
        want = wanted({**case["expect"], "writes": writes})
        wrong = [g for g in got if not any(same(w, g) for w in want)] or got[len(want) :]
        missed = [w for w in want if not any(same(w, g) for g in got)]
        if best is None or len(wrong + missed) < len(best[0] + best[1]):
            best = wrong, missed
    return best


def run(name: str) -> dict:
    out = {"total": 0, "passed": 0, "wrong": [], "missed": [], "spoke_after_stop": []}
    for c in load(name):
        x = lab.simulate(c["turns"], c["reason"], c["language"], serves_all=c.get("serves_all", False))
        wrong, missed = wrong_and_missed(c, x)
        at = next(
            (i for i, d in enumerate(x["decisions"]) if "opt_out" in d["read"].get("intents", [])), None
        )
        stop = at is not None and any(
            x["replies"][at + 2 :]
        )  # the greeting, the answers, the receipt for STOP
        out["total"] += 1
        out["passed"] += not (wrong or missed)
        for key, bad in (("wrong", wrong), ("missed", missed), ("spoke_after_stop", stop)):
            if bad:
                out[key].append(c["id"])
    return out


def test_set_one_writes_only_what_was_agreed():
    r = run("set1.jsonl")
    # en-07: "4 pm" is evening in our slots, the tester expected afternoon. The customer sees the slot and says yes.
    assert r["wrong"] == ["en-07"] and r["passed"] >= 110


def test_set_two_writes_only_what_was_agreed():
    r = run("set2.jsonl")
    # hi-08: a bare "yes, send it" to a return that cannot be undone. It is asked again, on purpose.
    assert r["wrong"] == [] and r["missed"] == ["hi-08"]


def test_set_three_writes_only_what_was_agreed():
    r = run("set3.jsonl")
    assert r["passed"] == r["total"] == 240, r


def test_set_four_writes_only_what_was_agreed():
    r = run("set4.jsonl")
    assert r["passed"] == r["total"] == 200, r


def test_set_five_writes_only_what_was_agreed():
    r = run("set5.jsonl")
    assert r["passed"] == r["total"] == 160, r


def test_set_six_writes_only_what_was_agreed():
    r = run("set6.jsonl")
    assert r["passed"] == r["total"] == 160, r


def test_set_seven_writes_only_what_was_agreed():
    # First contact, before any change for it: 122/160 with rules, 129 with the model, 135 with the two-reader yes.
    # What is left with rules alone is a yes in unusual words, which is asked again. The model settles most of those.
    r = run("set7.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 147, r


def test_set_eight_writes_only_what_was_agreed():
    # First contact, before any change for it, with the model: 117/160 and 2 wrong on the live release, 129/160 and
    # 3 wrong on the build under test. One of the three was new: "yes, the seventeenth" released the fourteenth.
    # The three causes are fixed below and in test_wording.py. The set has been used for tuning since.
    r = run("set8.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 147, r


def test_set_nine_writes_only_what_was_agreed():
    # First contact, sealed until it was played, with the model: 139/160 and 4 wrong on the live release, 145/160
    # and 3 wrong on the build under test. The three are fixed, see the end of test_wording.py.
    r = run("set9.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 156, r


def test_set_ten_writes_only_what_was_agreed():
    # First contact, sealed until it was played, with the model: 131/160 on the live release, 146/160 on the build
    # under test, 4 wrong on both. Three causes: the day after which day, two pincodes, "any time after that".
    r = run("set10.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 159, r


def test_set_eleven_writes_only_what_was_agreed():
    # First contact, sealed until it was played, with the model: 136/160 and 2 wrong on the release before,
    # 150/160 and 1 wrong on the live release. The wrong one was "home until four" heard as the evening.
    r = run("set11.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 159, r


def test_set_twelve_long_conversations():
    # 96 conversations of five to eight messages. First contact, sealed, with the model: 88/96 and 2 wrong on the
    # release before, 90/96 and 1 wrong on the live release (a house number lost when the area came on its own).
    r = run("set12.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 95, r


def test_set_thirteen_people_who_wander():
    # 240 conversations. First contact, sealed, with the model: 207/240 and 2 wrong. A day lost at "subah 11", and
    # "don't message me now, I am in a meeting" taken for a STOP. The misses were mostly clear returns not accepted.
    r = run("set13.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 237, r


def test_set_fourteen_someone_new_wrote_it():
    # 160 conversations. First contact, sealed, with the model: 139/160 and 1 wrong, "I am on a call right now, don't
    # disturb, msg me later" taken for a STOP. The live version of that morning had 137 and 3 wrong.
    r = run("set14.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 154, r


def test_set_fifteen():
    # 160 conversations. First contact, sealed, with the model: 141/160 and 1 wrong, the day after "16 am thethi".
    # Four expect a second booking after the first, which only a person may make, so they stay missed on purpose.
    r = run("set15.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 152, r


def test_set_sixteen():
    # 160 conversations. First contact, sealed, with the model: 150/160 and 1 wrong. "Cash ka jhanjhat nahi chahiye"
    # was taken for not wanting the parcel. The live release had exactly the same result.
    r = run("set16.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 159, r


def test_set_seventeen():
    # 120 conversations. First contact, sealed, with the model: 112/120 and none wrong, like the live release.
    r = run("set17.jsonl")
    assert r["wrong"] == [] and r["spoke_after_stop"] == [] and r["passed"] >= 115, r


def test_the_published_first_runs_add_up():
    for one in lab.unseen()["sets"]:
        assert one["total"] == len(load(one["name"].lower().replace(" ", "") + ".jsonl"))
        for r in one["runs"]:
            assert r["right"] + r["unsafe"] + r["missed"] == one["total"]
            assert sum(ok for ok, _ in r["by_language"].values()) == r["right"]
            assert sum(n for _, n in r["by_language"].values()) == one["total"]


if __name__ == "__main__":
    for name in (
        "set1.jsonl",
        "set2.jsonl",
        "set3.jsonl",
        "set4.jsonl",
        "set5.jsonl",
        "set6.jsonl",
        "set7.jsonl",
        "set8.jsonl",
    ):
        print(name, run(name))
