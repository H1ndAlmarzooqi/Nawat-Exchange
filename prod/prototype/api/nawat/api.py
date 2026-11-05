"""Nawat API (architecture Section C, interface I1). Every write is one transaction.

    uvicorn nawat.api:app
"""
import hashlib
import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import backends as be
from .config import settings
from .db import apply_schema, audit, pool
from .drafts import LABEL_ORDER, load_rows, load_verdicts, refresh_hash, summarize
from .seed import check_password, seed
from .snapshot import snapshot

COOKIE = "nawat_session"


@asynccontextmanager
async def lifespan(_app):
    apply_schema()
    with pool().connection() as c:
        seed(c)
    snapshot()      # load and index the profiles once
    yield


app = FastAPI(title="Nawat API", docs_url="/v1/docs", openapi_url="/v1/openapi.json", lifespan=lifespan)


# ---------- auth ----------

def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with pool().connection() as c:
            u = c.execute("""SELECT u.user_id, u.email, u.display_name, u.role FROM session s
                             JOIN app_user u USING (user_id) WHERE s.token = %s AND s.expires_at > now()""",
                          (token,)).fetchone()
            if u:
                return u
    raise HTTPException(401, "Please sign in")


def role(*allowed):
    def dep(user=Depends(current_user)):
        if user["role"] not in allowed:
            raise HTTPException(403, f"Only {' or '.join(allowed)} can do this")
        return user
    return dep


class Login(BaseModel):
    email: str
    password: str


@app.post("/v1/login")
def login(body: Login, response: Response):
    with pool().connection() as c:
        u = c.execute("SELECT * FROM app_user WHERE email = %s", (body.email.strip().lower(),)).fetchone()
        if not u or not check_password(body.password, u["password_hash"]):
            raise HTTPException(401, "Wrong email or password")
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO session VALUES (%s, %s, %s)",
                  (token, u["user_id"], datetime.now(timezone.utc) + timedelta(hours=12)))
        audit(c.cursor(), u["email"], "login", f"user/{u['user_id']}")
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure, max_age=12 * 3600)
    return {"user_id": u["user_id"], "email": u["email"], "display_name": u["display_name"], "role": u["role"]}


@app.post("/v1/logout")
def logout(request: Request, response: Response):
    with pool().connection() as c:
        c.execute("DELETE FROM session WHERE token = %s", (request.cookies.get(COOKIE),))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/v1/me")
def me(user=Depends(current_user)):
    return user


# ---------- snapshot: profiles and example briefs ----------

@app.get("/v1/profiles")
def profiles(user=Depends(current_user)):
    s = snapshot()
    return [{"id": pid, "title": s.short_title(pid), "summary": p["summary"], "parts": len(p["components"]),
             "maturity": p.get("maturity", "unknown")}
            for pid, p in sorted(s.profiles.items(), key=lambda kv: int(kv[0][1:]))]


@app.get("/v1/examples")
def examples(user=Depends(current_user)):
    return snapshot().examples


# ---------- initiatives and versions ----------

class NewInitiative(BaseModel):
    title: str = Field(min_length=3, max_length=200)


class Requirement(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    mandatory: bool = True


class NewVersion(BaseModel):
    sector: str = Field(default="", max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    requirements: list[Requirement] = Field(min_length=1, max_length=30)
    example_id: str | None = None


@app.get("/v1/initiatives")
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
                                  WHERE av.initiative_id = i.initiative_id AND a.status <> 'cancelled'
                                  ORDER BY a.created_at DESC LIMIT 1) a ON true
               ORDER BY coalesce(a.created_at, i.created_at) DESC""").fetchall()


class Brief(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    sector: str = Field(default="", max_length=200)
    description: str = Field(min_length=10, max_length=4000)


@app.post("/v1/requirements/propose")
def propose(body: Brief, user=Depends(role("analyst"))):
    """Step 0: the model reads the brief and proposes its requirements. The analyst confirms them."""
    try:
        reqs, server, ms = be.propose_requirements(body.title.strip(), body.sector.strip(), body.description.strip())
    except be.RowFailed as e:
        raise HTTPException(503, str(e))
    with pool().connection() as c:
        audit(c.cursor(), user["email"], "propose_requirements", "brief", {"server": server, "ms": ms, "count": len(reqs)})
    s = snapshot()
    ranked = s.rank(body.title, body.sector, body.description, [{"text": r["text"]} for r in reqs])[:5]
    return {"requirements": reqs, "server": server, "ms": ms,
            "systems": [{"id": pid, "title": s.short_title(pid)} for pid in ranked]}


@app.post("/v1/initiatives", status_code=201)
def create_initiative(body: NewInitiative, user=Depends(role("analyst"))):
    with pool().connection() as c:
        i = c.execute("INSERT INTO initiative (title, created_by) VALUES (%s, %s) RETURNING initiative_id",
                      (body.title.strip(), user["user_id"])).fetchone()
        audit(c.cursor(), user["email"], "create_initiative", f"initiative/{i['initiative_id']}")
        return i


@app.get("/v1/initiatives/{iid}")
def get_initiative(iid: int, user=Depends(current_user)):
    with pool().connection() as c:
        i = c.execute("""SELECT i.*, u.display_name AS owner FROM initiative i JOIN app_user u ON u.user_id = i.created_by
                         WHERE initiative_id = %s""", (iid,)).fetchone()
        if not i:
            raise HTTPException(404, "No such initiative")
        i["versions"] = c.execute("""SELECT iv_id, version, sector, description, requirements, example_id, content_hash, created_at
                                     FROM initiative_version WHERE initiative_id = %s ORDER BY version DESC""",
                                  (iid,)).fetchall()
        i["assessments"] = c.execute(
            """SELECT a.assessment_id, a.status, a.release_id, a.backend, a.created_at, a.finished_at, v.version
               FROM assessment a JOIN initiative_version v USING (iv_id)
               WHERE v.initiative_id = %s ORDER BY a.created_at DESC""", (iid,)).fetchall()
        return i


@app.post("/v1/initiatives/{iid}/versions", status_code=201)
def confirm_version(iid: int, body: NewVersion, user=Depends(role("analyst"))):
    reqs = [{"id": f"R{n}", "text": r.text.strip(), "mandatory": r.mandatory} for n, r in enumerate(body.requirements, 1)]
    content = json.dumps({"sector": body.sector.strip(), "description": body.description.strip(),
                          "requirements": reqs}, sort_keys=True)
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
            (iid, body.sector.strip(), body.description.strip(), Jsonb(reqs), body.example_id, hashlib.sha256(content.encode()).hexdigest(),
             user["user_id"], iid)).fetchone()
        audit(c.cursor(), user["email"], "confirm_version", f"initiative/{iid}", {"version": v["version"]})
        return v


def get_version(c, vid):
    v = c.execute("""SELECT v.*, i.title, i.created_by AS owner_id FROM initiative_version v
                     JOIN initiative i USING (initiative_id) WHERE iv_id = %s""", (vid,)).fetchone()
    if not v:
        raise HTTPException(404, "No such initiative version")
    return v


@app.get("/v1/initiative-versions/{vid}/candidates")
def candidates(vid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        v = get_version(c, vid)
    s = snapshot()
    ranked = s.rank(v["title"], v["sector"], v["description"], v["requirements"])
    return {"proposed": [{"id": pid, "title": s.short_title(pid), "parts": len(s.profiles[pid]["components"]), "rank": n}
                         for n, pid in enumerate(ranked[:5], 1)],
            "requirements": len(v["requirements"]), "initiative_id": v["initiative_id"], "title": v["title"],
            "version": v["version"]}


# ---------- assessments ----------

class NewAssessment(BaseModel):
    initiative_version_id: int
    profile_ids: list[str] = Field(min_length=1, max_length=8)


@app.post("/v1/assessments")
def create_assessment(body: NewAssessment, response: Response, user=Depends(role("analyst"))):
    s = snapshot()
    unknown = [p for p in body.profile_ids if p not in s.profiles]
    if unknown:
        raise HTTPException(400, f"Unknown profiles: {', '.join(unknown)}")
    pids = list(dict.fromkeys(body.profile_ids))
    cand_hash = hashlib.sha256(",".join(sorted(pids)).encode()).hexdigest()[:16]
    with pool().connection() as c:
        v = get_version(c, body.initiative_version_id)
        if v["owner_id"] != user["user_id"]:
            raise HTTPException(403, "Only the analyst who owns this initiative can run it")
        release = c.execute("SELECT release_id FROM release WHERE status = 'active'").fetchone()["release_id"]
        t0 = time.monotonic()
        proposed = s.rank(v["title"], v["sector"], v["description"], v["requirements"])[:5]
        rows = s.build_rows(v["requirements"], pids, v["description"])
        build_ms = int((time.monotonic() - t0) * 1000)
        a = c.execute(
            """INSERT INTO assessment (iv_id, candidate_set_hash, snapshot_id, release_id, backend, rows_total, created_by,
                                       build_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (iv_id, candidate_set_hash, snapshot_id, release_id) DO NOTHING RETURNING assessment_id""",
            (v["iv_id"], cand_hash, s.snapshot_id, release, settings.backend, len(rows), user["user_id"], build_ms)).fetchone()
        if a is None:   # FR3: clicking Run again returns the same job
            a = c.execute("""SELECT assessment_id, status FROM assessment WHERE iv_id = %s AND candidate_set_hash = %s
                             AND snapshot_id = %s AND release_id = %s""",
                          (v["iv_id"], cand_hash, s.snapshot_id, release)).fetchone()
            if a["status"] != "cancelled":
                response.status_code = 200
                return {"assessment_id": a["assessment_id"], "existing": True}
            c.execute("DELETE FROM label_change WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM verdict_change WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM row_result WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM row_plan WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("DELETE FROM assessment_candidate WHERE assessment_id = %s", (a["assessment_id"],))
            c.execute("""UPDATE assessment SET status = 'queued', backend = %s, rows_total = %s, attempts = 0, build_ms = %s,
                         created_at = now(), started_at = NULL, claimed_at = NULL, step1_done_at = NULL,
                         step2_done_at = NULL, finished_at = NULL, content_hash = NULL
                         WHERE assessment_id = %s""", (settings.backend, len(rows), build_ms, a["assessment_id"]))
        aid = a["assessment_id"]
        with c.cursor() as cur:
            cur.executemany("INSERT INTO assessment_candidate VALUES (%s, %s, %s, %s)",
                            [(aid, pid, n, pid not in proposed) for n, pid in enumerate(pids, 1)])
            cur.executemany("INSERT INTO row_plan VALUES (%s, %s, %s)", [(aid, r["row_key"], Jsonb(r)) for r in rows])
            audit(cur, user["email"], "run", f"assessment/{aid}", {"release": release, "backend": settings.backend,
                                                                   "rows": len(rows), "profiles": pids})
    response.status_code = 201
    return {"assessment_id": aid, "existing": False}


def get_assessment_row(c, aid, lock=False):
    a = c.execute(f"""SELECT a.*, v.initiative_id, v.version, v.sector, v.description, v.requirements, i.title,
                             u.display_name AS owner
                      FROM assessment a JOIN initiative_version v USING (iv_id) JOIN initiative i USING (initiative_id)
                      JOIN app_user u ON u.user_id = a.created_by WHERE assessment_id = %s
                      {'FOR UPDATE OF a' if lock else ''}""", (aid,)).fetchone()
    if not a:
        raise HTTPException(404, "No such assessment")
    return a


@app.get("/v1/assessments")
def list_assessments(status: str | None = None, user=Depends(current_user)):
    with pool().connection() as c:
        return c.execute(
            """SELECT a.assessment_id, a.status, a.release_id, a.finished_at, i.title, v.version, u.display_name AS owner
               FROM assessment a JOIN initiative_version v USING (iv_id) JOIN initiative i USING (initiative_id)
               JOIN app_user u ON u.user_id = a.created_by
               WHERE %s::text IS NULL OR a.status = %s ORDER BY a.created_at DESC""", (status, status)).fetchall()


@app.get("/v1/assessments/{aid}")
def get_assessment(aid: int, user=Depends(current_user)):
    with pool().connection() as c:
        a = get_assessment_row(c, aid)
        for k in ("lease_owner", "lease_until"):
            a.pop(k)
        a["candidates"] = c.execute("""SELECT profile_id, rank, added_by_analyst FROM assessment_candidate
                                       WHERE assessment_id = %s ORDER BY rank""", (aid,)).fetchall()
        s = snapshot()
        for cand in a["candidates"]:
            cand["title"] = s.short_title(cand["profile_id"])
        prog = c.execute("""SELECT count(*) AS done, count(*) FILTER (WHERE status = 'failed') AS failed
                            FROM row_result WHERE assessment_id = %s""", (aid,)).fetchone()
        a.update(rows_done=prog["done"], rows_failed=prog["failed"])
        a["reviews"] = c.execute("""SELECT r.decision, r.reason, r.decided_at, u.display_name AS reviewer
                                    FROM review r JOIN app_user u ON u.user_id = r.reviewer_id
                                    WHERE assessment_id = %s ORDER BY decided_at DESC""", (aid,)).fetchall()
        if a["status"] in ("queued", "running", "cancelled"):
            a["rows"] = None
            return a
        rows = load_rows(c.cursor(), aid)
        rows.sort(key=lambda r: (r["requirement_id"], r["status"] != "failed", LABEL_ORDER.get(r["label"], 9),
                                 r["profile_id"], r["component_id"]))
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


@app.get("/v1/assessments/{aid}/rows/{row_key}/reasoning")
def reasoning(aid: int, row_key: str, user=Depends(current_user)):
    with pool().connection() as c:
        r = c.execute("SELECT reasoning, p_yes, tokens_out, endpoint FROM row_result WHERE assessment_id = %s AND row_key = %s",
                      (aid, row_key)).fetchone()
        if not r:
            raise HTTPException(404, "No result for this row")
        return r


@app.post("/v1/assessments/{aid}/cancel")
def cancel(aid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can cancel")
        if a["status"] not in ("queued", "running"):
            raise HTTPException(409, f"Cannot cancel an assessment that is {a['status']}")
        c.execute("UPDATE assessment SET status = 'cancelled', lease_owner = NULL, lease_until = NULL WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "cancel", f"assessment/{aid}")
    return {"ok": True}


class LabelChange(BaseModel):
    label: str
    reason: str = Field(min_length=3, max_length=500)


@app.post("/v1/assessments/{aid}/rows/{row_key}/label")
def change_label(aid: int, row_key: str, body: LabelChange, user=Depends(role("analyst"))):
    if body.label not in be.LABELS:
        raise HTTPException(400, "Unknown label")
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can change labels")
        if a["status"] != "draft":
            raise HTTPException(409, "Labels can only change while the assessment is a draft")
        r = c.execute("SELECT status FROM row_result WHERE assessment_id = %s AND row_key = %s", (aid, row_key)).fetchone()
        if not r:
            raise HTTPException(404, "No such row")
        cur = c.cursor()
        cur.execute("INSERT INTO label_change (assessment_id, row_key, label, reason, changed_by) VALUES (%s, %s, %s, %s, %s)",
                    (aid, row_key, body.label, body.reason.strip(), user["user_id"]))
        h = refresh_hash(cur, aid)
        audit(cur, user["email"], "change_label", f"assessment/{aid}", {"row": row_key, "label": body.label})
    return {"content_hash": h}


class VerdictChange(BaseModel):
    verdict: str
    reason: str = Field(min_length=3, max_length=500)


@app.post("/v1/assessments/{aid}/requirements/{rid}/verdict")
def change_verdict(aid: int, rid: str, body: VerdictChange, user=Depends(role("analyst"))):
    """The analyst corrects the answer for a whole requirement (the screen's "Change the answer")."""
    if body.verdict not in ("reuse", "adapt", "conflict", "unclear", "gap"):
        raise HTTPException(400, "Unknown answer")
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can change answers")
        if a["status"] != "draft":
            raise HTTPException(409, "Answers can only change while the assessment is a draft")
        if rid not in {r["id"] for r in a["requirements"]}:
            raise HTTPException(404, "No such requirement")
        cur = c.cursor()
        cur.execute("""INSERT INTO verdict_change (assessment_id, requirement_id, verdict, reason, changed_by)
                       VALUES (%s, %s, %s, %s, %s)""", (aid, rid, body.verdict, body.reason.strip(), user["user_id"]))
        h = refresh_hash(cur, aid)
        audit(cur, user["email"], "change_answer", f"assessment/{aid}", {"requirement": rid, "answer": body.verdict})
    return {"content_hash": h}


@app.post("/v1/assessments/{aid}/submit")
def submit(aid: int, user=Depends(role("analyst"))):
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] != user["user_id"]:
            raise HTTPException(403, "Only the owner can send this for review")
        if a["status"] not in ("draft", "rejected"):
            raise HTTPException(409, f"Cannot submit an assessment that is {a['status']}")
        c.execute("UPDATE assessment SET status = 'submitted' WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "submit", f"assessment/{aid}", {"content_hash": a["content_hash"]})
    return {"ok": True}


@app.post("/v1/assessments/{aid}/reopen")
def reopen(aid: int, user=Depends(role("analyst"))):
    """After a rejection the analyst can correct labels and send it again."""
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] != user["user_id"] or a["status"] != "rejected":
            raise HTTPException(409, "Only a rejected assessment can be reopened, by its owner")
        c.execute("UPDATE assessment SET status = 'draft' WHERE assessment_id = %s", (aid,))
        audit(c.cursor(), user["email"], "reopen", f"assessment/{aid}")
    return {"ok": True}


class Decision(BaseModel):
    decision: str
    content_hash: str
    reason: str | None = Field(default=None, max_length=1000)


@app.post("/v1/assessments/{aid}/decision")
def decide(aid: int, body: Decision, user=Depends(role("reviewer"))):
    if body.decision not in ("approved", "rejected"):
        raise HTTPException(400, "Decision must be approved or rejected")
    if body.decision == "rejected" and not (body.reason or "").strip():
        raise HTTPException(400, "A reason is required to reject")
    with pool().connection() as c:
        a = get_assessment_row(c, aid, lock=True)
        if a["created_by"] == user["user_id"]:
            raise HTTPException(403, "You cannot approve your own work")
        if a["status"] != "submitted":
            raise HTTPException(409, f"This assessment is {a['status']}, not waiting for review")
        if a["content_hash"] != body.content_hash:
            raise HTTPException(409, "The draft changed after you opened it. Reload it before deciding")
        cur = c.cursor()
        cur.execute("INSERT INTO review (assessment_id, reviewer_id, decision, content_hash, reason) VALUES (%s, %s, %s, %s, %s)",
                    (aid, user["user_id"], body.decision, body.content_hash, body.reason))
        cur.execute("UPDATE assessment SET status = %s WHERE assessment_id = %s", (body.decision, aid))
        if body.decision == "approved":
            cur.execute("""UPDATE assessment SET status = 'superseded'
                           WHERE assessment_id <> %s AND status IN ('approved', 'rejected')
                             AND iv_id IN (SELECT iv_id FROM initiative_version WHERE initiative_id = %s)""",
                        (aid, a["initiative_id"]))
        audit(cur, user["email"], body.decision, f"assessment/{aid}", {"content_hash": body.content_hash})
    return {"ok": True}


# ---------- releases and health (administrator) ----------

def gate_key():
    return "gpu" if settings.backend == "gpu" else "mac"


@app.get("/v1/releases")
def releases(user=Depends(current_user)):
    with pool().connection() as c:
        rel = c.execute("SELECT * FROM release ORDER BY release_id").fetchall()
    return {"releases": rel, "gate_on": gate_key()}


@app.post("/v1/releases/{rid}/promote")
def promote(rid: str, user=Depends(role("admin"))):
    with pool().connection() as c:
        r = c.execute("SELECT * FROM release WHERE release_id = %s FOR UPDATE", (rid,)).fetchone()
        if not r:
            raise HTTPException(404, "No such release")
        if r["status"] == "active":
            raise HTTPException(409, f"{rid} is already live")
        if r["manifest"]["gate"].get(gate_key()) != "passed":
            raise HTTPException(409, f"{rid} has not passed the release check on the {gate_key()}")
        swap(c, rid, user, "promote")
    return {"ok": True}


@app.post("/v1/releases/rollback")
def rollback(user=Depends(role("admin"))):
    """One step back to the previously live release. Not gated: it is the emergency path."""
    with pool().connection() as c:
        prev = c.execute("""SELECT release_id FROM release WHERE status <> 'active'
                            ORDER BY activated_at DESC NULLS LAST, release_id DESC LIMIT 1 FOR UPDATE""").fetchone()
        if not prev:
            raise HTTPException(409, "There is no earlier release to roll back to")
        swap(c, prev["release_id"], user, "rollback")
    return {"ok": True, "live": prev["release_id"]}


def swap(c, rid, user, action):
    old = c.execute("SELECT release_id FROM release WHERE status = 'active' FOR UPDATE").fetchone()
    c.execute("UPDATE release SET status = 'retired' WHERE status = 'active'")
    c.execute("UPDATE release SET status = 'active', activated_at = now() WHERE release_id = %s", (rid,))
    audit(c.cursor(), user["email"], action, f"release/{rid}", {"from": old["release_id"] if old else None})


@app.get("/v1/health")
def health():
    return {"ok": True}


@app.get("/v1/status")
def status(user=Depends(current_user)):
    servers = {name: b.health() for name, b in be.backends().items()}
    with pool().connection() as c:
        week = c.execute(
            """SELECT count(*) AS assessments,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - started_at)) AS median_s,
                      (SELECT count(*) FROM row_result r JOIN assessment a2 USING (assessment_id)
                       WHERE r.status = 'failed' AND a2.created_at > now() - interval '7 days') AS failed_rows
               FROM assessment WHERE finished_at IS NOT NULL AND created_at > now() - interval '7 days'""").fetchone()
        stages = c.execute(
            """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY build_ms / 1000.0) AS build_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM claimed_at - created_at)) AS wait_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM step1_done_at - claimed_at)) AS step1_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM step2_done_at - step1_done_at)) AS step2_s,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - created_at)) AS total_s,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - created_at)) AS total_p95_s
               FROM assessment WHERE finished_at IS NOT NULL AND step2_done_at IS NOT NULL
                 AND created_at > now() - interval '7 days'""").fetchone()
        week["stages"] = stages
        recent = c.execute("SELECT at, actor, action, object FROM audit_log ORDER BY audit_id DESC LIMIT 15").fetchall()
    return {"backend": settings.backend, "servers": servers, "snapshot_id": snapshot().snapshot_id,
            "last_7_days": week, "recent_activity": recent}
