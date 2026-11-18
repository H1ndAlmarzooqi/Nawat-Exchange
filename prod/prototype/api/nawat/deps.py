"""Shared request dependencies: who is signed in, role checks, and loading rows that must exist."""

from fastapi import Depends, HTTPException, Request

from .config import settings
from .db import pool
from .seed import is_demo

COOKIE = "nawat_session"


def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with pool().connection() as c:
            u = c.execute(
                """SELECT u.user_id, u.email, u.display_name, u.role FROM session s
                             JOIN app_user u USING (user_id) WHERE s.token = %s AND s.expires_at > now()""",
                (token,),
            ).fetchone()
            if u and not (is_demo(u["email"]) and not settings.demo_logins):
                return u
    raise HTTPException(401, "Please sign in")


def role(*allowed):
    def dep(user=Depends(current_user)):
        if user["role"] not in allowed:
            raise HTTPException(403, f"Only {' or '.join(allowed)} can do this")
        return user

    return dep


def get_version(c, vid):
    v = c.execute(
        """SELECT v.*, i.title, i.created_by AS owner_id FROM initiative_version v
                     JOIN initiative i USING (initiative_id) WHERE iv_id = %s""",
        (vid,),
    ).fetchone()
    if not v:
        raise HTTPException(404, "No such initiative version")
    return v


def get_assessment_row(c, aid, lock=False):
    a = c.execute(
        f"""SELECT a.*, v.initiative_id, v.version, v.sector, v.description, v.requirements, i.title,
                             u.display_name AS owner
                      FROM assessment a JOIN initiative_version v USING (iv_id) JOIN initiative i USING (initiative_id)
                      JOIN app_user u ON u.user_id = a.created_by WHERE assessment_id = %s
                      {"FOR UPDATE OF a" if lock else ""}""",
        (aid,),
    ).fetchone()
    if not a:
        raise HTTPException(404, "No such assessment")
    return a
