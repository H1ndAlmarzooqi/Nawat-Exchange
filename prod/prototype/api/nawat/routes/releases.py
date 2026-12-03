"""Model releases (gated promote, one-step rollback), health and the administrator status page."""

from fastapi import APIRouter, Depends, HTTPException

from .. import backends as be
from .. import mlflow_events
from ..config import settings
from ..db import audit, pool
from ..deps import current_user, role
from ..snapshot import snapshot

router = APIRouter()


def gate_keys():
    """Every model server a release may run on in this deployment: with the auto backend that is both
    the GPU and the Mac, so a release must have passed its check on both (replay is checked as the Mac)."""
    return ["mac"] if settings.backend == "replay" else be.permitted(settings.backend)


@router.get("/releases")
def releases(user=Depends(current_user)):
    with pool().connection() as c:
        rel = c.execute("SELECT * FROM release ORDER BY release_id").fetchall()
    return {"releases": rel, "gate_on": gate_keys()}


@router.post("/releases/{rid}/promote")
def promote(rid: str, user=Depends(role("admin"))):
    with pool().connection() as c:
        r = c.execute("SELECT * FROM release WHERE release_id = %s FOR UPDATE", (rid,)).fetchone()
        if not r:
            raise HTTPException(404, "No such release")
        if r["status"] == "active":
            raise HTTPException(409, f"{rid} is already live")
        missing = [k for k in gate_keys() if r["manifest"]["gate"].get(k) != "passed"]
        if missing:
            raise HTTPException(409, f"{rid} has not passed the release check on the {' and the '.join(missing)}")
        previous = swap(c, rid, user, "promote")
    mlflow_events.record_in_background(rid, "promote", user["email"], previous)
    return {"ok": True}


@router.post("/releases/rollback")
def rollback(user=Depends(role("admin"))):
    """One step back to the previously live release. Not gated: it is the emergency path."""
    with pool().connection() as c:
        prev = c.execute("""SELECT release_id FROM release WHERE status <> 'active'
                            ORDER BY activated_at DESC NULLS LAST, release_id DESC LIMIT 1 FOR UPDATE""").fetchone()
        if not prev:
            raise HTTPException(409, "There is no earlier release to roll back to")
        previous = swap(c, prev["release_id"], user, "rollback")
    mlflow_events.record_in_background(prev["release_id"], "rollback", user["email"], previous)
    return {"ok": True, "live": prev["release_id"]}


def swap(c, rid, user, action):
    old = c.execute("SELECT release_id FROM release WHERE status = 'active' FOR UPDATE").fetchone()
    c.execute("UPDATE release SET status = 'retired' WHERE status = 'active'")
    c.execute("UPDATE release SET status = 'active', activated_at = now() WHERE release_id = %s", (rid,))
    audit(c.cursor(), user["email"], action, f"release/{rid}", {"from": old["release_id"] if old else None})
    return old["release_id"] if old else None


@router.get("/health")
def health():
    """Liveness and readiness for the uptime probe: 200 when PostgreSQL answers, 503 when not."""
    try:
        with pool().connection(timeout=3) as c:
            c.execute("SELECT 1")
    except Exception:
        raise HTTPException(503, "database unreachable") from None
    return {"ok": True}


@router.get("/status")
def status(user=Depends(current_user)):
    servers = {name: b.health() for name, b in be.backends().items()}
    with pool().connection() as c:
        week = c.execute(
            """SELECT count(*) AS assessments,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - started_at)) AS median_s,
                      (SELECT count(*) FROM row_result r JOIN assessment a2 USING (assessment_id)
                       WHERE r.status = 'failed' AND a2.created_at > now() - interval '7 days') AS failed_rows
               FROM assessment WHERE finished_at IS NOT NULL AND created_at > now() - interval '7 days'"""
        ).fetchone()
        stages = c.execute(
            """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY build_ms / 1000.0) AS build_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM claimed_at - created_at)) AS wait_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM step1_done_at - claimed_at)) AS step1_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM step2_done_at - step1_done_at)) AS step2_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - created_at)) AS total_s,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - created_at)) AS total_p95_s
               FROM assessment WHERE finished_at IS NOT NULL AND step2_done_at IS NOT NULL
                 AND created_at > now() - interval '7 days'"""
        ).fetchone()
        week["stages"] = stages
        recent = c.execute("SELECT at, actor, action, object FROM audit_log ORDER BY audit_id DESC LIMIT 15").fetchall()
    return {
        "backend": settings.backend,
        "servers": servers,
        "snapshot_id": snapshot().snapshot_id,
        "last_7_days": week,
        "recent_activity": recent,
    }
