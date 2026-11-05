"""End-to-end flow on replayed answers against a real PostgreSQL (NAWAT_DSN).
Wipes the database it is pointed at.

    NAWAT_DSN=... NAWAT_DATA=../data NAWAT_REPLAY_DELAY=0 pytest -q
"""
import threading
import time

import psycopg
import pytest
from fastapi.testclient import TestClient

from nawat.config import settings


@pytest.fixture(scope="module")
def app():
    with psycopg.connect(settings.dsn, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    from nawat.api import app
    with TestClient(app) as client:
        yield app


def login(app, email):
    c = TestClient(app)
    r = c.post("/v1/login", json={"email": email, "password": settings.demo_password})
    assert r.status_code == 200, r.text
    return c


def drain_queue():
    from nawat import worker
    while (job := worker.claim("test-worker")):
        worker.run_job(job, "test-worker")


def b13(client):
    return next(e for e in client.get("/v1/examples").json() if e["id"] == "B13")


def make_assessment(analyst, profiles=None):
    ex = b13(analyst)
    iid = analyst.post("/v1/initiatives", json={"title": ex["title"]}).json()["initiative_id"]
    v = analyst.post(f"/v1/initiatives/{iid}/versions", json={
        "sector": ex["sector"], "description": ex["description"], "example_id": "B13",
        "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]]}).json()
    cands = analyst.get(f"/v1/initiative-versions/{v['iv_id']}/candidates").json()["proposed"]
    pids = profiles or [c["id"] for c in cands]
    r = analyst.post("/v1/assessments", json={"initiative_version_id": v["iv_id"], "profile_ids": pids})
    assert r.status_code == 201, r.text
    return iid, v["iv_id"], pids, r.json()["assessment_id"]


def test_full_flow(app):
    analyst, other, reviewer, admin = (login(app, e) for e in
                                       ("analyst@nawat.test", "analyst2@nawat.test", "reviewer@nawat.test", "admin@nawat.test"))
    # BM25 proposes the five profiles Experiment 1 used, so every row has a saved answer
    iid, vid, pids, aid = make_assessment(analyst)
    assert pids == ["P24", "P11", "P1", "P10", "P2"]

    # FR3: a second Run returns the same job
    again = analyst.post("/v1/assessments", json={"initiative_version_id": vid, "profile_ids": pids[::-1]})
    assert again.status_code == 200 and again.json()["assessment_id"] == aid

    drain_queue()
    a = analyst.get(f"/v1/assessments/{aid}").json()
    assert a["status"] == "draft" and a["rows_total"] == 100 and a["rows_failed"] == 0
    assert a["label_counts"] == {"no_bearing": 62, "unknown": 19, "adaptable": 10, "reusable": 9}
    shown = [r for r in a["rows"] if r["label"] in ("reusable", "adaptable")]
    assert all(r["quote_text"] for r in shown), "every reusable/adaptable row shows its quote"

    # analyst correction changes the hash; only the owner may change it
    row = next(r for r in a["rows"] if r["row_key"] == "R1|C11.3")
    assert row["label"] == "reusable"
    assert other.post(f"/v1/assessments/{aid}/rows/R1|C11.3/label", json={"label": "no_bearing", "reason": "x" * 5}).status_code == 403
    analyst.post(f"/v1/assessments/{aid}/rows/R1|C11.3/label",
                 json={"label": "no_bearing", "reason": "about routing, not extraction"}).raise_for_status()
    old_hash = a["content_hash"]
    a = analyst.get(f"/v1/assessments/{aid}").json()
    assert a["content_hash"] != old_hash and a["changes"] == 1
    assert analyst.post(f"/v1/assessments/{aid}/submit").status_code == 200

    # reviewer: stale hash refused, then approve
    assert reviewer.post(f"/v1/assessments/{aid}/decision",
                         json={"decision": "approved", "content_hash": old_hash}).status_code == 409
    assert analyst.post(f"/v1/assessments/{aid}/decision",
                        json={"decision": "approved", "content_hash": a["content_hash"]}).status_code == 403
    assert reviewer.post(f"/v1/assessments/{aid}/decision",
                         json={"decision": "approved", "content_hash": a["content_hash"]}).status_code == 200
    assert analyst.get(f"/v1/assessments/{aid}").json()["status"] == "approved"

    # administrator: roll back to v1 and promote v2 again
    assert admin.post("/v1/releases/rollback").json()["live"] == "v1"
    assert admin.post("/v1/releases/v2/promote").status_code == 200
    assert analyst.post("/v1/releases/rollback").status_code == 403


def test_unreplayed_rows_fail_visibly(app):
    analyst = login(app, "analyst@nawat.test")
    _, _, _, aid = make_assessment(analyst, ["P6"])
    drain_queue()
    a = analyst.get(f"/v1/assessments/{aid}").json()
    assert a["rows_failed"] == a["rows_total"] > 0
    assert all(r["label"] is None and "replay" in r["failure"] for r in a["rows"])   # failed, never "unknown"


def test_cancel_stops_worker(app, monkeypatch):
    from nawat import worker
    analyst = login(app, "analyst@nawat.test")
    monkeypatch.setattr(settings, "replay_delay", 0.05)
    monkeypatch.setattr(settings, "renew_seconds", 0.1)
    _, _, _, aid = make_assessment(analyst, ["P24", "P11", "P1"])
    job = worker.claim("w1")
    t = threading.Thread(target=worker.run_job, args=(job, "w1"))
    t.start()
    time.sleep(0.3)
    assert analyst.post(f"/v1/assessments/{aid}/cancel").status_code == 200
    t.join(10)
    a = analyst.get(f"/v1/assessments/{aid}").json()
    assert a["status"] == "cancelled" and a["rows_done"] < a["rows_total"]


def test_answers_per_requirement(app):
    analyst, reviewer = login(app, "analyst@nawat.test"), login(app, "reviewer@nawat.test")
    _, _, _, aid = make_assessment(analyst)
    drain_queue()
    a = analyst.get(f"/v1/assessments/{aid}").json()
    got = {x["id"]: x["verdict"] for x in a["answers"]}
    assert got == {"R1": "reuse", "R2": "reuse", "R3": "reuse", "R4": "unclear", "R5": "reuse"}
    r1 = a["answers"][0]
    assert r1["best"]["profile_id"] == "P11" and r1["best"]["quote_text"] and r1["checks"] == 20
    assert {o["profile_id"] for o in r1["others"]} == {"P1", "P10"}

    # the analyst corrects R3; the hash changes and the reviewer sees the change
    before = a["content_hash"]
    r = analyst.post(f"/v1/assessments/{aid}/requirements/R3/verdict",
                     json={"verdict": "adapt", "reason": "P24 checks paid claims; we need it before payment"})
    assert r.status_code == 200 and r.json()["content_hash"] != before
    assert analyst.post(f"/v1/assessments/{aid}/requirements/R9/verdict", json={"verdict": "adapt", "reason": "xyz"}).status_code == 404
    analyst.post(f"/v1/assessments/{aid}/submit")
    seen = reviewer.get(f"/v1/assessments/{aid}").json()
    r3 = seen["answers"][2]
    assert r3["verdict"] == "adapt" and r3["model_verdict"] == "reuse" and r3["change"]["reason"].startswith("P24")
    assert reviewer.post(f"/v1/assessments/{aid}/decision", json={"decision": "approved", "content_hash": before}).status_code == 409
    assert reviewer.post(f"/v1/assessments/{aid}/decision",
                         json={"decision": "approved", "content_hash": seen["content_hash"]}).status_code == 200


def test_propose_requirements_replay(app):
    analyst = login(app, "analyst@nawat.test")
    ex = b13(analyst)
    r = analyst.post("/v1/requirements/propose", json={"title": "Claims", "sector": ex["sector"], "description": ex["description"]})
    assert r.status_code == 200 and len(r.json()["requirements"]) == 5 and len(r.json()["systems"]) == 5
    r = analyst.post("/v1/requirements/propose", json={"title": "Other", "sector": "", "description": "Something else entirely here"})
    assert r.status_code == 503
