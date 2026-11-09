"""Sign-in rate limit: wrong passwords are counted per email and per address, the limit holds
even for the right password, a good sign-in clears the count, and every refusal is audited."""

from fastapi.testclient import TestClient

from nawat.config import settings
from nawat.db import pool
from nawat.routes import auth

REVIEWER = "reviewer@nawat.test"


def attempt(app, email, password, ip="203.0.113.7"):
    return TestClient(app).post("/v1/login", json={"email": email, "password": password}, headers={"X-Forwarded-For": ip})


def test_email_locked_after_five_wrong_passwords(app):
    for _ in range(auth.MAX_PER_EMAIL):
        assert attempt(app, REVIEWER, "guess").status_code == 401
    r = attempt(app, REVIEWER, settings.demo_password)  # right password, still refused
    assert r.status_code == 429
    assert r.headers["Retry-After"] == str(auth.WINDOW_MINUTES * 60)
    # from another address too: the email itself is locked
    assert attempt(app, REVIEWER, settings.demo_password, ip="198.51.100.1").status_code == 429
    with pool().connection() as c:
        n = c.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'login_blocked' AND actor = %s", (REVIEWER,)).fetchone()["n"]
    assert n == 2


def test_window_passing_unlocks_and_success_clears(app):
    with pool().connection() as c:  # the 15 minutes pass
        c.execute("UPDATE login_failure SET at = at - interval '16 minutes'")
    assert attempt(app, REVIEWER, "guess").status_code == 401
    assert attempt(app, REVIEWER, settings.demo_password).status_code == 200
    with pool().connection() as c:
        assert c.execute("SELECT count(*) AS n FROM login_failure WHERE email = %s", (REVIEWER,)).fetchone()["n"] == 0


def test_one_address_trying_many_emails_is_limited(app):
    ip = "192.0.2.99"
    for n in range(auth.MAX_PER_ADDRESS):
        assert attempt(app, f"user{n}@example.com", "x", ip=ip).status_code == 401
    assert attempt(app, "admin@nawat.test", settings.demo_password, ip=ip).status_code == 429
    assert attempt(app, "admin@nawat.test", settings.demo_password, ip="192.0.2.100").status_code == 200
