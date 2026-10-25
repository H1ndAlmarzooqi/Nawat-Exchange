"""Experiment: does the worker design survive crashes and stalls with no lost,
duplicated or changed rows, and how long does recovery take?

Scenarios
  crash   SIGKILL the worker holding the job when 20-80% of rows are saved;
          a second worker is running, and the killed one is restarted after 1 s
          under a new ID (as Docker's restart policy would)
  stall   SIGSTOP the lease holder for longer than the lease, let the other
          worker take over, then SIGCONT it: it must not write anything more
  naive   the crash scenario against the control design (restart from scratch,
          no unique key, no lease check)
"""
import argparse, hashlib, json, os, random, signal, statistics, subprocess, sys, time
import psycopg

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
DSN = os.environ.get("DSN", "host=/tmp port=5433 user=postgres dbname=postgres")
ROWS = 100


def db():
    return psycopg.connect(DSN, autocommit=True)


def reset():
    with db() as c:
        c.execute(open(os.path.join(HERE, "schema.sql")).read())


def expected_hash(aid):
    sys.path.insert(0, HERE)
    from worker import mock_label
    keys = sorted(f"r{i:03d}" for i in range(ROWS))
    return hashlib.sha256("\n".join(f"{k}\t{mock_label(k)}" for k in keys).encode()).hexdigest()


def submit(aid):
    with db() as c, c.transaction():
        c.execute("INSERT INTO assessment (assessment_id) VALUES (%s)", (aid,))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO row_plan VALUES (%s, %s)", [(aid, f"r{i:03d}") for i in range(ROWS)])


def start(wid, a, naive=False):
    cmd = [PY, os.path.join(HERE, "worker.py"), "--id", wid, "--lease", str(a.lease), "--renew", str(a.renew)]
    if naive:
        cmd.append("--naive")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    p.stdout.readline()          # wait for "ready"
    return p


def q1(sql, args=()):
    with db() as c:
        return c.execute(sql, args).fetchone()


def trial(n, a, scenario):
    aid = f"as_{scenario}_{n:03d}"
    naive = scenario == "naive"
    table = "row_result_naive" if naive else "row_result"
    workers = {"w1": start(f"w1_{n}", a, naive), "w2": start(f"w2_{n}", a, naive)}
    submit(aid)
    target = random.randint(20, 80)
    owner = None
    t_deadline = time.time() + 60
    while time.time() < t_deadline:
        saved = q1(f"SELECT count(*) FROM {table} WHERE assessment_id = %s", (aid,))[0]
        owner = q1("SELECT lease_owner FROM assessment WHERE assessment_id = %s", (aid,))[0]
        if saved >= target and owner:
            break
        time.sleep(0.02)
    victim_key = owner.split("_")[0]
    victim = workers[victim_key]
    saved_at_fault = q1(f"SELECT count(*) FROM {table} WHERE assessment_id = %s", (aid,))[0]
    t_fault = q1("SELECT clock_timestamp()")[0]

    if scenario in ("crash", "naive"):
        victim.send_signal(signal.SIGKILL)
        victim.wait()
        time.sleep(1)
        workers[victim_key + "r"] = start(f"{victim_key}r_{n}", a, naive)
    else:  # stall
        victim.send_signal(signal.SIGSTOP)

    resumed = False
    t_end = time.time() + a.lease * 3 + 60
    while time.time() < t_end:
        st = q1("SELECT status FROM assessment WHERE assessment_id = %s", (aid,))[0]
        if scenario == "stall" and not resumed:
            reclaimed = q1("SELECT count(*) FROM job_event WHERE assessment_id=%s AND event='claim' AND worker<>%s",
                           (aid, owner))[0]
            if reclaimed:
                time.sleep(0.5)                    # let the new owner get going
                victim.send_signal(signal.SIGCONT)
                t_resume = q1("SELECT clock_timestamp()")[0]
                resumed = True
        if st == "done":
            break
        time.sleep(0.05)
    time.sleep(1.5 if scenario != "stall" else 3)  # give a resumed zombie time to try to write

    r = {"trial": n, "scenario": scenario, "saved_at_fault": saved_at_fault}
    r["status"] = q1("SELECT status FROM assessment WHERE assessment_id = %s", (aid,))[0]
    r["rows_stored"] = q1(f"SELECT count(*) FROM {table} WHERE assessment_id = %s", (aid,))[0]
    r["distinct_rows"] = q1(f"SELECT count(DISTINCT row_key) FROM {table} WHERE assessment_id = %s", (aid,))[0]
    r["duplicates"] = r["rows_stored"] - r["distinct_rows"]
    r["missing"] = ROWS - r["distinct_rows"]
    r["model_calls"] = q1("SELECT count(*) FROM model_call WHERE assessment_id = %s", (aid,))[0]
    r["wasted_calls"] = r["model_calls"] - ROWS
    reclaim = q1("""SELECT min(at) FROM job_event WHERE assessment_id = %s AND event = 'claim' AND at > %s""",
                 (aid, t_fault))[0]
    done = q1("SELECT finished_at FROM assessment WHERE assessment_id = %s", (aid,))[0]
    r["reclaim_s"] = round((reclaim - t_fault).total_seconds(), 2) if reclaim else None
    r["recovery_s"] = round((done - t_fault).total_seconds(), 2) if done else None
    if not naive:
        r["hash_ok"] = q1("SELECT content_hash FROM assessment WHERE assessment_id = %s", (aid,))[0] == expected_hash(aid)
        if scenario == "stall":
            r["writes_by_stalled_after_resume"] = q1(
                "SELECT count(*) FROM row_result WHERE assessment_id = %s AND worker = %s AND saved_at > %s",
                (aid, owner, t_resume))[0] if resumed else None
            r["stalled_saw_lease_lost"] = bool(q1(
                "SELECT count(*) FROM job_event WHERE assessment_id=%s AND worker=%s AND event='lease_lost'",
                (aid, owner))[0])
    for p in workers.values():
        if p.poll() is None:
            p.send_signal(signal.SIGCONT)
            p.kill()
            p.wait()
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=["crash", "stall", "naive"], required=True)
    ap.add_argument("--trials", type=int, default=10)
    ap.add_argument("--lease", type=float, default=60)
    ap.add_argument("--renew", type=float, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    random.seed(a.seed)
    reset()
    results = []
    for n in range(a.trials):
        r = trial(n, a, a.scenario)
        print(json.dumps(r), flush=True)
        results.append(r)
    json.dump({"args": vars(a), "results": results}, open(a.out, "w"), indent=1)
    rec = [r["recovery_s"] for r in results if r["recovery_s"] is not None]
    print(f"done={sum(r['status']=='done' for r in results)}/{len(results)} "
          f"duplicates={sum(r['duplicates'] for r in results)} missing={sum(r['missing'] for r in results)} "
          f"recovery median={statistics.median(rec) if rec else None} max={max(rec) if rec else None}")


if __name__ == "__main__":
    main()
