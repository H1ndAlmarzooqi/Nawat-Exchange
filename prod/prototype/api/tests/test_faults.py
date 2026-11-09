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
from collections import Counter, defaultdict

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
        self.kinds = defaultdict(set)  # row key -> the kinds of fault it got

    def roll(self, row, kinds):
        with self.lock:
            if self.rng.random() < self.crash_rate:
                self.injected["worker_crash"] += 1
                raise WorkerCrash("injected")
            if self.rng.random() >= self.rate:
                return None
            kind = self.rng.choice(kinds)
            self.injected[kind] += 1
            self.kinds[row["row_key"]].add(kind)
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


def passing_only(key, servers):
    """The row's only faults were passing ones (server down, slow): retries should recover it."""
    kinds = servers["gpu"].kinds[key] | servers["mac"].kinds[key]
    return "down" in kinds and kinds <= {"down", "slow"}


def one_run(n, analyst, profiles, monkeypatch, rate=None, crash=None):
    """One assessment through the worker with faults; returns the run's counts and its violations."""
    rng = random.Random(n)
    rate = rng.choice([0.0, 0.05, 0.2, 0.5]) if rate is None else rate
    crash = rng.choice([0.0, 0.0, 0.01, 0.2]) if crash is None else crash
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

    totals, bad = Counter(), []
    injected = servers["gpu"].injected + servers["mac"].injected
    ctx = f"run {n} (rate {rate}, crash {crash}, {mode}, assessment {aid})"
    crashed = f"crash_rate_{crash}"
    # 1
    if a["status"] not in ("draft", "failed") or (a["status"] == "failed" and a["attempts"] != settings.max_attempts):
        bad.append(("1_ends_draft_or_failed_after_all_tries", ctx))
    if a["status"] != "draft":
        totals["assessments_failed_after_all_tries"] += 1
        totals[f"runs_{crashed}_failed"] += 1
        return totals, injected, bad
    totals["assessments_draft"] += 1
    totals[f"runs_{crashed}_draft"] += 1
    # 2
    if sorted(r["row_key"] for r in results) != sorted(plan):
        bad.append(("2_every_row_saved_once", ctx))
    faulted = servers["gpu"].faulted | servers["mac"].faulted
    for r in results:
        row = plan[r["row_key"]]
        where = f"{ctx} {r['row_key']}"
        if r["status"] == "ok":
            # 3
            if r["label"] != expected_label(row, manifest):
                bad.append(("3_label_is_what_the_model_said", where))
            # 5
            if r["evidence_quote_id"] is not None and r["evidence_quote_id"] not in row["quotes"]:
                bad.append(("5_quote_exists_in_profile", where))
            totals["rows_ok"] += 1
            if passing_only(r["row_key"], servers):
                totals["rows_passing_faults_only_ok"] += 1
            totals[f"rows_ok_on_{r['endpoint']}"] += 1
        else:
            # 4
            if not (r["status"] == "failed" and r["failure"] and r["label"] is None) or r["row_key"] not in faulted:
                bad.append(("4_failed_row_has_reason_and_a_real_fault", where))
            totals["rows_failed"] += 1
            if passing_only(r["row_key"], servers):
                totals["rows_passing_faults_only_failed"] += 1
    return totals, injected, bad


def test_fault_injection(analyst, profiles, monkeypatch):
    monkeypatch.setattr(settings, "replay_delay", 0.0)
    monkeypatch.setattr(settings, "row_backoff", 0.0)
    totals, injected, violations = Counter(), Counter(), []
    for n in range(RUNS):
        t, i, bad = one_run(n, analyst, profiles, monkeypatch)
        totals.update(t)
        injected.update(i)
        violations += bad

    totals["runs"] = RUNS
    report = {"totals": dict(totals), "faults_injected": dict(injected), "violations": len(violations)}
    print(json.dumps(report, indent=2))
    if path := os.environ.get("NAWAT_FAULT_REPORT"):
        with open(path, "w") as f:
            json.dump(report, f, indent=2)
    assert not violations, violations[:10]
    assert totals["assessments_draft"] + totals["assessments_failed_after_all_tries"] == RUNS
    assert injected["worker_crash"] > 0 and totals["rows_failed"] > 0 and totals["rows_ok_on_mac"] > 0


# ---------- ablation (proposal E2): switch each control off, one at a time ----------
# Each control below exists to keep one of the invariants. Switching it off must make that
# invariant break under the same faults; otherwise the control is not doing anything.


def _unreadable_as_unknown(monkeypatch):
    """Without it: an answer we cannot read is saved as "unknown" instead of a failure."""
    real = prompts.parse
    monkeypatch.setattr(prompts, "parse", lambda text: real(text) or {"label": "unknown", "evidence": None})


def _outage_as_unknown(monkeypatch):
    """Without it: a row no server answered is saved as "unknown" instead of failed."""
    real = be.run_step2

    def run_step2(row, release, servers):
        try:
            return real(row, release, servers)
        except be.RowFailed:
            return "unknown", None, "", 0, servers[0].name, 0

    monkeypatch.setattr(be, "run_step2", run_step2)


def _no_quote_check(monkeypatch):
    """Without it: a quote the model made up is saved as evidence."""
    real = be.check
    monkeypatch.setattr(be, "check", lambda row, label, quote, manifest: (real(row, label, None, manifest)[0], quote))


ABLATIONS = {
    "unreadable answer saved as unknown": (_unreadable_as_unknown, "3_label_is_what_the_model_said"),
    "outage saved as unknown": (_outage_as_unknown, "3_label_is_what_the_model_said"),
    "no check that the quote exists": (_no_quote_check, "5_quote_exists_in_profile"),
}
ABLATION_RUNS = int(os.environ.get("NAWAT_ABLATION_RUNS", "60"))


@pytest.mark.parametrize("control", list(ABLATIONS))
def test_ablation(control, analyst, profiles, monkeypatch):
    monkeypatch.setattr(settings, "replay_delay", 0.0)
    monkeypatch.setattr(settings, "row_backoff", 0.0)
    switch_off, invariant = ABLATIONS[control]
    switch_off(monkeypatch)
    hits = Counter()
    for n in range(ABLATION_RUNS):
        _, _, bad = one_run(10_000 + n, analyst, profiles, monkeypatch, rate=0.5, crash=0.0)
        hits.update(name for name, _ in bad)
    print(json.dumps({"control_off": control, "runs": ABLATION_RUNS, "violations": dict(hits)}))
    if path := os.environ.get("NAWAT_FAULT_REPORT"):
        with open(path.replace(".json", "_ablation.jsonl"), "a") as f:
            f.write(json.dumps({"control_off": control, "runs": ABLATION_RUNS, "violations": dict(hits)}) + "\n")
    assert hits[invariant] > 0, f"switching off '{control}' broke nothing: the control may be dead code"
