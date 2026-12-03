"""Admission control under simultaneous arrival (feedback point 5): many Run requests released at the
same instant must never let more checks into the queue than NAWAT_MAX_ACTIVE allows. Real PostgreSQL,
replay mode, one HTTP client per thread."""

import threading

import pytest
from helpers import b13, login

from nawat.config import settings
from nawat.db import pool

ANALYSTS = ("analyst@nawat.test", "analyst2@nawat.test")
LIMIT, REQUESTS = 5, 16


@pytest.fixture(autouse=True)
def empty_queue():
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'cancelled' WHERE status IN ('queued', 'running')")


def new_version(client, n):
    """A confirmed B13 initiative version that has not been run yet."""
    ex = b13(client)
    iid = client.post("/v1/initiatives", json={"title": f"{ex['title']} ({n})"}).json()["initiative_id"]
    v = client.post(
        f"/v1/initiatives/{iid}/versions",
        json={
            "sector": ex["sector"],
            "description": ex["description"],
            "example_id": "B13",
            "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]],
        },
    ).json()
    return v["iv_id"]


@pytest.mark.parametrize("round_", range(3))
def test_simultaneous_runs_never_exceed_the_limit(app, monkeypatch, round_):
    monkeypatch.setattr(settings, "max_active", LIMIT)
    monkeypatch.setattr(settings, "max_per_user", REQUESTS)
    jobs = []
    for i in range(REQUESTS):
        client = login(app, ANALYSTS[i % 2])
        jobs.append((client, new_version(client, f"{round_}-{i}")))
    start, codes, lock = threading.Barrier(REQUESTS), [], threading.Lock()

    def run(client, iv_id):
        start.wait()  # every request leaves at the same moment
        r = client.post("/v1/assessments", json={"initiative_version_id": iv_id, "profile_ids": ["P14", "P15"]})
        with lock:
            codes.append(r.status_code)

    threads = [threading.Thread(target=run, args=job) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with pool().connection() as c:
        queued = c.execute("SELECT count(*) AS n FROM assessment WHERE status IN ('queued', 'running')").fetchone()["n"]
    assert sorted(codes) == [201] * LIMIT + [429] * (REQUESTS - LIMIT)
    assert queued == LIMIT
