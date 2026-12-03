"""FR7: replay a finished assessment and compare.

A replay runs the assessment's own stored rows (row_plan: the exact prompt inputs) with the
release it recorded, not the release that is live now, through the normal job queue. It is a
separate assessment linked by replay_of and kept out of the analysts' lists. Comparing the two
shows whether the result can be reproduced: the GPU gives the same label on about 80 to 87 of
100 rows between identical runs (Experiments 3 and 4), replay mode on all of them.
"""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Response

from ..config import settings
from ..db import audit, pool
from ..deps import current_user, get_assessment_row
from .assessments import admit
from .review import not_visible

router = APIRouter()
FINISHED = ("draft", "submitted", "approved", "rejected", "superseded")


@router.post("/assessments/{aid}/replay", status_code=201)
def replay(aid: int, response: Response, user=Depends(current_user)):
    with pool().connection() as c:
        a = get_assessment_row(c, aid, user=user)
        if a["replay_of"] is not None:
            raise HTTPException(409, "This is already a replay; replay the original assessment")
        if a["status"] not in FINISHED:
            raise HTTPException(409, f"Only a finished assessment can be replayed, not one that is {a['status']}")
        if user["role"] == "analyst" and a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner, a reviewer or an administrator can replay this assessment")
        if not_visible(c, aid, user):
            raise HTTPException(403, "This assessment uses systems you do not have access to")
        n = c.execute("SELECT count(*) + 1 AS n FROM assessment WHERE replay_of = %s", (aid,)).fetchone()["n"]
        tag = hashlib.sha256(f"{a['candidate_set_hash']}:replay:{n}".encode()).hexdigest()[:16]
        new = c.execute(
            """INSERT INTO assessment (iv_id, candidate_set_hash, snapshot_id, release_id, backend, rows_total, created_by,
                                       build_ms, bm25_top_score, replay_of)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 0, NULL, %s) RETURNING assessment_id""",
            (a["iv_id"], tag, a["snapshot_id"], a["release_id"], settings.backend, a["rows_total"], user["user_id"], aid),
        ).fetchone()["assessment_id"]
        admit(c, new, user)
        c.execute(
            """INSERT INTO assessment_candidate SELECT %s, profile_id, rank, added_by_analyst
               FROM assessment_candidate WHERE assessment_id = %s""",
            (new, aid),
        )
        c.execute("INSERT INTO row_plan SELECT %s, row_key, payload FROM row_plan WHERE assessment_id = %s", (new, aid))
        audit(c.cursor(), user["email"], "replay", f"assessment/{aid}", {"replay": new, "release": a["release_id"]})
    return {"assessment_id": new, "replay_of": aid, "release_id": a["release_id"]}


@router.get("/assessments/{aid}/replays")
def replays(aid: int, user=Depends(current_user)):
    """Each replay of this assessment and how its labels compare with the original's."""
    with pool().connection() as c:
        get_assessment_row(c, aid, user=user)
        out = c.execute(
            """SELECT a.assessment_id, a.status, a.release_id, a.backend, a.created_at, a.finished_at, a.rows_total
               FROM assessment a WHERE a.replay_of = %s ORDER BY a.created_at""",
            (aid,),
        ).fetchall()
        for r in out:
            cmp = c.execute(
                """SELECT count(*) AS compared,
                          count(*) FILTER (WHERE o.label = n.label) AS same,
                          coalesce(jsonb_agg(jsonb_build_object('row_key', o.row_key, 'original', o.label, 'replay', n.label))
                                   FILTER (WHERE o.label <> n.label), '[]') AS differences
                   FROM row_result o JOIN row_result n ON n.row_key = o.row_key AND n.assessment_id = %s
                   WHERE o.assessment_id = %s AND o.status = 'ok' AND n.status = 'ok'""",
                (r["assessment_id"], aid),
            ).fetchone()
            r.update(cmp)
        return out
