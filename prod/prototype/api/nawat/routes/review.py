"""Analyst corrections, sending for review, and the reviewer decision on one exact content hash."""

from fastapi import APIRouter, Depends, HTTPException

from .. import access
from ..db import audit, pool
from ..deps import get_assessment_row, role
from ..drafts import refresh_hash
from ..schemas import Decision, LabelChange, VerdictChange

router = APIRouter()


def not_a_replay(a):
    """A replay (FR7) is a record for comparison: its answers cannot be changed or reviewed."""
    if a["replay_of"] is not None:
        raise HTTPException(409, f"Assessment {a['assessment_id']} is a replay of {a['replay_of']}; it cannot be changed or reviewed")
    return a


def not_visible(c, aid, user):
    """Candidate systems of this assessment the user may not see (access.py)."""
    allowed = access.visible_profiles(user)
    cands = c.execute("SELECT profile_id FROM assessment_candidate WHERE assessment_id = %s", (aid,)).fetchall()
    return [x["profile_id"] for x in cands if x["profile_id"] not in allowed]


@router.post("/assessments/{aid}/rows/{row_key}/label")
def change_label(aid: int, row_key: str, body: LabelChange, user=Depends(role("analyst"))):
    with pool().connection() as c:
        a = not_a_replay(get_assessment_row(c, aid, lock=True, user=user))
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can change labels")
        if a["status"] != "draft":
            raise HTTPException(409, "Labels can only change while the assessment is a draft")
        r = c.execute("SELECT status FROM row_result WHERE assessment_id = %s AND row_key = %s", (aid, row_key)).fetchone()
        if not r:
            raise HTTPException(404, "No such row")
        cur = c.cursor()
        cur.execute(
            "INSERT INTO label_change (assessment_id, row_key, label, reason, changed_by) VALUES (%s, %s, %s, %s, %s)",
            (aid, row_key, body.label, body.reason.strip(), user["user_id"]),
        )
        h = refresh_hash(cur, aid)
        audit(cur, user["email"], "change_label", f"assessment/{aid}", {"row": row_key, "label": body.label})
    return {"content_hash": h}


@router.post("/assessments/{aid}/requirements/{rid}/verdict")
def change_verdict(aid: int, rid: str, body: VerdictChange, user=Depends(role("analyst"))):
    """The analyst corrects the answer for a whole requirement (the screen's "Change the answer")."""
    with pool().connection() as c:
        a = not_a_replay(get_assessment_row(c, aid, lock=True, user=user))
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can change answers")
        if a["status"] != "draft":
            raise HTTPException(409, "Answers can only change while the assessment is a draft")
        if rid not in {r["id"] for r in a["requirements"]}:
            raise HTTPException(404, "No such requirement")
        cur = c.cursor()
        cur.execute(
            """INSERT INTO verdict_change (assessment_id, requirement_id, verdict, reason, changed_by)
                       VALUES (%s, %s, %s, %s, %s)""",
            (aid, rid, body.verdict, body.reason.strip(), user["user_id"]),
        )
        h = refresh_hash(cur, aid)
        audit(cur, user["email"], "change_answer", f"assessment/{aid}", {"requirement": rid, "answer": body.verdict})
    return {"content_hash": h}


@router.post("/assessments/{aid}/submit")
def submit(aid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        a = not_a_replay(get_assessment_row(c, aid, lock=True, user=user))
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can send this for review")
        if a["status"] not in ("draft", "rejected"):
            raise HTTPException(409, f"Cannot submit an assessment that is {a['status']}")
        c.execute("UPDATE assessment SET status = 'submitted' WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "submit", f"assessment/{aid}", {"content_hash": a["content_hash"]})
    return {"ok": True}


@router.post("/assessments/{aid}/reopen")
def reopen(aid: int, user=Depends(role("analyst"))):
    """After a rejection the analyst can correct labels and send it again."""
    with pool().connection() as c:
        a = not_a_replay(get_assessment_row(c, aid, lock=True, user=user))
        if a["created_by"] != user["user_id"] or a["status"] != "rejected":
            raise HTTPException(409, "Only a rejected assessment can be reopened, by its owner")
        c.execute("UPDATE assessment SET status = 'draft' WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "reopen", f"assessment/{aid}")
    return {"ok": True}


@router.post("/assessments/{aid}/decision")
def decide(aid: int, body: Decision, user=Depends(role("reviewer"))):
    if body.decision == "rejected" and not (body.reason or "").strip():
        raise HTTPException(400, "A reason is required to reject")
    with pool().connection() as c:
        a = not_a_replay(get_assessment_row(c, aid, lock=True, user=user))
        if a["created_by"] == user["user_id"]:
            raise HTTPException(403, "You cannot approve your own work")
        if not_visible(c, aid, user):
            raise HTTPException(403, "This assessment uses systems you do not have access to; a reviewer covering them must decide")
        if a["status"] != "submitted":
            raise HTTPException(409, f"This assessment is {a['status']}, not waiting for review")
        if a["content_hash"] != body.content_hash:
            raise HTTPException(409, "The draft changed after you opened it. Reload it before deciding")
        cur = c.cursor()
        cur.execute(
            "INSERT INTO review (assessment_id, reviewer_id, decision, content_hash, reason) VALUES (%s, %s, %s, %s, %s)",
            (aid, user["user_id"], body.decision, body.content_hash, body.reason),
        )
        cur.execute("UPDATE assessment SET status = %s WHERE assessment_id = %s", (body.decision, aid))
        if body.decision == "approved":
            cur.execute(
                """UPDATE assessment SET status = 'superseded'
                           WHERE assessment_id <> %s AND status IN ('approved', 'rejected')
                             AND iv_id IN (SELECT iv_id FROM initiative_version WHERE initiative_id = %s)""",
                (aid, a["initiative_id"]),
            )
        audit(cur, user["email"], body.decision, f"assessment/{aid}", {"content_hash": body.content_hash})
    return {"ok": True}
