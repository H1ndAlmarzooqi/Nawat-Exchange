"""Running an assessment (one job per version, candidate set, snapshot and release), reading it, cancelling it."""

import hashlib
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb

from .. import access
from ..config import settings
from ..db import audit, pool
from ..deps import current_user, get_assessment_row, get_version, role
from ..drafts import LABEL_ORDER, load_rows, load_verdicts, summarize
from ..schemas import NewAssessment
from ..snapshot import snapshot

router = APIRouter()


@router.post("/assessments")
def create_assessment(body: NewAssessment, response: Response, user=Depends(role("analyst"))):
    s = snapshot()
    unknown = [p for p in body.profile_ids if p not in s.profiles]
    if unknown:
        raise HTTPException(400, f"Unknown profiles: {', '.join(unknown)}")
    allowed = access.visible_profiles(user)
    hidden = [p for p in body.profile_ids if p not in allowed]
    if hidden:
        raise HTTPException(403, f"You do not have access to: {', '.join(hidden)}")
    pids = list(dict.fromkeys(body.profile_ids))
    cand_hash = hashlib.sha256(",".join(sorted(pids)).encode()).hexdigest()[:16]
    with pool().connection() as c:
        v = get_version(c, body.initiative_version_id, user)
        if v["owner_id"] != user["user_id"]:
            raise HTTPException(403, "Only the analyst who owns this initiative can run it")
        release = c.execute("SELECT release_id FROM release WHERE status = 'active'").fetchone()["release_id"]
        t0 = time.monotonic()
        scored = s.rank_scored(v["title"], v["sector"], v["description"], v["requirements"], allowed)
        proposed = [pid for pid, _ in scored[:5]]
        top_score = scored[0][1] if scored else None
        rows = s.build_rows(v["requirements"], pids, v["description"])
        build_ms = int((time.monotonic() - t0) * 1000)
        a = c.execute(
            """INSERT INTO assessment (iv_id, candidate_set_hash, snapshot_id, release_id, backend, rows_total, created_by,
                                       build_ms, bm25_top_score)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (iv_id, candidate_set_hash, snapshot_id, release_id) DO NOTHING RETURNING assessment_id""",
            (v["iv_id"], cand_hash, s.snapshot_id, release, settings.backend, len(rows), user["user_id"], build_ms, top_score),
        ).fetchone()
        if a is None:  # FR3: clicking Run again returns the same job
            a = c.execute(
                """SELECT assessment_id, status FROM assessment WHERE iv_id = %s AND candidate_set_hash = %s
                             AND snapshot_id = %s AND release_id = %s""",
                (v["iv_id"], cand_hash, s.snapshot_id, release),
            ).fetchone()
            if a["status"] not in ("cancelled", "failed"):
                response.status_code = 200
                return {"assessment_id": a["assessment_id"], "existing": True}
            c.execute("DELETE FROM label_change WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM verdict_change WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM row_result WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM row_plan WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM assessment_candidate WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute(
                """UPDATE assessment SET status = 'queued', backend = %s, rows_total = %s, attempts = 0, build_ms = %s,
                         created_at = now(), started_at = NULL, claimed_at = NULL, step1_done_at = NULL,
                         step2_done_at = NULL, finished_at = NULL, content_hash = NULL, failure = NULL
                         WHERE assessment_id = %s""",
                (settings.backend, len(rows), build_ms, a["assessment_id"]),
            )
        aid = a["assessment_id"]
        admit(c, aid, user)  # raising here rolls back the insert above
        with c.cursor() as cur:
            cur.executemany(
                "INSERT INTO assessment_candidate VALUES (%s, %s, %s, %s)",
                [(aid, pid, n, pid not in proposed) for n, pid in enumerate(pids, 1)],
            )
            cur.executemany("INSERT INTO row_plan VALUES (%s, %s, %s)", [(aid, r["row_key"], Jsonb(r)) for r in rows])
            audit(
                cur,
                user["email"],
                "run",
                f"assessment/{aid}",
                {"release": release, "backend": settings.backend, "rows": len(rows), "profiles": pids},
            )
    response.status_code = 201
    return {"assessment_id": aid, "existing": False}


ADMISSION_LOCK = 7_011_001  # any fixed number; names the advisory lock that serialises admission


def admit(c, aid, user):
    """Admission limits (NFR2, proposal Section 10): refuse a new check while one person already has
    NAWAT_MAX_PER_USER waiting or running (so one person cannot fill the queue), or while the whole
    queue is full, so waits stay bounded. A repeated Run of a check already in the queue is not
    refused (it returns the existing job)."""
    # One admission at a time: without this lock two requests arriving together both count the queue
    # before either has committed, and both get in past the limit (feedback point 5). The lock is held
    # until this transaction commits or rolls back.
    c.execute("SELECT pg_advisory_xact_lock(%s)", (ADMISSION_LOCK,))
    mine = c.execute(
        """SELECT count(*) AS n FROM assessment WHERE status IN ('queued', 'running') AND created_by = %s
           AND assessment_id <> %s""",
        (user["user_id"], aid),
    ).fetchone()["n"]
    if mine >= settings.max_per_user:
        raise HTTPException(
            429,
            f"You already have {mine} checks waiting or running. Please wait for one to finish.",
            headers={"Retry-After": "30"},
        )
    active = c.execute(
        "SELECT count(*) AS n FROM assessment WHERE status IN ('queued', 'running') AND assessment_id <> %s", (aid,)
    ).fetchone()["n"]
    if active >= settings.max_active:
        raise HTTPException(
            429,
            f"The service is busy: {active} checks are already waiting or running. Please try again in a few minutes.",
            headers={"Retry-After": "60"},
        )


@router.get("/assessments")
def list_assessments(status: str | None = None, user=Depends(current_user)):
    with pool().connection() as c:
        rows = c.execute(
            """SELECT a.assessment_id, a.status, a.release_id, a.finished_at, i.title, v.version, u.display_name AS owner,
                      i.company, i.created_by AS owner_id
               FROM assessment a JOIN initiative_version v USING (iv_id) JOIN initiative i USING (initiative_id)
               JOIN app_user u ON u.user_id = a.created_by
               WHERE (%s::text IS NULL OR a.status = %s) AND a.replay_of IS NULL ORDER BY a.created_at DESC""",
            (status, status),
        ).fetchall()
    return [r for r in rows if access.can_see_initiative(user, r["company"], r["owner_id"])]


@router.get("/assessments/{aid}")
def get_assessment(aid: int, user=Depends(current_user)):
    with pool().connection() as c:
        a = get_assessment_row(c, aid, user=user)
        for k in ("lease_owner", "lease_until"):
            a.pop(k)
        a["candidates"] = c.execute(
            """SELECT profile_id, rank, added_by_analyst FROM assessment_candidate
                                       WHERE assessment_id = %s ORDER BY rank""",
            (aid,),
        ).fetchall()
        s, allowed = snapshot(), access.visible_profiles(user)
        # a system this user may not see is withheld, with its rows (a scoped reviewer looking at a
        # central-team assessment that used a restricted profile)
        withheld = [x["profile_id"] for x in a["candidates"] if x["profile_id"] not in allowed]
        a["candidates"] = [x for x in a["candidates"] if x["profile_id"] in allowed]
        a["withheld_systems"] = len(withheld)
        for cand in a["candidates"]:
            cand["title"] = s.short_title(cand["profile_id"])
        prog = c.execute(
            """SELECT count(*) AS done, count(*) FILTER (WHERE status = 'failed') AS failed
                            FROM row_result WHERE assessment_id = %s""",
            (aid,),
        ).fetchone()
        a.update(rows_done=prog["done"], rows_failed=prog["failed"])
        a["reviews"] = c.execute(
            """SELECT r.decision, r.reason, r.decided_at, u.display_name AS reviewer
                                    FROM review r JOIN app_user u ON u.user_id = r.reviewer_id
                                    WHERE assessment_id = %s ORDER BY decided_at DESC""",
            (aid,),
        ).fetchall()
        if a["status"] == "queued":
            # place in line: 1 = next to be picked up by a free worker
            a["queue_position"] = c.execute(
                """SELECT count(*) + 1 AS n FROM assessment WHERE status = 'queued'
                   AND (created_at, assessment_id) < (%s, %s)""",
                (a["created_at"], aid),
            ).fetchone()["n"]
        if a["status"] in ("queued", "running", "cancelled", "failed"):
            a["rows"] = None
            return a
        rows = [r for r in load_rows(c.cursor(), aid) if r["profile_id"] in allowed]
        rows.sort(
            key=lambda r: (r["requirement_id"], r["status"] != "failed", LABEL_ORDER.get(r["label"], 9), r["profile_id"], r["component_id"])
        )
        a["rows"] = rows
        counts = {}
        for r in rows:
            k = r["label"] if r["status"] == "ok" else "failed"
            counts[k] = counts.get(k, 0) + 1
        a["label_counts"] = counts
        verdicts = load_verdicts(c.cursor(), aid)
        a["answers"] = summarize(a["requirements"], rows, verdicts, [x["profile_id"] for x in a["candidates"]])
        a["changes"] = sum(1 for r in rows if r["changed_label"]) + len(verdicts)
        return a


@router.get("/assessments/{aid}/rows/{row_key}/reasoning")
def reasoning(aid: int, row_key: str, user=Depends(current_user)):
    with pool().connection() as c:
        get_assessment_row(c, aid, user=user)
        r = c.execute(
            """SELECT r.reasoning, r.p_yes, r.tokens_out, r.endpoint, p.payload->>'profile_id' AS profile_id
               FROM row_result r JOIN row_plan p USING (assessment_id, row_key)
               WHERE r.assessment_id = %s AND r.row_key = %s""",
            (aid, row_key),
        ).fetchone()
        if not r or r.pop("profile_id") not in access.visible_profiles(user):
            raise HTTPException(404, "No result for this row")
        return r


@router.post("/assessments/{aid}/cancel")
def cancel(aid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True, user=user)
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can cancel")
        if a["status"] not in ("queued", "running"):
            raise HTTPException(409, f"Cannot cancel an assessment that is {a['status']}")
        c.execute("UPDATE assessment SET status = 'cancelled', lease_owner = NULL, lease_until = NULL WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "cancel", f"assessment/{aid}")
    return {"ok": True}
