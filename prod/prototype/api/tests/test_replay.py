"""FR7: a finished assessment can be replayed with its recorded release, and the two compared."""

from helpers import drain_queue, login, make_assessment

from nawat.db import pool

ANALYST, OTHER, REVIEWER, ADMIN = "analyst@nawat.test", "analyst2@nawat.test", "reviewer@nawat.test", "admin@nawat.test"


def test_replay_uses_recorded_release_and_matches(app):
    analyst, admin, reviewer = login(app, ANALYST), login(app, ADMIN), login(app, REVIEWER)
    *_, aid = make_assessment(analyst)
    assert analyst.post(f"/v1/assessments/{aid}/replay").status_code == 409  # not finished yet
    drain_queue()
    # the live release changes after the assessment was made
    assert admin.post("/v1/releases/rollback").json()["live"] == "v1"

    r = reviewer.post(f"/v1/assessments/{aid}/replay")
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["release_id"] == "v2"  # the recorded release, not the live v1
    drain_queue()

    out = analyst.get(f"/v1/assessments/{aid}/replays").json()
    assert len(out) == 1 and out[0]["assessment_id"] == rep["assessment_id"] and out[0]["status"] == "draft"
    assert out[0]["compared"] == 100 and out[0]["same"] == 100 and out[0]["differences"] == []

    # same rows, same prompts
    with pool().connection() as c:
        same = c.execute(
            """SELECT count(*) AS n FROM row_plan o JOIN row_plan r USING (row_key)
               WHERE o.assessment_id = %s AND r.assessment_id = %s AND o.payload = r.payload""",
            (aid, rep["assessment_id"]),
        ).fetchone()["n"]
    assert same == 100

    # kept out of the lists, cannot be changed or reviewed, cannot be replayed itself
    assert rep["assessment_id"] not in [a["assessment_id"] for a in analyst.get("/v1/assessments").json()]
    assert analyst.post(f"/v1/assessments/{rep['assessment_id']}/submit").status_code in (403, 409)
    assert admin.post(f"/v1/assessments/{rep['assessment_id']}/replay").status_code == 409
    assert admin.post("/v1/releases/v2/promote").status_code == 200


def test_only_owner_reviewer_or_admin_can_replay(app):
    analyst, other = login(app, ANALYST), login(app, OTHER)
    *_, aid = make_assessment(analyst, profiles=["P11"])
    drain_queue()
    assert other.post(f"/v1/assessments/{aid}/replay").status_code == 403
    assert analyst.post(f"/v1/assessments/{aid}/replay").status_code == 201
    drain_queue()
    with pool().connection() as c:
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'replay'").fetchone()["n"] >= 1
