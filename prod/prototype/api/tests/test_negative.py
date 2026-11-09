"""Negative tests through the API: who may do what, invalid input, wrong order of steps, and a
release that has not passed its check. Runs on a real PostgreSQL in replay mode."""
import pytest
from fastapi.testclient import TestClient
from helpers import b13, drain_queue, login, make_assessment
from psycopg.types.json import Jsonb

from nawat.db import pool

ANALYST, OTHER, REVIEWER, ADMIN = "analyst@nawat.test", "analyst2@nawat.test", "reviewer@nawat.test", "admin@nawat.test"


@pytest.fixture(scope="module")
def users(app):
    return {e: login(app, e) for e in (ANALYST, OTHER, REVIEWER, ADMIN)}


@pytest.fixture(scope="module")
def draft(app, users):
    """One finished B13 assessment in draft, owned by the analyst."""
    _, vid, _, aid = make_assessment(users[ANALYST])
    drain_queue()
    return {"aid": aid, "vid": vid, "hash": users[ANALYST].get(f"/v1/assessments/{aid}").json()["content_hash"]}


# ---------- signing in ----------


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/v1/me"), ("get", "/v1/initiatives"), ("get", "/v1/assessments/1"), ("post", "/v1/assessments"),
     ("post", "/v1/releases/rollback"), ("get", "/v1/status")],
)
def test_every_endpoint_needs_sign_in(app, method, path):
    r = getattr(TestClient(app), method)(path, **({"json": {}} if method == "post" else {}))
    assert r.status_code == 401


@pytest.mark.parametrize(("email", "password"), [(ANALYST, "wrong"), ("nobody@nawat.test", "x"), (ANALYST, "")])
def test_wrong_credentials_are_refused(app, email, password):
    r = TestClient(app).post("/v1/login", json={"email": email, "password": password})
    assert r.status_code == 401 and r.json()["detail"] == "Wrong email or password"


def test_expired_or_forged_session_is_refused(app):
    c = TestClient(app)
    c.cookies.set("nawat_session", "forged-token")
    assert c.get("/v1/me").status_code == 401


# ---------- roles and ownership ----------


def test_reviewer_and_admin_cannot_create_initiatives(users):
    for e in (REVIEWER, ADMIN):
        assert users[e].post("/v1/initiatives", json={"title": "Not mine"}).status_code == 403


def test_only_admin_can_promote_or_roll_back(users):
    for e in (ANALYST, REVIEWER):
        assert users[e].post("/v1/releases/rollback").status_code == 403
        assert users[e].post("/v1/releases/v1/promote").status_code == 403


def test_other_analyst_cannot_touch_my_work(users, draft):
    o, aid = users[OTHER], draft["aid"]
    assert o.post("/v1/assessments", json={"initiative_version_id": draft["vid"], "profile_ids": ["P1"]}).status_code == 403
    assert o.post(f"/v1/assessments/{aid}/requirements/R1/verdict", json={"verdict": "gap", "reason": "mine now"}).status_code == 403
    assert o.post(f"/v1/assessments/{aid}/submit").status_code == 403
    assert o.post(f"/v1/assessments/{aid}/cancel").status_code == 403


def test_analyst_cannot_decide(users, draft):
    r = users[ANALYST].post(f"/v1/assessments/{draft['aid']}/decision", json={"decision": "approved", "content_hash": draft["hash"]})
    assert r.status_code == 403


# ---------- invalid input (HTTP 422 from the schemas, 400/404 from the checks) ----------


@pytest.mark.parametrize(
    "body",
    [
        {"title": "ab"},                       # too short
        {"title": "x" * 201},                  # too long
        {},                                    # missing
        {"title": None},
    ],
)
def test_invalid_initiative_titles(users, body):
    assert users[ANALYST].post("/v1/initiatives", json=body).status_code == 422


def _version(users, **over):
    iid = users[ANALYST].post("/v1/initiatives", json={"title": "Validation test"}).json()["initiative_id"]
    body = {"sector": "Energy", "description": "A brief long enough to pass.", "requirements": [{"text": "Detect leaks"}]}
    body.update(over)
    return users[ANALYST].post(f"/v1/initiatives/{iid}/versions", json=body)


@pytest.mark.parametrize(
    "over",
    [
        {"requirements": []},                                    # at least one requirement
        {"requirements": [{"text": "Req"}] * 31},                # at most 30
        {"requirements": [{"text": "ab"}]},                      # requirement too short
        {"requirements": [{"text": "x" * 501}]},                 # requirement too long
        {"description": "short"},                                # description too short
        {"description": "x" * 4001},                             # description too long
        {"requirements": "Detect leaks"},                        # wrong type
    ],
)
def test_invalid_versions_are_refused(users, over):
    assert _version(users, **over).status_code == 422


def test_unicode_and_arabic_text_is_accepted(users):
    r = _version(users, description="نظام لكشف التسربات في خطوط الأنابيب — pipeline leak detection 🚰",
                 requirements=[{"text": "يكتشف التسرب خلال دقيقة"}, {"text": "Alerts in < 60 s"}])
    assert r.status_code == 201


def test_unknown_and_empty_profile_lists(users, draft):
    a = users[ANALYST]
    r = a.post("/v1/assessments", json={"initiative_version_id": draft["vid"], "profile_ids": ["P999"]})
    assert r.status_code == 400 and "P999" in r.json()["detail"]
    assert a.post("/v1/assessments", json={"initiative_version_id": draft["vid"], "profile_ids": []}).status_code == 422
    assert a.post("/v1/assessments", json={"initiative_version_id": 999999, "profile_ids": ["P1"]}).status_code == 404


def test_missing_things_are_404(users):
    a = users[ANALYST]
    assert a.get("/v1/initiatives/999999").status_code == 404
    assert a.get("/v1/assessments/999999").status_code == 404
    assert a.post("/v1/initiatives/999999/versions", json={"description": "A long enough brief.", "requirements": [{"text": "abc"}]}).status_code == 404


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("requirements/R1/verdict", {"verdict": "maybe", "reason": "because"}),
        ("requirements/R1/verdict", {"verdict": "gap", "reason": "ab"}),            # reason too short
        ("requirements/R1/verdict", {"verdict": "gap"}),                            # reason missing
        ("decision", {"decision": "perhaps", "content_hash": "x"}),
    ],
)
def test_invalid_corrections_and_decisions(users, draft, path, body):
    who = REVIEWER if path == "decision" else ANALYST
    assert users[who].post(f"/v1/assessments/{draft['aid']}/{path}", json=body).status_code == 422


def test_answer_for_unknown_requirement_is_404(users, draft):
    r = users[ANALYST].post(f"/v1/assessments/{draft['aid']}/requirements/R99/verdict", json={"verdict": "gap", "reason": "no such"})
    assert r.status_code == 404


# ---------- steps in the wrong order ----------


def test_review_steps_must_happen_in_order(users, draft):
    a, rv, aid = users[ANALYST], users[REVIEWER], draft["aid"]
    # a reviewer cannot decide on a draft that was never sent
    assert rv.post(f"/v1/assessments/{aid}/decision", json={"decision": "approved", "content_hash": draft["hash"]}).status_code == 409
    assert a.post(f"/v1/assessments/{aid}/reopen").status_code == 409        # only a rejected one can be reopened
    assert a.post(f"/v1/assessments/{aid}/submit").status_code == 200
    assert a.post(f"/v1/assessments/{aid}/submit").status_code == 409        # not twice
    # once submitted, answers are frozen
    assert a.post(f"/v1/assessments/{aid}/requirements/R1/verdict", json={"verdict": "gap", "reason": "late"}).status_code == 409
    # a rejection needs a reason
    r = rv.post(f"/v1/assessments/{aid}/decision", json={"decision": "rejected", "content_hash": draft["hash"], "reason": "  "})
    assert r.status_code == 400
    assert rv.post(f"/v1/assessments/{aid}/decision", json={"decision": "rejected", "content_hash": draft["hash"],
                                                           "reason": "R2 needs a source"}).status_code == 200
    assert a.post(f"/v1/assessments/{aid}/cancel").status_code == 409        # finished work cannot be cancelled
    assert a.post(f"/v1/assessments/{aid}/reopen").status_code == 200


# ---------- releases ----------


def test_a_release_that_failed_its_check_cannot_go_live(users):
    with pool().connection() as c:
        c.execute("INSERT INTO release (release_id, manifest, status) VALUES ('v3-bad', %s, 'candidate') ON CONFLICT DO NOTHING",
                  (Jsonb({"name": "v3-bad", "gate": {"mac": "failed", "gpu": "failed"}}),))
    r = users[ADMIN].post("/v1/releases/v3-bad/promote")
    assert r.status_code == 409 and "has not passed the release check" in r.json()["detail"]
    assert users[ADMIN].post("/v1/releases/v9/promote").status_code == 404
    assert users[ADMIN].post("/v1/releases/v2/promote").status_code == 409      # already live


# ---------- unexpected errors ----------


def test_unexpected_error_returns_json_with_request_id(app, users, monkeypatch):
    from nawat.routes import catalog

    def boom():
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(catalog, "snapshot", boom)
    c = TestClient(app, raise_server_exceptions=False)
    c.cookies = users[ANALYST].cookies
    r = c.get("/v1/profiles", headers={"X-Request-ID": "test-req-1"})
    assert r.status_code == 500
    assert "test-req-1" in r.json()["detail"] and "disk on fire" not in r.text


def test_example_brief_b13_is_loadable(users):
    assert b13(users[ANALYST])["id"] == "B13"
