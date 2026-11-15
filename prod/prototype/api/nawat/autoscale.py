"""Worker autoscaling and Mac overflow: one supervisor process per worker container.

    python -m nawat.autoscale

Every NAWAT_SCALE_TICK seconds (default 2) the supervisor reads the job queue and:

- keeps between NAWAT_WORKERS_MIN and NAWAT_WORKERS_MAX worker processes (nawat.worker), one per waiting or
  running check. The maximum is the GPU's limit, not the machine's: past it, checks only slow each other
  down on the GPU (Experiments 7 and 10), so extra checks wait in the queue instead;
- removes workers only after the surplus has lasted NAWAT_SCALE_DOWN_AFTER seconds, and only idle ones. A
  removed worker gets a stop signal and finishes any job it picked up meanwhile, so no job is cut;
- replaces a worker process that died (its job comes back through the lease, as before);
- with the auto backend and NAWAT_OVERFLOW=1, runs one extra "overflow" worker that sends the newest waiting
  check to the Mac model server, but only when that check would finish sooner on the Mac than by waiting
  for the GPU (overflow_position below). The Mac answers one row at a time, so one overflow worker is all
  it can serve.

We do not control the GPU cluster, so this scales what we own (worker processes and the Mac fallback), not
GPU servers. Each change is written to the audit log (scale_up, scale_down, overflow_to_mac).
"""

import logging
import math
import multiprocessing as mp
import os
import signal
import socket
import time

from .config import settings
from .db import apply_schema, audit, pool

log = logging.getLogger("nawat.autoscale")

TICK = float(os.environ.get("NAWAT_SCALE_TICK", "2"))
ESTIMATE_EVERY = 10.0  # seconds between re-reading the time estimates and the GPU health in the overflow worker


# ---------------- decisions (pure functions, unit-tested) ----------------


def desired(waiting, running, lo, hi):
    """One worker per waiting or running check, within [lo, hi]."""
    return max(lo, min(hi, waiting + running))


class Scaler:
    """Scale up at once; scale down only after the surplus has lasted down_after seconds, so a short
    gap between two bursts does not stop and restart workers."""

    def __init__(self, lo, hi, down_after):
        self.lo, self.hi, self.down_after = lo, hi, down_after
        self.surplus_since = None

    def target(self, current, waiting, running, now):
        want = desired(waiting, running, self.lo, self.hi)
        if want >= current:
            self.surplus_since = None
            return want
        if self.surplus_since is None:
            self.surplus_since = now
        if now - self.surplus_since >= self.down_after:
            self.surplus_since = None
            return want
        return current


def overflow_position(gpu_workers, gpu_s, mac_s):
    """The smallest place in the queue from which a check finishes sooner on the Mac.

    With W GPU workers all busy and gpu_s seconds per check, the check in place p starts once ceil(p / W)
    checks ahead of it have finished on its worker, so it is done after about (ceil(p / W) + 1) * gpu_s.
    On a free Mac it is done after mac_s. Example (Experiment 9 numbers): W = 4, 45 s vs 600 s -> place 49.
    """
    w = max(1, gpu_workers)
    x = mac_s / max(gpu_s, 0.001) - 1  # overflow pays once ceil(p / W) > x
    k = max(1, math.floor(x) + 1)
    return (k - 1) * w + 1


# ---------------- reading the queue ----------------


def queue_state():
    """(waiting, running, worker ids that hold a job)."""
    with pool().connection() as c:
        r = c.execute(
            """SELECT count(*) FILTER (WHERE status = 'queued') AS waiting,
                      count(*) FILTER (WHERE status = 'running') AS running,
                      coalesce(array_agg(lease_owner) FILTER (WHERE status = 'running' AND lease_owner IS NOT NULL), '{}') AS busy
               FROM assessment"""
        ).fetchone()
    return r["waiting"], r["running"], set(r["busy"])


def recent_check_seconds(servers_like, default, n=20, min_samples=3):
    """Median seconds from claim to finish of the last n checks (last hour) that ran on these servers."""
    with pool().connection() as c:
        r = c.execute(
            """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s) AS med, count(*) AS n FROM (
                 SELECT extract(epoch FROM finished_at - claimed_at) AS s FROM assessment
                 WHERE finished_at > now() - interval '1 hour' AND claimed_at IS NOT NULL
                   AND status <> 'failed' AND servers LIKE %s
                 ORDER BY finished_at DESC LIMIT %s) x""",
            (servers_like, n),
        ).fetchone()
    return float(r["med"]) if r["n"] >= min_samples else default


# ---------------- worker processes ----------------


def _pidfile(me):
    """/tmp/nawat-<id>.pid inside the container, so the worker-kill drill can kill one worker process."""
    try:
        with open(f"/tmp/nawat-{me}.pid", "w") as f:  # noqa: S108  container-local, read only by the drill
            f.write(str(os.getpid()))
    except OSError:
        pass


def _run_worker(me, stop):
    from . import logs, worker

    logs.setup()
    _pidfile(me)
    worker.serve(me, stop)


def overflow_take(workers):
    """The overflow worker's way to pick a job. workers() = the most GPU workers the supervisor runs. Every
    ESTIMATE_EVERY seconds it re-reads the GPU health and the recent check times, and works out the
    place in the queue from which the Mac is sooner (overflow_position)."""
    from . import backends as be
    from . import worker

    state = {"at": -ESTIMATE_EVERY, "pos": None}

    def take(me):
        if time.monotonic() - state["at"] >= ESTIMATE_EVERY:
            state["at"] = time.monotonic()
            if not be.backends()["gpu"].health()["up"]:
                state["pos"] = None  # GPU down: every check goes to the Mac anyway (backends.route)
            else:
                gpu_s = recent_check_seconds("gpu%", settings.gpu_check_s)
                mac_s = recent_check_seconds("mac", settings.mac_check_s)
                pos = overflow_position(workers(), gpu_s, mac_s)
                if pos != state["pos"]:
                    log.info(
                        "overflow: the Mac takes a check from place %d in the queue (GPU %.0f s x %d workers, Mac %.0f s)",
                        pos,
                        gpu_s,
                        workers(),
                        mac_s,
                    )
                state["pos"] = pos
        return worker.claim_overflow(me, state["pos"]) if state["pos"] else None

    return take


def _run_overflow(me, stop, max_workers):
    from . import logs, worker

    logs.setup()
    _pidfile(me)
    # the GPU side's capacity is the MAXIMUM number of workers: the supervisor scales up at once when checks
    # wait, so counting the workers running right now made the Mac take a check at place 14 of the queue while
    # 1 worker was about to become 8 (Experiment 10)
    worker.serve(me, stop, overflow_take(lambda: max_workers))


class Supervisor:
    def __init__(self, lo, hi, down_after, overflow, prefix=None, ctx=None):
        self.ctx = ctx or mp.get_context("spawn")  # fresh processes: no database connection is shared
        self.prefix = prefix or socket.gethostname()
        self.scaler = Scaler(lo, hi, down_after)
        self.overflow = overflow
        self.workers = {}  # id -> (process, stop event), in start order
        self.draining = {}
        self.extra = None  # the overflow worker
        self.n = 0

    def _start(self):
        self.n += 1
        me = f"{self.prefix}-w{self.n}"
        stop = self.ctx.Event()
        p = self.ctx.Process(target=_run_worker, args=(me, stop), name=me, daemon=False)
        p.start()
        self.workers[me] = (p, stop)

    def _event(self, action, detail):
        log.info("%s %s", action, detail)
        with pool().connection() as c:
            audit(c.cursor(), f"{self.prefix}-autoscale", action, "workers", detail)

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        for me, (p, _) in list(self.workers.items()):
            if not p.is_alive():
                log.warning("%s exited (code %s); replacing it", me, p.exitcode)
                del self.workers[me]
        for me, (p, _) in list(self.draining.items()):
            if not p.is_alive():
                del self.draining[me]
        waiting, running, busy = queue_state()
        current = len(self.workers)
        target = self.scaler.target(current, waiting, running, now)
        if target > current:
            for _ in range(target - current):
                self._start()
            if current:  # not the start-up
                self._event("scale_up", {"from": current, "to": target, "waiting": waiting, "running": running})
        elif target < current:
            idle = [me for me in reversed(self.workers) if me not in busy][: current - target]
            for me in idle:
                p, stop = self.workers.pop(me)
                stop.set()
                self.draining[me] = (p, stop)
            if idle:
                self._event("scale_down", {"from": current, "to": len(self.workers), "waiting": waiting, "running": running})
        if self.overflow and (self.extra is None or not self.extra[0].is_alive()):
            stop = self.ctx.Event()
            me = f"{self.prefix}-mac"
            p = self.ctx.Process(target=_run_overflow, args=(me, stop, self.scaler.hi), name=me, daemon=False)
            p.start()
            self.extra = (p, stop)
        return len(self.workers)

    def shutdown(self, timeout=25):
        procs = list(self.workers.values()) + list(self.draining.values()) + ([self.extra] if self.extra else [])
        for _, stop in procs:
            stop.set()
        end = time.monotonic() + timeout
        for p, _ in procs:
            p.join(max(0.1, end - time.monotonic()))
            if p.is_alive():
                p.terminate()  # its job comes back when the lease runs out
        self.workers.clear()
        self.draining.clear()
        self.extra = None


def main():
    from . import logs

    logs.setup()
    apply_schema()
    overflow = settings.overflow and settings.backend == "auto"
    sup = Supervisor(settings.workers_min, settings.workers_max, settings.scale_down_after, overflow)
    log.info(
        "autoscale: %d to %d workers, scale down after %.0f s, Mac overflow %s",
        settings.workers_min,
        settings.workers_max,
        settings.scale_down_after,
        "on" if overflow else "off",
    )
    stopping = []
    signal.signal(signal.SIGTERM, lambda *_: stopping.append(1))
    try:
        while not stopping:
            try:
                sup.tick()
            except Exception:
                log.exception("autoscale tick failed; trying again")
            time.sleep(TICK)
    finally:
        sup.shutdown()


if __name__ == "__main__":
    main()
