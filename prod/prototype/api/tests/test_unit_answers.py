"""Unit tests: the rule that turns a requirement's checks into one answer, and the content hash."""

import pytest

from nawat.drafts import content_hash, summarize

REQS = [{"id": "R1", "text": "Detect missing helmets", "mandatory": True}]
CANDIDATES = ["P1", "P2"]


def row(label, pid="P1", comp="c1", status="ok", quote="q", p_yes=0.9, req="R1"):
    return {
        "row_key": f"{req}|{pid}.{comp}",
        "requirement_id": req,
        "status": status,
        "label": label if status == "ok" else None,
        "profile_id": pid,
        "profile_title": pid,
        "component_id": comp,
        "component": comp,
        "component_kind": "model",
        "quote_text": quote,
        "changed_label": None,
        "p_yes": p_yes,
        "evidence_quote_id": None,
        "change_reason": None,
    }


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        (["no_bearing", "adaptable", "reusable"], "reuse"),  # the strongest label wins
        (["no_bearing", "adaptable", "unknown"], "adapt"),
        (["unknown", "conflict"], "conflict"),  # a conflict outranks unclear
        (["no_bearing", "unknown"], "unclear"),
        (["no_bearing", "no_bearing"], "gap"),
    ],
)
def test_strongest_label_decides_the_answer(labels, expected):
    rows = [row(lab, comp=f"c{n}") for n, lab in enumerate(labels)]
    assert summarize(REQS, rows, {}, CANDIDATES)[0]["model_verdict"] == expected


def test_gap_with_a_failed_check_becomes_unclear():
    rows = [row("no_bearing"), row(None, comp="c2", status="failed")]
    answer = summarize(REQS, rows, {}, CANDIDATES)[0]
    assert answer["model_verdict"] == "unclear"
    assert answer["failed"] == 1 and answer["checks"] == 2


def test_all_checks_failed_is_unclear_never_gap():
    rows = [row(None, status="failed"), row(None, comp="c2", status="failed")]
    assert summarize(REQS, rows, {}, CANDIDATES)[0]["model_verdict"] == "unclear"


def test_requirement_with_no_checks_is_gap():
    assert summarize(REQS, [], {}, CANDIDATES)[0]["model_verdict"] == "gap"


def test_analyst_change_overrides_but_model_answer_is_kept():
    rows = [row("reusable")]
    change = {"verdict": "gap", "reason": "owner says it was switched off"}
    answer = summarize(REQS, rows, {"R1": change}, CANDIDATES)[0]
    assert answer["verdict"] == "gap" and answer["model_verdict"] == "reuse" and answer["change"] == change


def test_best_match_prefers_a_quote_then_candidate_rank():
    rows = [row("reusable", pid="P2", comp="a"), row("reusable", pid="P1", comp="b", quote=None), row("reusable", pid="P1", comp="c")]
    answer = summarize(REQS, rows, {}, CANDIDATES)[0]
    assert answer["best"]["component_id"] == "c"  # has a quote and P1 ranks above P2
    assert [o["profile_id"] for o in answer["others"]] == ["P2"]


def test_no_bearing_rows_are_not_listed_as_matches():
    answer = summarize(REQS, [row("no_bearing")], {}, CANDIDATES)[0]
    assert answer["best"] is None and answer["others"] == []


def test_rows_of_other_requirements_are_ignored():
    rows = [row("reusable", req="R2")]
    assert summarize(REQS, rows, {}, CANDIDATES)[0]["checks"] == 0


def test_content_hash_ignores_row_order_but_sees_every_change():
    a, b = row("reusable"), row("no_bearing", comp="c2")
    assert content_hash([a, b]) == content_hash([b, a])
    changed = dict(b, label="adaptable")
    assert content_hash([a, b]) != content_hash([a, changed])
    assert content_hash([a, b]) != content_hash([a, b], {"R1": {"verdict": "gap", "reason": "x"}})
