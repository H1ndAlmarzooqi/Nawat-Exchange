"""A release runs only on the model servers whose release check it passed (feedback point 3), and
promote needs a passed check on every server the deployment may use. Unit tests for the routing and
the gate, plus one integration test: a live release that is not cleared for the job's server fails
every row with its reason instead of running."""

from helpers import drain_queue, login, make_assessment
from psycopg.types.json import Jsonb

from nawat import backends as be
from nawat.config import settings
from nawat.db import pool
from nawat.routes import releases

V1 = {"name": "v1", "gate": {"mac": "passed", "gpu": "not run"}}
V2 = {"name": "v2", "gate": {"mac": "passed", "gpu": "passed"}}


class Server:
    def __init__(self, name):
        self.name = name

    def health(self):
        return {"up": True}


def fake_servers(monkeypatch):
    gpu, mac = Server("gpu"), Server("mac")
    monkeypatch.setattr(be, "backends", lambda: {"gpu": gpu, "mac": mac, "replay": Server("replay")})
    return gpu, mac


def test_a_mac_only_release_never_goes_to_the_gpu(monkeypatch):
    gpu, mac = fake_servers(monkeypatch)
    assert be.route("auto", V1) == [mac]  # even with the GPU up
    assert be.route("gpu", V1) == []  # nowhere to run
    assert be.route("auto", V2) == [gpu, mac]
    assert be.route("auto") == [gpu, mac]  # no release given: unchanged (used for requirement proposals)
    assert [s.name for s in be.route("replay", V1)] == ["replay"]


def test_promote_needs_every_server_the_deployment_may_use(monkeypatch):
    monkeypatch.setattr(settings, "backend", "auto")
    assert releases.gate_keys() == ["gpu", "mac"]
    monkeypatch.setattr(settings, "backend", "gpu")
    assert releases.gate_keys() == ["gpu"]
    monkeypatch.setattr(settings, "backend", "replay")
    assert releases.gate_keys() == ["mac"]


def test_promote_is_refused_in_auto_mode_for_a_mac_only_release(app, monkeypatch):
    admin = login(app, "admin@nawat.test")
    monkeypatch.setattr(settings, "backend", "auto")
    r = admin.post("/v1/releases/v1/promote")
    assert r.status_code == 409 and "has not passed the release check on the gpu" in r.json()["detail"]


def test_a_live_release_not_cleared_for_the_jobs_server_fails_every_row(app, monkeypatch):
    with pool().connection() as c:
        c.execute(
            "INSERT INTO release (release_id, manifest, status) VALUES ('v-gpu-only', %s, 'retired') ON CONFLICT DO NOTHING",
            (Jsonb({**V2, "name": "v-gpu-only", "gate": {"mac": "not run", "gpu": "passed"}}),),
        )
        live = c.execute("SELECT release_id FROM release WHERE status = 'active'").fetchone()["release_id"]
        c.execute("UPDATE release SET status = 'retired' WHERE status = 'active'")
        c.execute("UPDATE release SET status = 'active' WHERE release_id = 'v-gpu-only'")
    try:
        monkeypatch.setattr(settings, "backend", "mac")  # the job may only use the Mac
        *_, aid = make_assessment(login(app, "analyst@nawat.test"), profiles=["P14"])
        drain_queue()
        with pool().connection() as c:
            rows = c.execute("SELECT status, failure FROM row_result WHERE assessment_id = %s", (aid,)).fetchall()
        assert rows and all(r["status"] == "failed" for r in rows)
        assert all("v-gpu-only has not passed its release check on mac" in r["failure"] for r in rows)
    finally:
        with pool().connection() as c:
            c.execute("UPDATE release SET status = 'retired' WHERE status = 'active'")
            c.execute("UPDATE release SET status = 'active' WHERE release_id = %s", (live,))
