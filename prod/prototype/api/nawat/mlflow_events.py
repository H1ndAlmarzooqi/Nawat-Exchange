"""Keeps the MLflow model registry in step with the live release (proposal Section 8).

On every promote or rollback the API moves the "production" alias of the registered model
"nawat-labeller" to the version tagged with the new release, and logs the change as a run in the
experiment "nawat-release-events" (who, when, from which release). PostgreSQL stays the source of
truth for what is live; MLflow is the record. If MLflow is down the change still happens: the
failure is logged and counted (nawat_mlflow_errors_total), and the audit log has the same event.

Talks to MLflow's REST API with httpx, so the API image does not need the mlflow package.
Off when NAWAT_MLFLOW_URL is empty.
"""

import logging
import threading
import time

import httpx
from prometheus_client import Counter

from .config import settings

log = logging.getLogger("nawat.mlflow")
MODEL = "nawat-labeller"
EXPERIMENT = "nawat-release-events"
ERRORS = Counter("nawat_mlflow_errors", "Release changes that could not be recorded in MLflow")


def _ok(r: httpx.Response) -> dict:
    r.raise_for_status()
    return r.json()


def experiment_id(c: httpx.Client) -> str:
    r = c.get("/api/2.0/mlflow/experiments/get-by-name", params={"experiment_name": EXPERIMENT})
    if r.status_code == 404:
        return _ok(c.post("/api/2.0/mlflow/experiments/create", json={"name": EXPERIMENT}))["experiment_id"]
    return _ok(r)["experiment"]["experiment_id"]


def record_release_change(rid: str, action: str, actor: str, previous: str | None, client: httpx.Client | None = None) -> bool:
    """Move the production alias to release `rid` and log the event. True if both worked."""
    if not settings.mlflow_url and client is None:
        return False
    c = client or httpx.Client(base_url=settings.mlflow_url, timeout=10)
    try:
        versions = _ok(
            c.get("/api/2.0/mlflow/model-versions/search", params={"filter": f"name = '{MODEL}' and tag.release_id = '{rid}'"})
        ).get("model_versions", [])
        if not versions:
            raise RuntimeError(f"release {rid} is not registered in MLflow (run mlflow/log_history.py)")
        version = versions[0]["version"]
        _ok(c.post("/api/2.0/mlflow/registered-models/alias", json={"name": MODEL, "alias": "production", "version": version}))
        now = int(time.time() * 1000)
        run = _ok(
            c.post(
                "/api/2.0/mlflow/runs/create",
                json={
                    "experiment_id": experiment_id(c),
                    "run_name": f"{action} to {rid}",
                    "start_time": now,
                    "tags": [{"key": "release_id", "value": rid}, {"key": "action", "value": action}],
                },
            )
        )["run"]["info"]["run_id"]
        params = {"action": action, "to_release": rid, "from_release": previous or "none", "by": actor, "model_version": version}
        _ok(
            c.post(
                "/api/2.0/mlflow/runs/log-batch", json={"run_id": run, "params": [{"key": k, "value": str(v)} for k, v in params.items()]}
            )
        )
        _ok(c.post("/api/2.0/mlflow/runs/update", json={"run_id": run, "status": "FINISHED", "end_time": now}))
        log.info("mlflow: %s alias production -> %s (version %s)", action, rid, version)
        return True
    except Exception:
        ERRORS.inc()
        log.exception("mlflow: could not record %s to %s", action, rid)
        return False
    finally:
        if client is None:
            c.close()


def record_in_background(rid: str, action: str, actor: str, previous: str | None) -> None:
    """Called after the database change is committed; never delays or fails the admin's request."""
    if settings.mlflow_url:
        threading.Thread(target=record_release_change, args=(rid, action, actor, previous), daemon=True).start()
