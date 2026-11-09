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
