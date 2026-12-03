"""Shared request dependencies: who is signed in, role checks, and loading rows that must exist."""

from fastapi import Depends, HTTPException, Request

from . import access
from .config import settings
from .db import pool
from .seed import is_demo

COOKIE = "nawat_session"


def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with pool().connection() as c:
            u = c.execute(
                """SELECT u.user_id, u.email, u.display_name, u.role, u.coverage FROM session s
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


def get_version(c, vid, user=None):
    """The initiative version; with user, only if that user may see the initiative (access.py)."""
    v = c.execute(
        """SELECT v.*, i.title, i.company, i.created_by AS owner_id FROM initiative_version v
                     JOIN initiative i USING (initiative_id) WHERE iv_id = %s""",
        (vid,),
    ).fetchone()
    if not v:
        raise HTTPException(404, "No such initiative version")
    if user is not None:
        access.require_initiative(user, v["company"], v["owner_id"], "initiative version")
    return v


def get_assessment_row(c, aid, lock=False, user=None):
    """The assessment; with user, only if that user may see its initiative (access.py)."""
    a = c.execute(
        f"""SELECT a.*, v.initiative_id, v.version, v.sector, v.description, v.requirements, i.title, i.company,
                             i.created_by AS owner_id,
                             u.display_name AS owner
                      FROM assessment a JOIN initiative_version v USING (iv_id) JOIN initiative i USING (initiative_id)
                      JOIN app_user u ON u.user_id = a.created_by WHERE assessment_id = %s
                      {"FOR UPDATE OF a" if lock else ""}""",
        (aid,),
    ).fetchone()
    if not a:
        raise HTTPException(404, "No such assessment")
    if user is not None:
        access.require_initiative(user, a["company"], a["owner_id"], "assessment")
    return a
