"""Nawat job worker, reduced to its control logic: claim with SKIP LOCKED, lease
renewal, row-level checkpoints, lease-checked saves, lease-checked finalize.
The model call is a mock (deterministic label, random latency) standing in for
the HTTP call to vLLM."""
import argparse, asyncio, hashlib, os, random, sys
import psycopg
from psycopg_pool import AsyncConnectionPool

DSN = os.environ.get("DSN", "host=/tmp port=5433 user=postgres dbname=postgres")
LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]


def mock_label(row_key):
    return LABELS[int(hashlib.sha256(row_key.encode()).hexdigest(), 16) % len(LABELS)]


class LeaseLost(Exception):
    pass


async def claim(pool, me, lease):
    async with pool.connection() as c:
        cur = await c.execute(
            """UPDATE assessment SET status = 'running', lease_owner = %s,
                      lease_until = clock_timestamp() + make_interval(secs => %s), attempts = attempts + 1
               WHERE assessment_id = (
                 SELECT assessment_id FROM assessment
                 WHERE status = 'queued' OR (status = 'running' AND lease_until < clock_timestamp())
                 ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
               RETURNING assessment_id""", (me, lease))
        row = await cur.fetchone()
        if row:
            await c.execute("INSERT INTO job_event VALUES (%s, %s, 'claim')", (row[0], me))
        return row[0] if row else None


async def renew_loop(pool, aid, me, lease, every, lost: asyncio.Event):
    while not lost.is_set():
        await asyncio.sleep(every)
        async with pool.connection() as c:
            cur = await c.execute(
                """UPDATE assessment SET lease_until = clock_timestamp() + make_interval(secs => %s)
                   WHERE assessment_id = %s AND lease_owner = %s AND status = 'running'
                     AND lease_until >= clock_timestamp()""", (lease, aid, me))
            if cur.rowcount == 0:
                lost.set()


async def save_row(pool, aid, key, label, me):
    async with pool.connection() as c:
        cur = await c.execute(
            """INSERT INTO row_result (assessment_id, row_key, label, worker)
               SELECT %s, %s, %s, %s
               WHERE EXISTS (SELECT 1 FROM assessment WHERE assessment_id = %s AND lease_owner = %s
                             AND status = 'running' AND lease_until >= clock_timestamp())
               ON CONFLICT (assessment_id, row_key) DO NOTHING""", (aid, key, label, me, aid, me))
        if cur.rowcount == 0:
            # either already saved (fine) or we no longer hold the lease (stop)
            ok = await (await c.execute(
                """SELECT 1 FROM assessment WHERE assessment_id = %s AND lease_owner = %s
                   AND status = 'running' AND lease_until >= clock_timestamp()""", (aid, me))).fetchone()
            if not ok:
                raise LeaseLost()


async def finalize(pool, aid, me):
    async with pool.connection() as c:
        async with c.transaction():
            ok = await (await c.execute(
                """SELECT 1 FROM assessment WHERE assessment_id = %s AND lease_owner = %s
                   AND status = 'running' AND lease_until >= clock_timestamp() FOR UPDATE""", (aid, me))).fetchone()
            if not ok:
                raise LeaseLost()
            rows = await (await c.execute(
                "SELECT row_key, label FROM row_result WHERE assessment_id = %s ORDER BY row_key", (aid,))).fetchall()
            planned = (await (await c.execute(
                "SELECT count(*) FROM row_plan WHERE assessment_id = %s", (aid,))).fetchone())[0]
            if len(rows) != planned:
                raise RuntimeError(f"{aid}: {len(rows)} rows saved, {planned} planned")
            h = hashlib.sha256("\n".join(f"{k}\t{l}" for k, l in rows).encode()).hexdigest()
            await c.execute(
                """UPDATE assessment SET status = 'done', content_hash = %s, finished_at = clock_timestamp(),
                          lease_owner = NULL, lease_until = NULL WHERE assessment_id = %s""", (h, aid))
            await c.execute("INSERT INTO job_event VALUES (%s, %s, 'done')", (aid, me))


async def model_call(pool, aid, key, me, lat):
    async with pool.connection() as c:
        await c.execute("INSERT INTO model_call (assessment_id, row_key, worker) VALUES (%s, %s, %s)", (aid, key, me))
    await asyncio.sleep(random.uniform(*lat))          # stands in for the vLLM request
    return mock_label(key)


async def run_job(pool, aid, me, a):
    lost = asyncio.Event()
    renewer = asyncio.create_task(renew_loop(pool, aid, me, a.lease, a.renew, lost))
    try:
        async with pool.connection() as c:
            todo = [r[0] for r in await (await c.execute(
                """SELECT p.row_key FROM row_plan p
                   LEFT JOIN row_result r USING (assessment_id, row_key)
                   WHERE p.assessment_id = %s AND r.row_key IS NULL ORDER BY p.row_key""", (aid,))).fetchall()]
        sem = asyncio.Semaphore(a.concurrency)

        async def one(key):
            async with sem:
                if lost.is_set():
                    raise LeaseLost()
                label = await model_call(pool, aid, key, me, a.latency)
                if lost.is_set():
                    raise LeaseLost()
                await save_row(pool, aid, key, label, me)

        await asyncio.gather(*(one(k) for k in todo))
        await finalize(pool, aid, me)
    except LeaseLost:
        async with pool.connection() as c:
            await c.execute("INSERT INTO job_event VALUES (%s, %s, 'lease_lost')", (aid, me))
    finally:
        renewer.cancel()


# ---- control design: restart from scratch, no key, no lease check ----
async def run_job_naive(pool, aid, me, a):
    async with pool.connection() as c:
        todo = [r[0] for r in await (await c.execute(
            "SELECT row_key FROM row_plan WHERE assessment_id = %s ORDER BY row_key", (aid,))).fetchall()]
    sem = asyncio.Semaphore(a.concurrency)

    async def one(key):
        async with sem:
            label = await model_call(pool, aid, key, me, a.latency)
            async with pool.connection() as c:
                await c.execute("INSERT INTO row_result_naive (assessment_id, row_key, label, worker) VALUES (%s,%s,%s,%s)",
                                (aid, key, label, me))
    await asyncio.gather(*(one(k) for k in todo))
    async with pool.connection() as c:
        await c.execute("UPDATE assessment SET status='done', finished_at=clock_timestamp() WHERE assessment_id=%s", (aid,))
        await c.execute("INSERT INTO job_event VALUES (%s, %s, 'done')", (aid, me))


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--id", required=True)
    p.add_argument("--lease", type=float, default=60)
    p.add_argument("--renew", type=float, default=20)
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--latency", type=float, nargs=2, default=[0.2, 0.6])
    p.add_argument("--naive", action="store_true")
    a = p.parse_args()
    async with AsyncConnectionPool(DSN, min_size=2, max_size=a.concurrency + 4, kwargs={"autocommit": True}) as pool:
        print(f"{a.id} ready", flush=True)
        while True:
            aid = await claim(pool, a.id, a.lease)
            if not aid:
                await asyncio.sleep(0.2)
                continue
            await (run_job_naive if a.naive else run_job)(pool, aid, a.id, a)


if __name__ == "__main__":
    asyncio.run(main())
