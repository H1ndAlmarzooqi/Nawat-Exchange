"""Assessment worker (architecture Section F): claims a job with SKIP LOCKED, holds a lease
it renews, saves each row the moment it is checked, and finalizes the draft only while it
still holds the lease. Same control logic as Experiment 2, with real rows.

    python -m nawat.worker --id worker-1
"""

import argparse
import logging
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import access, logs
from . import backends as be
from .config import settings
from .db import apply_schema, audit, pool
from .drafts import refresh_hash

log = logging.getLogger("nawat.worker")


class LeaseLost(Exception):
    pass


def give_up_stale(c, me):
    """Jobs whose lease ran out (their worker died) and that have used every try: stop retrying."""
    for r in c.execute(
        """UPDATE assessment SET status = 'failed', lease_owner = NULL, lease_until = NULL,
                  failure = coalesce(failure, 'worker stopped responding') || ' (gave up after ' || attempts || ' tries)'
           WHERE status = 'running' AND lease_until < now() AND attempts >= %s
           RETURNING assessment_id, attempts""",
        (settings.max_attempts,),
    ).fetchall():
        audit(c.cursor(), me, "gave_up", f"assessment/{r['assessment_id']}", {"attempts": r["attempts"]})
        log.warning("assessment %s: gave up after %s tries", r["assessment_id"], r["attempts"])


def claim(me):
    with pool().connection() as c:
        give_up_stale(c, me)
        row = c.execute(
            """UPDATE assessment SET status = 'running', lease_owner = %s, attempts = attempts + 1,
                      lease_until = now() + make_interval(secs => %s), started_at = coalesce(started_at, now()),
                      claimed_at = now()
               WHERE assessment_id = (
                 SELECT assessment_id FROM assessment
                 WHERE status = 'queued' OR (status = 'running' AND lease_until < now() AND attempts < %s)
                 ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
               RETURNING assessment_id, release_id, backend, attempts""",
            (me, settings.lease_seconds, settings.max_attempts),
        ).fetchone()
        if row:
            audit(c.cursor(), me, "claim", f"assessment/{row['assessment_id']}", {"attempt": row["attempts"]})
        return row


def claim_overflow(me, min_position):
    """Mac overflow (nawat.autoscale): take the NEWEST waiting auto job and run it on the Mac, but only
    while at least min_position jobs are waiting, i.e. while that job would finish later on the GPU
    than on the Mac. The job's backend becomes 'mac', so the record says where it really ran."""
    with pool().connection() as c:
        row = c.execute(
            """UPDATE assessment SET status = 'running', backend = 'mac', lease_owner = %s, attempts = attempts + 1,
                      lease_until = now() + make_interval(secs => %s), started_at = coalesce(started_at, now()),
                      claimed_at = now()
               WHERE assessment_id = (
                 SELECT assessment_id FROM assessment WHERE status = 'queued' AND backend = 'auto'
                 ORDER BY created_at DESC LIMIT 1 FOR UPDATE SKIP LOCKED)
                 AND (SELECT count(*) FROM assessment WHERE status = 'queued') >= %s
                 -- only onto an idle Mac: the estimate assumes the Mac starts at once (Experiment 10 sent a
                 -- check while the Mac was busy with two others, and it took 1,175 s instead of ~600 s)
                 AND NOT EXISTS (SELECT 1 FROM assessment WHERE status = 'running' AND backend = 'mac')
               RETURNING assessment_id, release_id, backend, attempts""",
            (me, settings.lease_seconds, min_position),
        ).fetchone()
        if row:
            audit(c.cursor(), me, "overflow_to_mac", f"assessment/{row['assessment_id']}", {"min_position": min_position})
        return row


def holds_lease(c, aid, me, lock=False):
    return c.execute(
        f"""SELECT 1 FROM assessment WHERE assessment_id = %s AND lease_owner = %s
            AND status = 'running' AND lease_until >= now() {"FOR UPDATE" if lock else ""}""",
        (aid, me),
    ).fetchone()


def renew_loop(aid, me, lost: threading.Event):
    while not lost.wait(settings.renew_seconds):
        heartbeat(me)  # a busy worker is alive too: without this, a long Mac job drops it from nawat_workers_alive
        with pool().connection() as c:
            cur = c.execute(
                """UPDATE assessment SET lease_until = now() + make_interval(secs => %s)
                   WHERE assessment_id = %s AND lease_owner = %s AND status = 'running' AND lease_until >= now()""",
                (settings.lease_seconds, aid, me),
            )
            if cur.rowcount == 0:
                lost.set()  # lease expired, or the analyst cancelled the job


def save_row(aid, key, me, result):
    with pool().connection() as c:
        cur = c.execute(
            """INSERT INTO row_result (assessment_id, row_key, status, label, evidence_quote_id, failure, p_yes,
                                       reasoning, endpoint, tokens_out, latency_ms, worker, step1_ms, step2_ms, step1_server)
               SELECT %(aid)s, %(key)s, %(status)s, %(label)s, %(quote)s, %(failure)s, %(p_yes)s,
                      %(reasoning)s, %(endpoint)s, %(tokens)s, %(ms)s, %(me)s, %(s1_ms)s, %(s2_ms)s, %(s1_server)s
               WHERE EXISTS (SELECT 1 FROM assessment WHERE assessment_id = %(aid)s AND lease_owner = %(me)s
                             AND status = 'running' AND lease_until >= now())
               ON CONFLICT (assessment_id, row_key) DO NOTHING""",
            dict(result, aid=aid, key=key, me=me),
        )
        if cur.rowcount == 0 and not holds_lease(c, aid, me):
            raise LeaseLost()


def result(status, **kw):
    base = {
        "status": status,
        "label": None,
        "quote": None,
        "failure": None,
        "p_yes": None,
        "reasoning": None,
        "tokens": None,
        "endpoint": None,
        "ms": None,
        "s1_ms": None,
        "s2_ms": None,
        "s1_server": None,
    }
    base.update(kw)
    return base


def not_permitted(pid):
    lab = access.labels()[pid]
    return f"not permitted: {pid} is restricted to Company {lab['company']}"


def owner_may_see(c, aid):
    """The profiles the person who started this job may see now (their coverage is read fresh)."""
    owner = c.execute(
        "SELECT u.user_id, u.role, u.coverage FROM assessment a JOIN app_user u ON u.user_id = a.created_by WHERE a.assessment_id = %s",
        (aid,),
    ).fetchone()
    return access.visible_profiles(owner)


def recheck_access(c, aid):
    """Second permission check, just before the result is marked ready (proposal Section 9:
    "every piece of evidence in the output is checked again before saving"). A row whose system
    the owner may no longer see loses its label and quote and is marked failed with the reason."""
    allowed = owner_may_see(c, aid)
    rows = c.execute(
        """SELECT r.row_key, p.payload->>'profile_id' AS pid FROM row_result r JOIN row_plan p USING (assessment_id, row_key)
           WHERE r.assessment_id = %s AND r.status = 'ok'""",
        (aid,),
    ).fetchall()
    bad = [r for r in rows if r["pid"] not in allowed]
    for r in bad:
        c.execute(
            """UPDATE row_result SET status = 'failed', label = NULL, evidence_quote_id = NULL, reasoning = NULL, failure = %s
               WHERE assessment_id = %s AND row_key = %s""",
            (not_permitted(r["pid"]), aid, r["row_key"]),
        )
    return len(bad)


def finalize(aid, me):
    with pool().connection() as c, c.transaction():
        if not holds_lease(c, aid, me, lock=True):
            raise LeaseLost()
        withdrawn = recheck_access(c, aid)
        if withdrawn:
            log.warning("assessment %s: %d rows withdrawn, their systems are no longer visible to the owner", aid, withdrawn)
        n = c.execute(
            """SELECT (SELECT count(*) FROM row_plan WHERE assessment_id = %s) -
                                (SELECT count(*) FROM row_result WHERE assessment_id = %s) AS missing""",
            (aid, aid),
        ).fetchone()["missing"]
        if n:
            raise RuntimeError(f"assessment {aid}: {n} rows not saved")
        cur = c.cursor()
        h = refresh_hash(cur, aid)
        cur.execute(
            """UPDATE assessment SET status = 'draft', finished_at = now(), lease_owner = NULL,
                       lease_until = NULL WHERE assessment_id = %s""",
            (aid,),
        )
        audit(cur, me, "draft_ready", f"assessment/{aid}", {"content_hash": h})


def run_job(job, me):
    """Step 1 for every row (batched on the GPU), then step 2 for the rows step 1 kept, as in
    Experiment 3. Each row is saved the moment it is final."""
    aid = job["assessment_id"]
    with pool().connection() as c:
        manifest = c.execute("SELECT manifest FROM release WHERE release_id = %s", (job["release_id"],)).fetchone()["manifest"]
        todo = c.execute(
            """SELECT p.row_key, p.payload FROM row_plan p LEFT JOIN row_result r USING (assessment_id, row_key)
               WHERE p.assessment_id = %s AND r.row_key IS NULL ORDER BY p.row_key""",
            (aid,),
        ).fetchall()
        allowed = owner_may_see(c, aid)
    # first permission check, before any model call: a system the owner may not see never reaches the model
    for r in [r for r in todo if r["payload"]["profile_id"] not in allowed]:
        save_row(aid, r["row_key"], me, result("failed", failure=not_permitted(r["payload"]["profile_id"])))
    todo = [r for r in todo if r["payload"]["profile_id"] in allowed]
    servers = be.route(job["backend"], manifest)
    if not servers:
        # the live release has not passed its release check on any server this job may use
        why = f"release {job['release_id']} has not passed its release check on {' or '.join(be.permitted(job['backend']))}"
        for r in todo:
            save_row(aid, r["row_key"], me, result("failed", failure=why))
        finalize(aid, me)
        log.warning("assessment %s: %s", aid, why)
        return
    with pool().connection() as c:
        c.execute("UPDATE assessment SET servers = %s WHERE assessment_id = %s", (",".join(s.name for s in servers), aid))
    lost = threading.Event()
    renewer = threading.Thread(target=renew_loop, args=(aid, me, lost), daemon=True)
    renewer.start()
    kept = []

    def one_step1(r):
        if lost.is_set():
            raise LeaseLost()
        try:
            p, keep, server, ms = be.run_step1(r["payload"], manifest, servers)
        except be.RowFailed as e:
            return save_row(aid, r["row_key"], me, result("failed", failure=str(e)))
        if keep:
            kept.append((r, p, server, ms))
        else:
            save_row(
                aid,
                r["row_key"],
                me,
                result("ok", label="no_bearing", p_yes=p, reasoning="", tokens=0, endpoint=server, ms=ms, s1_ms=ms, s1_server=server),
            )

    def one_step2(item):
        r, p, s1_server, s1_ms = item
        if lost.is_set():
            raise LeaseLost()
        try:
            label, quote, text, tokens, server, ms = be.run_step2(r["payload"], manifest, servers)
            label, quote = be.check(r["payload"], label, quote, manifest)
            out = result(
                "ok",
                label=label,
                quote=quote,
                p_yes=p,
                reasoning=text,
                tokens=tokens,
                endpoint=server,
                ms=s1_ms + ms,
                s1_ms=s1_ms,
                s2_ms=ms,
                s1_server=s1_server,
            )
        except be.RowFailed as e:
            out = result("failed", failure=str(e), p_yes=p, s1_ms=s1_ms, s1_server=s1_server)
        if lost.is_set():
            raise LeaseLost()
        save_row(aid, r["row_key"], me, out)

    def phase(fn, items, column):
        # each server limits its own calls in flight (LiveBackend.slots), so the pool can be as wide
        # as the widest server
        with ThreadPoolExecutor(max(1, max(settings.concurrency.get(s.name, 8) for s in servers))) as ex:
            for f in [ex.submit(fn, x) for x in items]:
                f.result()
        with pool().connection() as c:
            c.execute(f"UPDATE assessment SET {column} = now() WHERE assessment_id = %s", (aid,))

    try:
        phase(one_step1, todo, "step1_done_at")
        phase(one_step2, kept, "step2_done_at")
        finalize(aid, me)
        log.info(
            "assessment %s: draft ready (%d rows this attempt, %d to step 2, servers %s)",
            aid,
            len(todo),
            len(kept),
            [s.name for s in servers],
        )
    except LeaseLost:
        log.info("assessment %s: lease lost or cancelled, stopping", aid)
    finally:
        lost.set()


def release_after_error(aid, me, error):
    """An unexpected error in a job: put it back in the queue at once (no waiting for the lease to
    run out), or mark it failed if this was its last try. Rows already saved are kept."""
    with pool().connection() as c:
        r = c.execute(
            """UPDATE assessment SET status = CASE WHEN attempts >= %s THEN 'failed' ELSE 'queued' END,
                      failure = %s, lease_owner = NULL, lease_until = NULL
               WHERE assessment_id = %s AND lease_owner = %s AND status = 'running'
               RETURNING status, attempts""",
            (settings.max_attempts, f"{type(error).__name__}: {error}"[:500], aid, me),
        ).fetchone()
        if r:
            audit(c.cursor(), me, "gave_up" if r["status"] == "failed" else "retry", f"assessment/{aid}", {"attempts": r["attempts"]})
        return r["status"] if r else None


def heartbeat(me):
    """Tell monitoring this worker is alive (nawat_workers_alive counts the last 30 s)."""
    with pool().connection() as c:
        c.execute(
            """INSERT INTO worker_heartbeat (worker_id, seen_at) VALUES (%s, now())
               ON CONFLICT (worker_id) DO UPDATE SET seen_at = now()""",
            (me,),
        )


def serve(me, stop=None, take=None):
    """The worker loop. stop: an Event; once set, the worker finishes the job it holds and returns
    (how nawat.autoscale removes a worker without cutting a job). take: how to pick a job
    (default claim; the Mac overflow worker passes its own)."""
    take = take or claim
    last_beat = 0.0
    while not (stop and stop.is_set()):
        if time.monotonic() - last_beat > 10:
            heartbeat(me)
            last_beat = time.monotonic()
        job = take(me)
        if job:
            try:
                run_job(job, me)
            except Exception as e:
                # never let one job kill the worker: retry it, up to NAWAT_MAX_ATTEMPTS tries in all
                status = release_after_error(job["assessment_id"], me, e)
                log.exception("assessment %s: unexpected error (attempt %s), now %s", job["assessment_id"], job["attempts"], status)
                time.sleep(2)
        else:
            time.sleep(0.5)
    log.info("%s stopped", me)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", default=f"worker-{socket.gethostname()}")
    a = ap.parse_args()
    logs.setup()
    apply_schema()
    log.info("%s ready, backend setting %s", a.id, settings.backend)
    serve(a.id)


if __name__ == "__main__":
    main()
