"""Reliability rules of the job queue (O4, NFR2): a failing job is retried a limited number of
times and then marked failed with its reason; new checks are refused while the queue is full;
a waiting check knows its place in line. Real PostgreSQL, replay mode."""

import pytest
from helpers import drain_queue, login, make_assessment, start_assessment

from nawat import worker
from nawat.config import settings
from nawat.db import pool

ANALYST = "analyst@nawat.test"


@pytest.fixture(scope="module")
def analyst(app):
    return login(app, ANALYST)


@pytest.fixture(autouse=True)
def empty_queue():
    """Each test starts with nothing waiting or running."""
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'cancelled' WHERE status IN ('queued', 'running')")


def status(aid):
    with pool().connection() as c:
        return c.execute("SELECT status, attempts, failure FROM assessment WHERE assessment_id = %s", (aid,)).fetchone()


def test_error_retries_then_gives_up(analyst):
    *_, aid = make_assessment(analyst)

    def broken(job, me):
        raise RuntimeError("model server returned garbage")

    for attempt in range(1, settings.max_attempts + 1):
        job = worker.claim("w-test")
        assert job["assessment_id"] == aid and job["attempts"] == attempt
        try:
            broken(job, "w-test")
        except RuntimeError as e:
            worker.release_after_error(aid, "w-test", e)
        expected = "queued" if attempt < settings.max_attempts else "failed"
        assert status(aid)["status"] == expected
    s = status(aid)
    assert s["attempts"] == settings.max_attempts
    assert "model server returned garbage" in s["failure"]
    assert worker.claim("w-test") is None  # never picked up again

    a = analyst.get(f"/v1/assessments/{aid}").json()
    assert a["status"] == "failed" and a["rows"] is None and a["failure"]


def test_dead_worker_job_is_retried_then_given_up(analyst):
    """A worker that dies leaves its lease to run out; another worker takes the job over, but only
    until the job has used all its tries."""
    *_, aid = make_assessment(analyst, profiles=["P11", "P12"])
    for _ in range(settings.max_attempts):
        assert worker.claim("w-dies")["assessment_id"] == aid
        with pool().connection() as c:  # the worker dies: its lease runs out
            c.execute("UPDATE assessment SET lease_until = now() - interval '1 second' WHERE assessment_id = %s", (aid,))
    assert worker.claim("w-other") is None
    s = status(aid)
    assert s["status"] == "failed" and "gave up after 3 tries" in s["failure"]
    with pool().connection() as c:
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'gave_up' AND object = %s", (f"assessment/{aid}",)).fetchone()[
            "n"
        ]


def test_failed_check_can_be_started_again(analyst):
    *_, aid = make_assessment(analyst, profiles=["P13"])
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'failed', attempts = 3, failure = 'x' WHERE assessment_id = %s", (aid,))
    with pool().connection() as c:
        iv = c.execute("SELECT iv_id FROM assessment WHERE assessment_id = %s", (aid,)).fetchone()["iv_id"]
    r = analyst.post("/v1/assessments", json={"initiative_version_id": iv, "profile_ids": ["P13"]})
    assert r.status_code == 201 and r.json()["assessment_id"] == aid  # same job, started over
    s = status(aid)
    assert s["status"] == "queued" and s["attempts"] == 0 and s["failure"] is None
    drain_queue()
    assert status(aid)["status"] == "draft"


def test_queue_full_is_refused_with_retry_after(analyst, monkeypatch):
    monkeypatch.setattr(settings, "max_active", 2)
    make_assessment(analyst, profiles=["P14"])
    *_, second = make_assessment(analyst, profiles=["P15"])
    _, vid, _, r = start_assessment(analyst, profiles=["P16"])
    assert r.status_code == 429
    assert r.headers["Retry-After"] == "60"
    assert "busy" in r.json()["detail"]
    with pool().connection() as c:  # the refused check left nothing behind
        assert c.execute("SELECT count(*) AS n FROM assessment WHERE iv_id = %s", (vid,)).fetchone()["n"] == 0
    # pressing Run again on a check already in the queue is not refused
    with pool().connection() as c:
        row = c.execute("SELECT iv_id FROM assessment WHERE assessment_id = %s", (second,)).fetchone()
    again = analyst.post("/v1/assessments", json={"initiative_version_id": row["iv_id"], "profile_ids": ["P15"]})
    assert again.status_code == 200 and again.json() == {"assessment_id": second, "existing": True}
    # once one finishes there is room again
    drain_queue()
    assert analyst.post("/v1/assessments", json={"initiative_version_id": vid, "profile_ids": ["P16"]}).status_code == 201


def test_place_in_line(analyst):
    ids = [make_assessment(analyst, profiles=[p])[3] for p in ("P17", "P18", "P19")]
    positions = [analyst.get(f"/v1/assessments/{i}").json()["queue_position"] for i in ids]
    assert positions == [1, 2, 3]
    worker.claim("w-test")  # the first one starts running
    a = analyst.get(f"/v1/assessments/{ids[1]}").json()
    assert a["queue_position"] == 1
    assert "queue_position" not in analyst.get(f"/v1/assessments/{ids[0]}").json()


def test_one_person_cannot_fill_the_queue(analyst, app, monkeypatch):
    monkeypatch.setattr(settings, "max_per_user", 2)
    make_assessment(analyst, profiles=["P20"])
    make_assessment(analyst, profiles=["P21"])
    _, _, _, r = start_assessment(analyst, profiles=["P22"])
    assert r.status_code == 429 and "You already have 2" in r.json()["detail"]
    # someone else still gets in
    other = login(app, "analyst2@nawat.test")
    assert start_assessment(other, profiles=["P22"])[3].status_code == 201
