"""Helpers the integration tests share: sign in, run the job queue, create an assessment of B13."""

from fastapi.testclient import TestClient

from nawat.config import settings


def login(app, email):
    c = TestClient(app)
    r = c.post("/v1/login", json={"email": email, "password": settings.demo_password})
    assert r.status_code == 200, r.text
    return c


def drain_queue():
    from nawat import worker

    while job := worker.claim("test-worker"):
        worker.run_job(job, "test-worker")


def b13(client):
    return next(e for e in client.get("/v1/examples").json() if e["id"] == "B13")


def make_assessment(analyst, profiles=None):
    ex = b13(analyst)
    iid = analyst.post("/v1/initiatives", json={"title": ex["title"]}).json()["initiative_id"]
    v = analyst.post(
        f"/v1/initiatives/{iid}/versions",
        json={
            "sector": ex["sector"],
            "description": ex["description"],
            "example_id": "B13",
            "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]],
        },
    ).json()
    cands = analyst.get(f"/v1/initiative-versions/{v['iv_id']}/candidates").json()["proposed"]
    pids = profiles or [c["id"] for c in cands]
    r = analyst.post("/v1/assessments", json={"initiative_version_id": v["iv_id"], "profile_ids": pids})
    assert r.status_code == 201, r.text
    return iid, v["iv_id"], pids, r.json()["assessment_id"]
