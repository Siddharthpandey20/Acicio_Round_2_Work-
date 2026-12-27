"""The verdict of the readiness report follows from recorded facts. Without a fact a gate is not met."""

import copy

from app import cases, engine, lab, readiness, rollout
from tests.conftest import NDRS

PASSED = {
    "versions": lab.versions(False),
    "summary": {"passed": 79, "total": 79},
    "pilot": {
        "passed": 300,
        "total": 300,
        "false_confirmations": 0,
        "unsafe_returns": 0,
        "double_bookings": 0,
    },
}
READ = {"error": None, "last_full_pass_at": "2026-12-14T05:00:00+00:00"}
CHECKS = {"live": True, "checks": [{"key": "writes", "label": "Shipment changes", "status": "ok"}]}


def row(source="ops", status="agreed", kinds=("reattempt",), tms_status=None) -> dict:
    return {"source": source, "proposal": {"status": status, "kinds": list(kinds)}, "booking": {"date": "2026-12-15"}, "tms_status": tms_status}  # fmt: skip


def proven(source="ops") -> list[dict]:
    return [row(source, tms_status="delivered"), *(row(source) for _ in range(49))]


def new_words(wrong: int) -> dict:
    """The newest set went well. The two before it count as much, older ones do not."""
    sets = [{"total": 160, "runs": [{"unsafe": 9}, {"unsafe": n}]} for n in (0, wrong, 1, 50)]
    return {"sets": sets}


def missing(offline=PASSED, checks=CHECKS, rows=None, sync=READ, unseen=new_words(1)) -> tuple:  # noqa: B008
    found = readiness.verdict(offline, checks, proven() if rows is None else rows, sync, unseen)
    return found["ready_for"], found["missing"]["shadow"] + found["missing"]["alone"]


def test_every_fact_is_needed_to_run_alone():
    assert missing() == ("alone", [])
    assert missing(checks=None) == ("shadow", ["integration not checked"])
    assert missing(checks={**CHECKS, "live": False})[1] == ["integration not checked on the real TMS"]
    bad = {"live": True, "checks": [{"key": "schema", "label": "Field coverage", "status": "warn"}]}
    assert missing(checks=bad)[1] == ["integration has open problems"]
    assert missing(rows=[row() for _ in range(50)])[1] == ["no delivery result"]
    assert missing(rows=proven()[:49])[1] == ["too little desk agreement in shadow"]


def test_one_wrong_return_or_low_agreement_blocks_it():
    many = [*proven(), *proven()]
    assert missing(rows=[*many, row(status="disagreed")])[0] == "alone"
    assert missing(rows=[*many, row(status="disagreed", kinds=("rto",))])[0] == "shadow"
    assert missing(rows=[*many, *(row(status="disagreed") for _ in range(6))])[0] == "shadow"


def test_wrong_changes_on_new_wording_block_it():
    assert missing(unseen=new_words(3))[0] == "alone"
    assert missing(unseen=new_words(4)) == ("shadow", ["too many wrong changes on new wording"])


def test_demo_replies_prove_nothing():
    assert missing(rows=proven("replay")) == (
        "shadow",
        ["no desk agreement from shadow", "no delivery result"],
    )


def test_a_failed_or_missing_test_or_feed_blocks_shadow():
    assert missing(offline=None)[0] is None
    one_wrong = copy.deepcopy(PASSED)
    one_wrong["pilot"].update(unsafe_returns=1, passed=299)
    assert missing(offline=one_wrong) == (
        None,
        ["1 of 300 pilot conversations fail", "wrong changes in the tests"],
    )
    assert missing(sync={"error": "The TMS refused our key", "last_full_pass_at": None})[0] is None


def test_a_result_of_another_version_says_so():
    old = {**PASSED, "versions": {**PASSED["versions"], "rules": "0"}}
    text = {g["key"]: g["detail"] for g in readiness.verdict(old, CHECKS, proven(), READ)["gates"]}
    assert "earlier version" in text["pilot"]
    text = {g["key"]: g["detail"] for g in readiness.verdict(PASSED, CHECKS, proven(), READ)["gates"]}
    assert "earlier version" not in text["pilot"]


def test_the_report_counts_what_the_desk_really_judged(http, mock):
    rollout.change("Karan", "test", "shadow")
    case, _ = engine.ingest(NDRS[0], "ops-key", "ops")
    engine.start(case)
    engine.handle(case["awb"], "Tomorrow evening")
    engine.handle(case["awb"], "Yes")
    http.post(f"/api/ops/shipments/{case['awb']}/proposal", json={"id": cases.get(case["awb"])["proposal"]["id"], "verdict": "agree"})  # fmt: skip
    found = http.get("/api/ops/readiness").json()["verdict"]
    detail = {g["key"]: g["detail"] for g in found["gates"]}
    assert detail["agreement"] == "1 of 1 recommendations agreed"
    assert found["ready_for"] is None and "the feed is not fully read" in found["missing"]["shadow"]


def test_the_wrong_change_gate_says_how_sure_it_is():
    gate = readiness._new_words(new_words(1))
    assert gate["ok"] and "2 of 480" in gate["detail"] and "could be up to 1.5%" in gate["detail"]
