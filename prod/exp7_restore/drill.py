"""Timed database restore drill on the Nawat prototype (architecture Section K.1, NFR7).

  1. Start the prototype (PostgreSQL, API, 2 workers), create 3 assessments in different
     states: approved after an analyst correction (v2), draft (v2), draft made under v1
     after a rollback (then v2 promoted again).
  2. Record a fingerprint: every assessment's status, content hash, label counts, reviews,
     row counts of every table.
  3. Back up: pg_dump (custom format) to a directory OUTSIDE the database volume
     (stands in for the off-server object store of the nightly backup job).
  4. Create a 4th assessment AFTER the backup (this one should be lost: the 24 h data-loss
     window of a nightly copy).
  5. Disaster: stop everything and delete the database volume. Clock starts.
  6. Restore: new empty volume, pg_restore, start API and workers, health check. Clock stops
     when the service answers and the data checks pass.
  7. Checks: fingerprint identical; 4th assessment gone; approval still bound to the same
     content hash; re-label every row of the 3 assessments with its recorded release and
     compare; log in and run a NEW assessment end to end (ids and sequences still work).

Usage: python drill.py <prototype_dir> <out_dir>
"""
import hashlib
import os
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

PROTO, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
BACKUPS = OUT / "offsite_backups"
BACKUPS.mkdir(exist_ok=True)
HERE = Path(__file__).resolve().parent
PROJECT = "nawatdrill"
API = "http://localhost:18000"
DC = ["docker", "compose", "-p", PROJECT, "-f", str(PROTO / "docker-compose.yml"),
      "-f", str(HERE / "compose.drill.yml")]
log_lines = []


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    log_lines.append(line)


def sh(args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw)


def wait_health(timeout=300):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        try:
            if httpx.get(f"{API}/v1/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError("API did not become healthy")


def wait_db():
    for _ in range(300):
        if subprocess.run(DC + ["exec", "-T", "db", "pg_isready", "-U", "nawat"], capture_output=True).returncode == 0:
            # pg_isready can pass while the entrypoint's temporary server is still up; check a real query
            if subprocess.run(DC + ["exec", "-T", "db", "psql", "-U", "nawat", "-d", "nawat", "-c", "select 1"],
                              capture_output=True).returncode == 0:
                return
        time.sleep(0.5)
    raise RuntimeError("database did not start")


def client(email):
    c = httpx.Client(base_url=API, timeout=30)
    c.post("/v1/login", json={"email": email, "password": os.environ["NAWAT_DEMO_PASSWORD"]}).raise_for_status()
    return c


def make_assessment(analyst):
    ex = next(e for e in analyst.get("/v1/examples").json() if e["id"] == "B13")
    iid = analyst.post("/v1/initiatives", json={"title": ex["title"]}).json()["initiative_id"]
    v = analyst.post(f"/v1/initiatives/{iid}/versions", json={
        "sector": ex["sector"], "description": ex["description"], "example_id": "B13",
        "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]]}).json()
    pids = [c["id"] for c in analyst.get(f"/v1/initiative-versions/{v['iv_id']}/candidates").json()["proposed"]]
    r = analyst.post("/v1/assessments", json={"initiative_version_id": v["iv_id"], "profile_ids": pids})
    r.raise_for_status()
    return r.json()["assessment_id"]


def wait_draft(c, aid, timeout=300):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        a = c.get(f"/v1/assessments/{aid}").json()
        if a["status"] not in ("queued", "running"):
            return a
        time.sleep(0.5)
    raise RuntimeError(f"assessment {aid} did not finish")


TABLES = ["app_user", "session", "initiative", "initiative_version", "release", "assessment",
          "assessment_candidate", "row_plan", "row_result", "label_change", "review", "audit_log"]


def db_fingerprint():
    """Row counts of every table, the review-to-hash bindings, and a digest of every stored row
    result (the model's answers) taken straight from the database."""
    q = lambda sql: sh(DC + ["exec", "-T", "db", "psql", "-U", "nawat", "-d", "nawat", "-tAc", sql]).stdout.strip()
    fp = {"tables": {t: int(q(f"select count(*) from {t}")) for t in TABLES}}
    fp["review_hashes"] = q("select assessment_id||':'||decision||':'||content_hash from review order by review_id").split()
    fp["row_result_digest"] = q("select md5(string_agg(assessment_id||'|'||row_key||'|'||status||'|'||coalesce(label,'')"
                                "||'|'||coalesce(evidence_quote_id,''), ',' order by assessment_id, row_key)) from row_result")
    return fp


def fingerprint(c, aids, db):
    fp = {"assessments": {}, **db}
    for aid in aids:
        a = c.get(f"/v1/assessments/{aid}").json()
        fp["assessments"][aid] = {k: a.get(k) for k in
                                  ("status", "content_hash", "label_counts", "rows_total", "rows_failed", "changes", "release_id")}
        fp["assessments"][aid]["rows_digest"] = hashlib.sha256(
            json.dumps(sorted((r["row_key"], r["label"], r.get("quote_text")) for r in a["rows"])).encode()).hexdigest()[:16]
    return fp


def main():
    results = {}
    log("clean start")
    subprocess.run(DC + ["down", "-v", "--remove-orphans"], capture_output=True)
    sh(DC + ["up", "-d", "--no-build", "db", "api", "worker"])
    wait_health()

    analyst, reviewer, admin = client("analyst@nawat.test"), client("reviewer@nawat.test"), client("admin@nawat.test")

    # 1. three assessments in different states
    a1 = make_assessment(analyst)
    wait_draft(analyst, a1)
    analyst.post(f"/v1/assessments/{a1}/rows/R1|C11.3/label",
                 json={"label": "no_bearing", "reason": "about routing, not extraction"}).raise_for_status()
    analyst.post(f"/v1/assessments/{a1}/submit").raise_for_status()
    h = analyst.get(f"/v1/assessments/{a1}").json()["content_hash"]
    reviewer.post(f"/v1/assessments/{a1}/decision", json={"decision": "approved", "content_hash": h}).raise_for_status()
    a2 = make_assessment(analyst)
    wait_draft(analyst, a2)
    admin.post("/v1/releases/rollback").raise_for_status()          # v1 live
    a3 = make_assessment(analyst)
    wait_draft(analyst, a3)
    admin.post("/v1/releases/v2/promote").raise_for_status()       # v2 live again
    aids = [a1, a2, a3]
    log(f"made assessments {aids}: approved (v2), draft (v2), draft (v1)")

    # optional: fill the database to a realistic size (copies of assessment a2, one per
    # synthetic past assessment) so the restore time is not just that of a tiny database
    scale = int(os.environ.get("DRILL_SCALE", "0"))
    if scale:
        t = time.monotonic()
        sql = f"""
        CREATE TEMP TABLE m AS SELECT g, nextval('assessment_assessment_id_seq') AS new_id FROM generate_series(1, {scale}) g;
        INSERT INTO assessment (assessment_id, iv_id, candidate_set_hash, snapshot_id, release_id, backend, status,
               rows_total, content_hash, created_by, created_at, started_at, finished_at)
          SELECT m.new_id, a.iv_id, a.candidate_set_hash || '-synthetic-' || m.g, a.snapshot_id, a.release_id, a.backend,
                 'draft', a.rows_total, a.content_hash, a.created_by, a.created_at, a.started_at, a.finished_at
          FROM m, assessment a WHERE a.assessment_id = {a2};
        INSERT INTO row_plan SELECT m.new_id, p.row_key, p.payload FROM m, row_plan p WHERE p.assessment_id = {a2};
        INSERT INTO row_result (assessment_id, row_key, status, label, evidence_quote_id, failure, p_yes, reasoning,
               endpoint, tokens_out, latency_ms, worker, saved_at)
          SELECT m.new_id, r.row_key, r.status, r.label, r.evidence_quote_id, r.failure, r.p_yes, r.reasoning,
                 r.endpoint, r.tokens_out, r.latency_ms, r.worker, r.saved_at
          FROM m, row_result r WHERE r.assessment_id = {a2};
        """
        sh(DC + ["exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "nawat", "-d", "nawat"], input=sql)
        size = sh(DC + ["exec", "-T", "db", "psql", "-U", "nawat", "-d", "nawat", "-tAc",
                        "select pg_size_pretty(pg_database_size('nawat'))"]).stdout.strip()
        results["synthetic_assessments"] = scale
        results["database_size"] = size
        log(f"added {scale} synthetic past assessments ({scale * 100} rows) in {time.monotonic() - t:.0f} s; database {size}")

    before = fingerprint(analyst, aids, db_fingerprint())
    (OUT / "fingerprint_before.json").write_text(json.dumps(before, indent=1))

    # 3. nightly backup, copied off the database volume
    t = time.monotonic()
    dump = BACKUPS / "nawat_nightly.dump"
    with open(dump, "wb") as f:
        subprocess.run(DC + ["exec", "-T", "db", "pg_dump", "-U", "nawat", "-d", "nawat", "-Fc"], stdout=f, check=True)
    results["backup_seconds"] = round(time.monotonic() - t, 2)
    results["backup_bytes"] = dump.stat().st_size
    results["backup_sha256"] = hashlib.sha256(dump.read_bytes()).hexdigest()
    log(f"backup {results['backup_bytes']} bytes in {results['backup_seconds']} s")

    # 4. work done after the backup (should be lost)
    a4 = make_assessment(analyst)
    wait_draft(analyst, a4)
    log(f"assessment {a4} made AFTER the backup")

    # 5. disaster
    sh(DC + ["down"])
    vol = f"{PROJECT}_pgdata"
    sh(["docker", "volume", "rm", vol])
    assert subprocess.run(["docker", "volume", "inspect", vol], capture_output=True).returncode != 0
    t0 = time.monotonic()
    log("DISASTER: all containers stopped, database volume deleted. Clock started")

    # 6. restore
    sh(DC + ["up", "-d", "db"])
    wait_db()
    t_db = time.monotonic() - t0
    # check the copy before using it
    assert hashlib.sha256(dump.read_bytes()).hexdigest() == results["backup_sha256"], "backup file changed"
    with open(dump, "rb") as f:
        subprocess.run(DC + ["exec", "-T", "db", "pg_restore", "-U", "nawat", "-d", "nawat", "--no-owner", "--exit-on-error"],
                       stdin=f, check=True, capture_output=True)
    t_restore = time.monotonic() - t0
    sh(DC + ["up", "-d", "--no-build", "api", "worker"])
    wait_health()
    t_up = time.monotonic() - t0

    # 7. checks
    db_after = db_fingerprint()          # counted before anyone logs in again
    analyst = client("analyst@nawat.test")
    after = fingerprint(analyst, aids, db_after)
    (OUT / "fingerprint_after.json").write_text(json.dumps(after, indent=1, default=str))
    t_verified = time.monotonic() - t0
    log(f"service back and data verified after {t_verified:.1f} s")

    checks = {}
    checks["fingerprint_identical"] = json.dumps(before, sort_keys=True, default=str) == json.dumps(after, sort_keys=True, default=str)
    checks["post_backup_assessment_lost"] = analyst.get(f"/v1/assessments/{a4}").status_code == 404
    checks["approval_still_bound_to_same_hash"] = (after["assessments"][a1]["status"] == "approved"
                                                   and any(r.endswith(after["assessments"][a1]["content_hash"]) for r in after["review_hashes"]))
    rep = sh(DC + ["exec", "-T", "-e", "NAWAT_REPLAY_DELAY=0", "api", "python", "-", *map(str, aids)],
             input=(HERE / "replay_check.py").read_text()).stdout
    replay = json.loads(rep.strip().splitlines()[-1])
    checks["replay"] = replay
    checks["replay_all_rows_match"] = all(v["same"] == v["rows"] for v in replay.values())
    a5 = make_assessment(analyst)
    a5d = wait_draft(analyst, a5)
    checks["new_assessment_after_restore"] = {"id": a5, "status": a5d["status"], "rows_total": a5d["rows_total"],
                                              "rows_failed": a5d["rows_failed"], "id_reused_lost_one": a5 == a4}
    log(f"checks: {json.dumps(checks)}")

    results.update({
        "assessments": aids, "lost_assessment": a4,
        "seconds_to_database_ready": round(t_db, 1),
        "seconds_to_data_restored": round(t_restore, 1),
        "seconds_to_service_healthy": round(t_up, 1),
        "seconds_to_verified": round(t_verified, 1),
        "target_seconds": 1800,
        "checks": checks,
        "tables_after": after["tables"],
    })
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=str))
    (OUT / "drill.log").write_text("\n".join(log_lines) + "\n")
    sh(DC + ["down", "-v"])


if __name__ == "__main__":
    main()
