"""Beta accounts: personal testers from tools/beta_users.py, demo accounts switched off, the consent flags."""

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nawat import seed
from nawat.config import settings
from nawat.db import pool

TOOL = Path(__file__).resolve().parents[2] / "tools" / "beta_users.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("beta_users", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_tool_hash_is_the_api_hash():
    h = load_tool().hash_password("tester-password")
    assert seed.check_password("tester-password", h)
    assert not seed.check_password("wrong", h)


@pytest.mark.parametrize(
    "user, problem",
    [
        ({"email": "analyst@nawat.test", "name": "x", "role": "analyst", "password_hash": "a:b"}, "demo"),
        ({"email": "t@example.org", "name": "x", "role": "owner", "password_hash": "a:b"}, "role"),
        ({"email": "t@example.org", "name": "x", "role": "analyst", "password_hash": "plain"}, "password_hash"),
    ],
)
def test_bad_beta_file_stops_the_api(tmp_path, user, problem):
    f = tmp_path / "users.json"
    f.write_text(json.dumps([user]))
    with pytest.raises(RuntimeError, match=problem):
        seed.beta_users(str(f))


def test_no_file_means_no_testers():
    assert seed.beta_users("") == []


@pytest.fixture
def beta(app, tmp_path):
    """Two testers in a users.json made by the tool, seeded as at API start; settings restored after."""
    tool = load_tool()
    users = [
        {"email": "Tester.One@example.org", "name": "Tester One", "role": "analyst", "password_hash": tool.hash_password("pw-one-123")},
        {"email": "rev@example.org", "name": "Reviewer Two", "role": "reviewer", "password_hash": tool.hash_password("pw-two-456")},
    ]
    f = tmp_path / "users.json"
    f.write_text(json.dumps(users))
    old = settings.beta_users, settings.demo_logins, settings.beta
    settings.beta_users = str(f)
    with pool().connection() as c:
        seed.seed(c)
    yield
    settings.beta_users, settings.demo_logins, settings.beta = old


def sign_in(app, email, pw):
    c = TestClient(app)
    return c, c.post("/v1/login", json={"email": email, "password": pw}, headers={"X-Forwarded-For": "203.0.113.50"})


def test_tester_signs_in_with_own_password_and_role(app, beta):
    c, r = sign_in(app, "tester.one@example.org", "pw-one-123")
    assert r.status_code == 200 and r.json()["role"] == "analyst"
    assert c.get("/v1/me").json()["display_name"] == "Tester One"
    assert sign_in(app, "rev@example.org", "pw-one-123")[1].status_code == 401


def test_demo_accounts_off_refuses_sign_in_and_ends_open_sessions(app, beta):
    demo, r = sign_in(app, "analyst@nawat.test", settings.demo_password)
    assert r.status_code == 200
    settings.demo_logins = False
    assert demo.get("/v1/me").status_code == 401  # an open demo session stops working
    assert sign_in(app, "reviewer@nawat.test", settings.demo_password)[1].status_code == 401
    assert sign_in(app, "rev@example.org", "pw-two-456")[1].status_code == 200  # testers unaffected


def test_portal_flags_need_no_sign_in(app, beta):
    settings.demo_logins, settings.beta = False, True
    assert TestClient(app).get("/v1/portal").json() == {"demo_logins": False, "beta": True}


def test_rerun_with_new_password_replaces_the_old_one(app, beta, tmp_path):
    f = Path(settings.beta_users)
    users = json.loads(f.read_text())
    users[0]["password_hash"] = load_tool().hash_password("pw-new-789")
    f.write_text(json.dumps(users))
    with pool().connection() as c:
        seed.seed(c)
    assert sign_in(app, "tester.one@example.org", "pw-one-123")[1].status_code == 401
    assert sign_in(app, "tester.one@example.org", "pw-new-789")[1].status_code == 200
