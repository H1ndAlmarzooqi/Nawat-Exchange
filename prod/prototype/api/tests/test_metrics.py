"""Integration test: /metrics serves the HTTP and database metrics the alert rules use."""

from helpers import drain_queue, login, make_assessment

from nawat.worker import heartbeat


def test_metrics_after_one_assessment(app):
    analyst = login(app, "analyst@nawat.test")
    _, _, _, aid = make_assessment(analyst)
    drain_queue()
    heartbeat("test-worker")
    analyst.post(f"/v1/assessments/{aid}/requirements/R1/verdict", json={"verdict": "gap", "reason": "owner says no"})
    from fastapi.testclient import TestClient

    text = TestClient(app).get("/metrics").text
    for name in (
        "nawat_metrics_db_up 1.0",
        'nawat_assessments{status="draft"}',
        'nawat_assessments{status="queued"} 0.0',
        'nawat_checks_total{server="replay",status="ok"} 100.0',
        'nawat_assessment_stage_seconds_bucket{le="90",stage="total"}',
        "nawat_assessments_finished_total 1.0",
        "nawat_workers_alive 1.0",
        'nawat_answer_change_ratio{release="v2",window="recent"}',
        "nawat_bm25_top_score_count 1.0",
        'nawat_release_active{release="v2"} 1.0',
        'nawat_http_requests_total{method="POST",route="/v1/assessments",status="201"}',
    ):
        assert name in text, name


def test_health_checks_the_database(app):
    from fastapi.testclient import TestClient

    assert TestClient(app).get("/v1/health").json() == {"ok": True}


def test_busy_worker_still_counts_as_alive(app, monkeypatch):
    """A worker inside a long job only runs renew_loop, so renew_loop must also check in."""
    import threading

    from nawat import worker
    from nawat.db import pool

    with pool().connection() as c:
        c.execute("DELETE FROM worker_heartbeat WHERE worker_id = 'busy-worker'")
    monkeypatch.setattr(worker.settings, "renew_seconds", 0.05)
    lost = threading.Event()
    t = threading.Thread(target=worker.renew_loop, args=(-1, "busy-worker", lost))
    t.start()
    try:
        for _ in range(100):
            with pool().connection() as c:
                if c.execute("SELECT 1 FROM worker_heartbeat WHERE worker_id = 'busy-worker'").fetchone():
                    break
            lost.wait(0.05)
        else:
            raise AssertionError("renew_loop never wrote a heartbeat")
    finally:
        lost.set()
        t.join(2)
