"""Sign-in, sign-out and the current user."""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..config import settings
from ..db import audit, pool
from ..deps import COOKIE, current_user
from ..schemas import Login
from ..seed import check_password

router = APIRouter()


@router.post("/login")
def login(body: Login, response: Response):
    with pool().connection() as c:
        u = c.execute("SELECT * FROM app_user WHERE email = %s", (body.email.strip().lower(),)).fetchone()
        if not u or not check_password(body.password, u["password_hash"]):
            raise HTTPException(401, "Wrong email or password")
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO session VALUES (%s, %s, %s)", (token, u["user_id"], datetime.now(UTC) + timedelta(hours=12)))
        audit(c.cursor(), u["email"], "login", f"user/{u['user_id']}")
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure, max_age=12 * 3600)
    return {"user_id": u["user_id"], "email": u["email"], "display_name": u["display_name"], "role": u["role"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    with pool().connection() as c:
        c.execute("DELETE FROM session WHERE token = %s", (request.cookies.get(COOKIE),))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return user
