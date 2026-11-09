"""MLflow release recording, against a fake MLflow REST API (httpx.MockTransport)."""

import json

import httpx

from nawat import mlflow_events


def fake_mlflow(registered=True, down=False):
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, json.loads(req.content) if req.content else dict(req.url.params)))
        if down:
            return httpx.Response(503)
        p = req.url.path
        if p.endswith("model-versions/search"):
            return httpx.Response(200, json={"model_versions": [{"version": "2"}] if registered else []})
        if p.endswith("experiments/get-by-name"):
            return httpx.Response(404, json={"error_code": "RESOURCE_DOES_NOT_EXIST"})
        if p.endswith("experiments/create"):
            return httpx.Response(200, json={"experiment_id": "7"})
        if p.endswith("runs/create"):
            return httpx.Response(200, json={"run": {"info": {"run_id": "r1"}}})
        return httpx.Response(200, json={})

    return httpx.Client(base_url="http://mlflow", transport=httpx.MockTransport(handler)), calls


def test_promote_moves_alias_and_logs_event():
    c, calls = fake_mlflow()
    assert mlflow_events.record_release_change("v2", "promote", "admin@nawat.test", "v1", client=c)
    paths = [p for _, p, _ in calls]
    assert "/api/2.0/mlflow/registered-models/alias" in paths
    alias = next(b for _, p, b in calls if p.endswith("registered-models/alias"))
    assert alias == {"name": "nawat-labeller", "alias": "production", "version": "2"}
    search = next(b for _, p, b in calls if p.endswith("model-versions/search"))
    assert "tag.release_id = 'v2'" in search["filter"]
    batch = next(b for _, p, b in calls if p.endswith("runs/log-batch"))
    params = {x["key"]: x["value"] for x in batch["params"]}
    assert params == {"action": "promote", "to_release": "v2", "from_release": "v1", "by": "admin@nawat.test", "model_version": "2"}
    assert any(p.endswith("experiments/create") for p in paths)  # first event creates the experiment


def test_unregistered_release_is_reported_not_raised():
    c, calls = fake_mlflow(registered=False)
    before = mlflow_events.ERRORS._value.get()
    assert mlflow_events.record_release_change("v9", "rollback", "admin@nawat.test", "v2", client=c) is False
    assert mlflow_events.ERRORS._value.get() == before + 1
    assert not any(p.endswith("registered-models/alias") for _, p, _ in calls)


def test_mlflow_down_never_raises():
    c, _ = fake_mlflow(down=True)
    assert mlflow_events.record_release_change("v2", "promote", "a", "v1", client=c) is False


def test_off_without_url(monkeypatch):
    monkeypatch.setattr(mlflow_events.settings, "mlflow_url", "")
    assert mlflow_events.record_release_change("v2", "promote", "a", "v1") is False
