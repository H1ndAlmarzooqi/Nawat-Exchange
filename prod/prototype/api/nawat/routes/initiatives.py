"""Initiatives, their confirmed versions, requirement reading and the BM25 candidate systems."""

import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb

from .. import backends as be
from ..db import audit, pool
from ..deps import current_user, get_version, role
from ..schemas import Brief, NewInitiative, NewVersion
from ..snapshot import snapshot

router = APIRouter()


@router.get("/initiatives")
def list_initiatives(user=Depends(current_user)):
    with pool().connection() as c:
        return c.execute(
            """SELECT i.initiative_id, i.title, u.display_name AS owner, v.version, v.iv_id,
                      a.assessment_id, a.status, a.rows_total, a.release_id, a.finished_at,
                      (SELECT count(*) FROM row_result r WHERE r.assessment_id = a.assessment_id) AS rows_done
               FROM initiative i JOIN app_user u ON u.user_id = i.created_by
               LEFT JOIN LATERAL (SELECT * FROM initiative_version v WHERE v.initiative_id = i.initiative_id
                                  ORDER BY version DESC LIMIT 1) v ON true
               LEFT JOIN LATERAL (SELECT a.* FROM assessment a JOIN initiative_version av USING (iv_id)
                                  WHERE av.initiative_id = i.initiative_id AND a.status <> 'cancelled' AND a.replay_of IS NULL
                                  ORDER BY a.created_at DESC LIMIT 1) a ON true
               ORDER BY coalesce(a.created_at, i.created_at) DESC"""
        ).fetchall()


@router.post("/requirements/propose")
def propose(body: Brief, user=Depends(role("analyst"))):
    """Step 0: the model reads the brief and proposes its requirements. The analyst confirms them."""
    try:
        reqs, server, ms = be.propose_requirements(body.title.strip(), body.sector.strip(), body.description.strip())
    except be.RowFailed as e:
        raise HTTPException(503, str(e)) from e
    with pool().connection() as c:
        audit(c.cursor(), user["email"], "propose_requirements", "brief", {"server": server, "ms": ms, "count": len(reqs)})
    s = snapshot()
    ranked = s.rank(body.title, body.sector, body.description, [{"text": r["text"]} for r in reqs])[:5]
    return {"requirements": reqs, "server": server, "ms": ms, "systems": [{"id": pid, "title": s.short_title(pid)} for pid in ranked]}


@router.post("/initiatives", status_code=201)
def create_initiative(body: NewInitiative, user=Depends(role("analyst"))):
    with pool().connection() as c:
        i = c.execute(
            "INSERT INTO initiative (title, created_by) VALUES (%s, %s) RETURNING initiative_id", (body.title.strip(), user["user_id"])
        ).fetchone()
        audit(c.cursor(), user["email"], "create_initiative", f"initiative/{i['initiative_id']}")
        return i


@router.get("/initiatives/{iid}")
def get_initiative(iid: int, user=Depends(current_user)):
    with pool().connection() as c:
        i = c.execute(
            """SELECT i.*, u.display_name AS owner FROM initiative i JOIN app_user u ON u.user_id = i.created_by
                         WHERE initiative_id = %s""",
            (iid,),
        ).fetchone()
        if not i:
            raise HTTPException(404, "No such initiative")
        i["versions"] = c.execute(
            """SELECT iv_id, version, sector, description, requirements, example_id, content_hash, created_at
                                     FROM initiative_version WHERE initiative_id = %s ORDER BY version DESC""",
            (iid,),
        ).fetchall()
        i["assessments"] = c.execute(
            """SELECT a.assessment_id, a.status, a.release_id, a.backend, a.created_at, a.finished_at, v.version
               FROM assessment a JOIN initiative_version v USING (iv_id)
               WHERE v.initiative_id = %s AND a.replay_of IS NULL ORDER BY a.created_at DESC""",
            (iid,),
        ).fetchall()
        return i


@router.post("/initiatives/{iid}/versions", status_code=201)
def confirm_version(iid: int, body: NewVersion, user=Depends(role("analyst"))):
    reqs = [{"id": f"R{n}", "text": r.text.strip(), "mandatory": r.mandatory} for n, r in enumerate(body.requirements, 1)]
    content = json.dumps({"sector": body.sector.strip(), "description": body.description.strip(), "requirements": reqs}, sort_keys=True)
    with pool().connection() as c:
        i = c.execute("SELECT created_by FROM initiative WHERE initiative_id = %s FOR UPDATE", (iid,)).fetchone()
        if not i:
            raise HTTPException(404, "No such initiative")
        if i["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the analyst who created this initiative can change it")
        v = c.execute(
            """INSERT INTO initiative_version (initiative_id, version, sector, description, requirements, example_id,
                                               content_hash, created_by)
               SELECT %s, coalesce(max(version), 0) + 1, %s, %s, %s, %s, %s, %s FROM initiative_version WHERE initiative_id = %s
               RETURNING iv_id, version""",
            (
                iid,
                body.sector.strip(),
                body.description.strip(),
                Jsonb(reqs),
                body.example_id,
                hashlib.sha256(content.encode()).hexdigest(),
                user["user_id"],
                iid,
            ),
        ).fetchone()
        audit(c.cursor(), user["email"], "confirm_version", f"initiative/{iid}", {"version": v["version"]})
        return v


@router.get("/initiative-versions/{vid}/candidates")
def candidates(vid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        v = get_version(c, vid)
    s = snapshot()
    ranked = s.rank(v["title"], v["sector"], v["description"], v["requirements"])
    return {
        "proposed": [
            {"id": pid, "title": s.short_title(pid), "parts": len(s.profiles[pid]["components"]), "rank": n}
            for n, pid in enumerate(ranked[:5], 1)
        ],
        "requirements": len(v["requirements"]),
        "initiative_id": v["initiative_id"],
        "title": v["title"],
        "version": v["version"],
    }
