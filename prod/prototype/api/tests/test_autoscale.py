"""Worker autoscaling and Mac overflow (nawat.autoscale).

Unit tests for the decisions, then real PostgreSQL: the overflow claim, and the supervisor scaling real
worker processes up for a burst of checks and back down once the queue is empty (replay mode)."""

import os
import time

import pytest
from helpers import login, make_assessment

from nawat import autoscale, worker
from nawat.autoscale import Scaler, desired, overflow_position
from nawat.db import pool

ANALYST = "analyst@nawat.test"


# ---------------- decisions ----------------


def test_one_worker_per_check_within_limits():
    assert desired(0, 0, 1, 4) == 1  # never below the minimum
    assert desired(2, 1, 1, 4) == 3
    assert desired(30, 4, 1, 4) == 4  # never above the GPU's limit


def test_scale_up_at_once_down_only_after_quiet_period():
    s = Scaler(1, 8, down_after=60)
    assert s.target(1, 10, 0, now=0) == 8  # burst: straight to the maximum
    assert s.target(8, 0, 2, now=1) == 8  # surplus starts; keep the workers
    assert s.target(8, 0, 2, now=30) == 8
    assert s.target(8, 6, 2, now=40) == 8  # a new burst within the minute resets the clock
    assert s.target(8, 0, 0, now=41) == 8
    assert s.target(8, 0, 0, now=100) == 8  # 59 s of surplus
    assert s.target(8, 0, 0, now=101) == 1  # 60 s: back to the minimum


def test_overflow_position_matches_the_wait():
    # Experiment 9: 4 workers, ~45 s per check on the GPU, ~600 s on the Mac
    p = overflow_position(4, 45, 600)
    assert p == 49
    finish = lambda pos: (-(-pos // 4) + 1) * 45  # noqa: E731  ceil(pos / 4) + 1 rounds of 45 s
    assert finish(p) > 600 >= finish(p - 1)
    assert overflow_position(4, 150, 600) == 13  # a slower GPU sends work to the Mac sooner
    assert overflow_position(8, 45, 600) == 97  # more GPU workers: later
    assert overflow_position(4, 700, 600) == 1  # Mac faster than one GPU check: from the first place
    assert overflow_position(0, 45, 600) == 13  # no GPU worker counts as one


# ---------------- PostgreSQL ----------------


@pytest.fixture(scope="module")
def analyst(app):
    return login(app, ANALYST)


@pytest.fixture(autouse=True)
def empty_queue(request):
    if "analyst" in request.fixturenames:
        with pool().connection() as c:
            c.execute("UPDATE assessment SET status = 'cancelled' WHERE status IN ('queued', 'running')")


def set_auto(*aids):
    with pool().connection() as c:
        c.execute("UPDATE assessment SET backend = 'auto' WHERE assessment_id = ANY(%s)", (list(aids),))


def test_overflow_takes_the_newest_check_only_when_the_queue_is_long(analyst):
    *_, a1 = make_assessment(analyst, profiles=["P11"])
    *_, a2 = make_assessment(analyst, profiles=["P12"])
    *_, a3 = make_assessment(analyst, profiles=["P13"])
    set_auto(a1, a2, a3)
    assert worker.claim_overflow("w-mac", 4) is None  # 3 waiting: the GPU is sooner
    job = worker.claim_overflow("w-mac", 3)
    assert job["assessment_id"] == a3 and job["backend"] == "mac"  # the last in line, now marked as a Mac job
    assert worker.claim_overflow("w-mac", 3) is None  # 2 left waiting
    assert worker.claim("w-gpu")["assessment_id"] == a1  # the GPU workers still go first-come first-served
    with pool().connection() as c:
        n = c.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'overflow_to_mac' AND object = %s", (f"assessment/{a3}",))
        assert n.fetchone()["n"] == 1


def test_overflow_leaves_non_auto_checks_alone(analyst):
    *_, a1 = make_assessment(analyst, profiles=["P11"])  # backend replay (a fixed backend)
    assert worker.claim_overflow("w-mac", 1) is None
    assert worker.claim("w-gpu")["assessment_id"] == a1


def test_overflow_check_runs_on_the_mac(analyst, monkeypatch):
    *_, aid = make_assessment(analyst, profiles=["P11"])
    set_auto(aid)
    job = worker.claim_overflow("w-mac", 1)
    seen = []
    monkeypatch.setattr(worker.be, "route", lambda backend, manifest=None: seen.append(backend) or [worker.be.backends()["replay"]])
    worker.run_job(job, "w-mac")
    assert seen == ["mac"]


def wait_for(cond, timeout, every=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(every)
    return False


def statuses(aids):
    with pool().connection() as c:
        rows = c.execute("SELECT status FROM assessment WHERE assessment_id = ANY(%s)", (aids,)).fetchall()
    return [r["status"] for r in rows]


def test_supervisor_scales_up_for_a_burst_and_back_down(analyst, app, monkeypatch):
    """6 checks at once: the supervisor goes from 1 to 3 workers (its maximum), every check finishes,
    then it returns to 1 worker once the queue has been empty for the quiet period."""
    monkeypatch.setitem(os.environ, "NAWAT_REPLAY_DELAY", "0.3")  # worker processes read it at start: ~2-4 s a check
    sup = autoscale.Supervisor(lo=1, hi=3, down_after=1.0, overflow=False, prefix="t-scale")
    try:
        assert sup.tick() == 1
        second = login(app, "analyst2@nawat.test")  # at most 5 waiting per person
        aids = [make_assessment((analyst, second)[k % 2], profiles=[p])[3] for k, p in enumerate(("P1", "P2", "P10", "P11", "P12", "P24"))]
        counts = [sup.tick()]
        assert counts[0] == 3
        assert wait_for(lambda: (counts.append(sup.tick()), all(s == "draft" for s in statuses(aids)))[1], timeout=120)
        assert max(counts) == 3  # never above the maximum
        assert wait_for(lambda: sup.tick() == 1, timeout=30)
        with pool().connection() as c:
            acts = [
                r["action"]
                for r in c.execute("SELECT action FROM audit_log WHERE actor = 't-scale-autoscale' ORDER BY audit_id").fetchall()
            ]
        assert acts[0] == "scale_up" and "scale_down" in acts
        # the drained workers exit on their own
        assert wait_for(lambda: (sup.tick(), not sup.draining)[1], timeout=30)
        with pool().connection() as c:  # the checks were shared between several worker processes
            workers = c.execute(
                "SELECT count(DISTINCT actor) AS n FROM audit_log WHERE action = 'claim' AND object = ANY(%s)",
                ([f"assessment/{a}" for a in aids],),
            ).fetchone()["n"]
        assert workers >= 2
    finally:
        sup.shutdown()


def test_supervisor_replaces_a_dead_worker(analyst):
    sup = autoscale.Supervisor(lo=2, hi=2, down_after=60, overflow=False, prefix="t-dead")
    try:
        sup.tick()
        first = list(sup.workers)
        p, _ = sup.workers[first[0]]
        p.kill()
        p.join(5)
        sup.tick()
        assert len(sup.workers) == 2 and first[0] not in sup.workers
    finally:
        sup.shutdown()


def test_overflow_worker_uses_live_estimates_and_skips_when_gpu_is_down(analyst, monkeypatch):
    aids = [make_assessment(analyst, profiles=[p])[3] for p in ("P11", "P12", "P13")]
    set_auto(*aids)
    from nawat import backends as be

    health = {"up": False}
    monkeypatch.setattr(be.backends()["gpu"], "health", lambda: health)
    times = {"gpu%": 300.0, "mac": 600.0}  # a slow GPU: from place 2 the Mac is sooner with 1 worker
    monkeypatch.setattr(autoscale, "recent_check_seconds", lambda like, default: times[like])
    take = autoscale.overflow_take(lambda: 1)
    assert take("w-mac") is None  # GPU down: the normal workers already use the Mac
    monkeypatch.setattr(autoscale, "ESTIMATE_EVERY", 0)
    health["up"] = True
    job = take("w-mac")
    assert job["assessment_id"] == aids[2] and job["backend"] == "mac"
    times["gpu%"] = 45.0  # GPU fast again: 2 waiting is far below place 13
    assert take("w-mac") is None


def test_overflow_waits_while_the_mac_is_busy(analyst):
    *_, a1 = make_assessment(analyst, profiles=["P11"])
    *_, a2 = make_assessment(analyst, profiles=["P12"])
    set_auto(a1, a2)
    with pool().connection() as c:  # a check already running on the Mac (fallback or overflow)
        c.execute("UPDATE assessment SET status = 'running', backend = 'mac' WHERE assessment_id = %s", (a1,))
    assert worker.claim_overflow("w-mac", 1) is None
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'draft' WHERE assessment_id = %s", (a1,))
    assert worker.claim_overflow("w-mac", 1)["assessment_id"] == a2
