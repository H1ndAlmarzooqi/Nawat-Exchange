"""Sign-in, sign-out and the current user."""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..config import settings
from ..db import audit, pool
from ..deps import COOKIE, current_user
from ..schemas import Login
from ..seed import check_password, is_demo

router = APIRouter()


# sign-in rate limit: after this many wrong passwords in WINDOW, further tries are refused (429)
# until the window has passed, even with the right password. Kept in PostgreSQL so it holds
# across all API processes.
MAX_PER_EMAIL = 5
MAX_PER_ADDRESS = 20
WINDOW_MINUTES = 15


def client_address(request: Request) -> str:
    # Caddy is the only way in (the API port is not published), and it sets X-Forwarded-For
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def too_many_failures(c, email, ip) -> bool:
    r = c.execute(
        """SELECT count(*) FILTER (WHERE email = %s) AS by_email, count(*) FILTER (WHERE ip = %s) AS by_ip
           FROM login_failure WHERE at > now() - make_interval(mins => %s) AND (email = %s OR ip = %s)""",
        (email, ip, WINDOW_MINUTES, email, ip),
    ).fetchone()
    return r["by_email"] >= MAX_PER_EMAIL or r["by_ip"] >= MAX_PER_ADDRESS


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    email, ip = body.email.strip().lower(), client_address(request)
    with pool().connection() as c:
        if too_many_failures(c, email, ip):
            audit(c.cursor(), email, "login_blocked", f"address/{ip}")
            c.commit()
            raise HTTPException(
                429, f"Too many wrong passwords. Try again in {WINDOW_MINUTES} minutes.", headers={"Retry-After": str(WINDOW_MINUTES * 60)}
            )
        u = c.execute("SELECT * FROM app_user WHERE email = %s", (email,)).fetchone()
        demo_off = u is not None and is_demo(email) and not settings.demo_logins
        if not u or demo_off or not check_password(body.password, u["password_hash"]):
            c.execute("INSERT INTO login_failure (email, ip) VALUES (%s, %s)", (email, ip))
            audit(c.cursor(), email, "login_failed", f"address/{ip}")
            c.commit()  # kept although the request fails
            raise HTTPException(401, "Wrong email or password")
        c.execute("DELETE FROM login_failure WHERE email = %s OR at < now() - make_interval(mins => %s)", (email, WINDOW_MINUTES))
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


@router.get("/portal")
def portal():
    """What the sign-in page needs before anyone is signed in: show the demo accounts? the beta consent?"""
    return {"demo_logins": settings.demo_logins, "beta": settings.beta}


@router.get("/me")
def me(user=Depends(current_user)):
    return user
