"""Fault-injection suite (O4, FR5): hundreds of assessments run through the real worker and
PostgreSQL while the model servers misbehave and workers crash. After every run these must hold:

1. The assessment ends as a draft, or as failed only after it used all its tries.
2. A draft has exactly one saved result for every planned row (none lost, none twice).
3. A row with an "ok" result has the right label: the one the model really gave (the saved
   replay answer). A broken answer is never turned into a label, in particular not "unknown".
4. A row marked failed has a reason, no label, and really had a fault injected.
5. An evidence quote, when kept, exists in that system's profile.

Faults per model call, at a rate drawn per run (0, 5, 20 or 50%): server down, request refused,
no valid JSON, an unknown label, the 1,500-token limit, step 1 without yes/no, a made-up quote,
slow answers. Server set per run: the GPU alone, or auto (GPU, falling back to the Mac; the GPU
health check can fail too). Worker crashes: a crash rate per run (0, 1% or 20% of calls); half
the crashes are handled errors (the job goes back to the queue), half are dead workers (the
lease runs out and another worker takes over).

    pytest -m fault                       (500 runs; NAWAT_FAULT_RUNS to change)
    NAWAT_FAULT_REPORT=fault_report.json  also write the totals
"""

import json
import os
import random
import threading
import time
from collections import Counter

import pytest
from helpers import login, make_assessment

from nawat import backends as be
from nawat import prompts, worker
from nawat.config import settings
from nawat.db import pool

pytestmark = pytest.mark.fault
RUNS = int(os.environ.get("NAWAT_FAULT_RUNS", "500"))


class WorkerCrash(Exception):
    """Something unexpected inside the worker (not a model-server problem)."""


class FaultyServer(be.ReplayBackend):
    """Replay answers (what the model really said) with injected faults."""

    def __init__(self, name, rng, rate, crash_rate):
        self.name, self.rng, self.rate, self.crash_rate = name, rng, rate, crash_rate
        self.lock = threading.Lock()
        self.faulted = set()  # row keys that got at least one fault
        self.injected = Counter()

    def roll(self, row, kinds):
        with self.lock:
            if self.rng.random() < self.crash_rate:
                self.injected["worker_crash"] += 1
                raise WorkerCrash("injected")
            if self.rng.random() >= self.rate:
                return None
            kind = self.rng.choice(kinds)
            self.injected[kind] += 1
            if kind not in ("fake_quote", "slow"):
                self.faulted.add(row["row_key"])
        if kind == "slow":
            time.sleep(0.02)  # answers arrive out of order across the worker's threads
        return kind

    def health(self):
        with self.lock:
            down = self.name == "gpu" and self.rng.random() < self.rate / 2
        return {"up": not down, "detail": "fault suite"}

    def step1(self, row, release):
        kind = self.roll(row, ["down", "refused", "no_yes_no", "slow"])
        if kind == "down":
            raise be.ServerDown(f"{self.name}: injected")
        if kind == "refused":
            raise be.RowFailed(f"{self.name} refused the request: HTTP 400 injected")
        if kind == "no_yes_no":
            raise be.RowFailed("step 1: neither yes nor no among the top 20 tokens")
        saved = self._saved(row, release)
        return saved["p_yes"], saved["step1"] == "yes"

    def step2(self, row, release):
        kind = self.roll(row, ["down", "refused", "garbage", "bad_label", "too_long", "fake_quote", "slow"])
        if kind == "down":
            raise be.ServerDown(f"{self.name}: injected")
        if kind == "refused":
            raise be.RowFailed(f"{self.name} refused the request: HTTP 422 injected")
        if kind == "too_long":
            raise be.TooLong("step 2: the answer hit the 1,500-token limit before giving a label")
        saved = self._saved(row, release)
        if kind == "garbage":
            return "<think>hmm</think> I believe this part is probably fine.", 12
        if kind == "bad_label":
            return '<think>x</think> {"label": "maybe", "evidence": null}', 9
        if kind == "fake_quote":
            label = prompts.parse(saved["reasoning"])["label"]
            return f'<think>x</think> {{"label": "{label}", "evidence": "Q999.z"}}', 9
        return saved["reasoning"], saved["tokens_out"]


def expected_label(row, release):
    saved = be.ReplayBackend()._saved(row, release)
    return prompts.parse(saved["reasoning"])["label"] if saved["step1"] == "yes" else "no_bearing"


@pytest.fixture(scope="module")
def analyst(app):
    return login(app, "analyst@nawat.test")


@pytest.fixture(scope="module")
def profiles(analyst):
    """The systems proposed for B13 (the replay answers cover them)."""
    _, _, pids, aid = make_assessment(analyst)
    with pool().connection() as c:
        c.execute("UPDATE assessment SET status = 'cancelled' WHERE assessment_id = %s", (aid,))
    return pids


def drain_with_crashes(rng, me="w-fault"):
    while job := worker.claim(me):
        try:
            worker.run_job(job, me)
        except WorkerCrash as e:
            if rng.random() < 0.5:
                worker.release_after_error(job["assessment_id"], me, e)  # handled: back in the queue
            else:
                with pool().connection() as c:  # the worker died: its lease runs out
                    c.execute(
                        "UPDATE assessment SET lease_until = now() - interval '1 second' WHERE assessment_id = %s",
                        (job["assessment_id"],),
                    )


def test_fault_injection(analyst, profiles, monkeypatch):
    monkeypatch.setattr(settings, "replay_delay", 0.0)
    totals = Counter()
    injected = Counter()
    for n in range(RUNS):
        rng = random.Random(n)
        rate = rng.choice([0.0, 0.05, 0.2, 0.5])
        crash = rng.choice([0.0, 0.0, 0.01, 0.2])
        mode = rng.choice(["gpu", "auto"])
        servers = {"gpu": FaultyServer("gpu", rng, rate, crash), "mac": FaultyServer("mac", rng, rate, crash)}
        monkeypatch.setattr(be, "backends", lambda s=servers: {"replay": be.ReplayBackend(), **s})
        monkeypatch.setattr(settings, "backend", mode)

        _, _, _, aid = make_assessment(analyst, profiles=[rng.choice(profiles)])
        drain_with_crashes(rng)

        with pool().connection() as c:
            a = c.execute("SELECT status, attempts, release_id FROM assessment WHERE assessment_id = %s", (aid,)).fetchone()
            manifest = c.execute("SELECT manifest FROM release WHERE release_id = %s", (a["release_id"],)).fetchone()["manifest"]
            plan = {r["row_key"]: r["payload"] for r in c.execute("SELECT row_key, payload FROM row_plan WHERE assessment_id = %s", (aid,))}
            results = c.execute("SELECT * FROM row_result WHERE assessment_id = %s", (aid,)).fetchall()

        injected.update(servers["gpu"].injected + servers["mac"].injected)
        ctx = f"run {n} (rate {rate}, crash {crash}, {mode}, assessment {aid})"
        # 1
        assert a["status"] in ("draft", "failed"), ctx
        if a["status"] == "failed":
            assert a["attempts"] == settings.max_attempts, ctx
            totals["assessments_failed_after_all_tries"] += 1
            continue
        totals["assessments_draft"] += 1
        # 2
        assert sorted(r["row_key"] for r in results) == sorted(plan), ctx
        faulted = servers["gpu"].faulted | servers["mac"].faulted
        for r in results:
            row = plan[r["row_key"]]
            if r["status"] == "ok":
                # 3
                assert r["label"] == expected_label(row, manifest), f"{ctx} {r['row_key']}"
                # 5
                assert r["evidence_quote_id"] is None or r["evidence_quote_id"] in row["quotes"], ctx
                totals["rows_ok"] += 1
                totals[f"rows_ok_on_{r['endpoint']}"] += 1
            else:
                # 4
                assert r["status"] == "failed" and r["failure"] and r["label"] is None, ctx
                assert r["row_key"] in faulted, f"{ctx}: {r['row_key']} failed without a fault"
                totals["rows_failed"] += 1

    totals["runs"] = RUNS
    report = {"totals": dict(totals), "faults_injected": dict(injected)}
    print(json.dumps(report, indent=2))
    if path := os.environ.get("NAWAT_FAULT_REPORT"):
        with open(path, "w") as f:
            json.dump(report, f, indent=2)
    assert totals["assessments_draft"] + totals["assessments_failed_after_all_tries"] == RUNS
    assert injected["worker_crash"] > 0 and totals["rows_failed"] > 0 and totals["rows_ok_on_mac"] > 0
