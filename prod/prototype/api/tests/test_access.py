"""Least privilege and data-level authorisation (proposal Section 9; Initial Implementation feedback
points 1 and 2). Real PostgreSQL, replay mode. Users: the central team (coverage = all companies),
an analyst and a reviewer of Company Dune, and an analyst of Company Allegheny Health. P24 (Allegheny Health),
P22 and P23 are restricted profiles; all others are shared."""

import pytest
from helpers import drain_queue, login, make_assessment, start_assessment

from nawat import access, worker
from nawat import backends as be
from nawat.db import pool

CENTRAL, DUNE, DUNE_REV, ALLEGHENY = (
    "analyst@nawat.test",
    "analyst.dune@nawat.test",
    "reviewer.dune@nawat.test",
    "analyst.allegheny@nawat.test",
)
RESTRICTED = {"P22", "P23", "P24"}


@pytest.fixture(autouse=True)
def empty_queue():
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'cancelled' WHERE status IN ('queued', 'running')")


def ids(client):
    return {p["id"] for p in client.get("/v1/profiles").json()}


def set_coverage(email, coverage):
    with pool().connection() as c:
        c.execute("UPDATE app_user SET coverage = %s WHERE email = %s", (coverage, email))


def statuses(aid):
    with pool().connection() as c:
        return c.execute(
            """SELECT p.payload->>'profile_id' AS pid, r.status, r.label, r.failure FROM row_result r
               JOIN row_plan p USING (assessment_id, row_key) WHERE r.assessment_id = %s""",
            (aid,),
        ).fetchall()


# --- point 1: company-level filtering of capability records ---


def test_profile_list_is_filtered_by_coverage(app):
    assert len(ids(login(app, CENTRAL))) == 31  # the central team sees the whole portfolio
    assert ids(login(app, DUNE)) == set(access.labels()) - RESTRICTED
    assert ids(login(app, ALLEGHENY)) == set(access.labels()) - {"P22", "P23"}  # its own restricted profile too


def test_shortlist_never_offers_a_restricted_system(app):
    *_, r = start_assessment(login(app, DUNE))
    with pool().connection() as c:
        aid = r.json()["assessment_id"]
        cands = {x["profile_id"] for x in c.execute("SELECT profile_id FROM assessment_candidate WHERE assessment_id = %s", (aid,))}
    assert cands and not cands & RESTRICTED


def test_starting_a_check_on_a_restricted_system_is_refused(app):
    _, vid, _, r = start_assessment(login(app, DUNE), profiles=["P2", "P24"])
    assert r.status_code == 403 and "P24" in r.json()["detail"]
    with pool().connection() as c:
        assert c.execute("SELECT count(*) AS n FROM assessment WHERE iv_id = %s", (vid,)).fetchone()["n"] == 0


def test_worker_checks_before_the_model_is_called(app, monkeypatch):
    """Access is withdrawn after the check was queued: the restricted rows never reach the model."""
    *_, aid = make_assessment(login(app, ALLEGHENY), profiles=["P24", "P2"])
    seen = []
    real = be.run_step1
    monkeypatch.setattr(be, "run_step1", lambda row, *a: seen.append(row["profile_id"]) or real(row, *a))
    set_coverage(ALLEGHENY, ["Dune"])
    try:
        drain_queue()
    finally:
        set_coverage(ALLEGHENY, ["Allegheny Health"])
    assert "P24" not in seen and "P2" in seen
    rows = statuses(aid)
    assert all(r["status"] == "failed" and r["failure"].startswith("not permitted: P24") for r in rows if r["pid"] == "P24")
    assert all(r["status"] == "ok" for r in rows if r["pid"] == "P2")


def test_worker_checks_again_before_the_result_is_ready(app):
    *_, aid = make_assessment(login(app, ALLEGHENY), profiles=["P24", "P2"])
    drain_queue()
    assert all(r["status"] == "ok" for r in statuses(aid))
    set_coverage(ALLEGHENY, ["Dune"])  # withdrawn between the model answer and saving the result
    try:
        with pool().connection() as c, c.transaction():
            assert worker.recheck_access(c, aid) > 0
    finally:
        set_coverage(ALLEGHENY, ["Allegheny Health"])
    for r in statuses(aid):
        assert (r["status"], r["label"] is None) == (("failed", True) if r["pid"] == "P24" else ("ok", False))


# --- point 2: data-level authorisation of initiatives and assessments ---


def test_scoped_users_see_only_their_companies_work(app):
    central, dune = login(app, CENTRAL), login(app, DUNE)
    iid, _, _, aid = make_assessment(central, profiles=["P2"])  # group-level initiative
    assert dune.get(f"/v1/initiatives/{iid}").status_code == 404
    assert dune.get(f"/v1/assessments/{aid}").status_code == 404
    assert aid not in {a["assessment_id"] for a in dune.get("/v1/assessments").json()}
    assert iid not in {i["initiative_id"] for i in dune.get("/v1/initiatives").json()}
    assert dune.post(f"/v1/assessments/{aid}/replay").status_code == 404
    # the Dune analyst's own work is visible to the Dune reviewer and the central team, not to Allegheny Health
    diid, *_, daid = make_assessment(dune, profiles=["P2"])
    assert login(app, DUNE_REV).get(f"/v1/assessments/{daid}").status_code == 200
    assert central.get(f"/v1/initiatives/{diid}").json()["company"] == "Dune"
    assert login(app, ALLEGHENY).get(f"/v1/assessments/{daid}").status_code == 404


def test_scoped_analyst_cannot_create_for_another_company(app):
    r = login(app, DUNE).post("/v1/initiatives", json={"title": "Fraud scoring", "company": "Falcon"})
    assert r.status_code == 403


def test_reviewer_without_access_to_a_system_cannot_decide(app):
    """The central team checks a Dune initiative against a restricted Allegheny Health system. The Dune
    reviewer sees the assessment with that system withheld, and cannot approve what they cannot see."""
    central = login(app, CENTRAL)
    iid = central.post("/v1/initiatives", json={"title": "Dune fraud controls", "company": "Dune"}).json()["initiative_id"]
    ex = next(e for e in central.get("/v1/examples").json() if e["id"] == "B13")
    v = central.post(
        f"/v1/initiatives/{iid}/versions",
        json={"sector": ex["sector"], "description": ex["description"], "requirements": [{"text": r["text"]} for r in ex["requirements"]]},
    ).json()
    aid = central.post("/v1/assessments", json={"initiative_version_id": v["iv_id"], "profile_ids": ["P24", "P2"]}).json()["assessment_id"]
    drain_queue()
    h = central.get(f"/v1/assessments/{aid}").json()["content_hash"]
    assert central.post(f"/v1/assessments/{aid}/submit").status_code == 200
    reviewer = login(app, DUNE_REV)
    a = reviewer.get(f"/v1/assessments/{aid}").json()
    assert a["withheld_systems"] == 1 and {r["profile_id"] for r in a["rows"]} == {"P2"}
    r = reviewer.post(f"/v1/assessments/{aid}/decision", json={"decision": "approved", "content_hash": h})
    assert r.status_code == 403
    assert (
        login(app, "reviewer@nawat.test")
        .post(f"/v1/assessments/{aid}/decision", json={"decision": "approved", "content_hash": h})
        .status_code
        == 200
    )


# --- ablation (proposal experiment E2): switch the filter off and the restricted system leaks ---


def test_without_the_filter_restricted_systems_leak(app, monkeypatch):
    monkeypatch.setattr(access, "visible_profiles", lambda user: set(access.labels()))
    dune = login(app, DUNE)
    assert ids(dune) >= RESTRICTED
    assert start_assessment(dune, profiles=["P24"])[3].status_code == 201
