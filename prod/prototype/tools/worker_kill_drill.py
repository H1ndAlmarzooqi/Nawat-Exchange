"""Worker-kill drill on the running compose stack (O4: a dead worker loses no work).

Starts a check of brief B13, waits until a worker is part-way through it, kills that worker
process with SIGKILL (no clean shutdown; the process under the autoscaler, else its container),
then waits for another worker to take the job over when the lease runs out and finish it.
Checks: the draft has exactly one result per planned row, rows saved before the kill were kept
(not redone), and reports how long the takeover took.

Replay mode is too fast to catch mid-run, so slow it down first:
    NAWAT_REPLAY_DELAY=2 docker compose up -d worker
    NAWAT_DEMO_PASSWORD=... python tools/worker_kill_drill.py
"""

import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request
from http.cookiejar import CookieJar

BASE = os.environ.get("NAWAT_URL", "https://localhost:8443") + "/v1"
opener = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),  # Caddy's local CA
    urllib.request.HTTPCookieProcessor(CookieJar()),
)


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    with opener.open(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


def sql(query):
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-U", "nawat", "-d", "nawat", "-tAc", query],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return out.stdout.strip()


def main():
    call("POST", "/login", {"email": "analyst@nawat.test", "password": os.environ["NAWAT_DEMO_PASSWORD"]})
    ex = next(e for e in call("GET", "/examples") if e["id"] == "B13")
    iid = call("POST", "/initiatives", {"title": f"Worker-kill drill {int(time.time())}"})["initiative_id"]
    v = call(
        "POST",
        f"/initiatives/{iid}/versions",
        {"sector": ex["sector"], "description": ex["description"], "example_id": "B13",
         "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]]},
    )  # fmt: skip
    pids = [c["id"] for c in call("GET", f"/initiative-versions/{v['iv_id']}/candidates")["proposed"]]
    aid = call("POST", "/assessments", {"initiative_version_id": v["iv_id"], "profile_ids": pids})["assessment_id"]
    t0 = time.time()
    while True:
        a = call("GET", f"/assessments/{aid}")
        if a["status"] == "running" and a["rows_done"] >= 10:
            break
        if a["status"] not in ("queued", "running"):
            sys.exit(f"finished before the kill ({a['status']}); slow replay down with NAWAT_REPLAY_DELAY=2")
        time.sleep(0.3)
    owner = sql(f"SELECT lease_owner FROM assessment WHERE assessment_id = {aid}")
    before = a["rows_done"]
    if owner.startswith("worker-"):  # fixed workers (python -m nawat.worker): the id is worker-<container hostname>
        subprocess.run(["docker", "kill", owner.removeprefix("worker-")], check=True, capture_output=True)
    else:  # autoscaler: the id is <container hostname>-w<n>; kill that one process (the supervisor starts a new one)
        container = owner.rsplit("-w", 1)[0]
        cmd = f"kill -9 $(cat /tmp/nawat-{owner}.pid)"
        subprocess.run(["docker", "exec", container, "sh", "-c", cmd], check=True, capture_output=True)
    t_kill = time.time()
    print(f"assessment {aid}: killed worker {owner} after {t_kill - t0:.1f} s with {before} of {a['rows_total']} rows saved")

    while (a := call("GET", f"/assessments/{aid}"))["status"] in ("queued", "running"):
        if time.time() - t_kill > 600:
            sys.exit("FAIL: not finished 10 minutes after the kill")
        time.sleep(1)
    t_done = time.time()
    new_owner = sql(f"SELECT actor FROM audit_log WHERE action = 'claim' AND object = 'assessment/{aid}' ORDER BY at DESC LIMIT 1")
    rows = int(sql(f"SELECT count(*) FROM row_result WHERE assessment_id = {aid}"))
    plan = int(sql(f"SELECT count(*) FROM row_plan WHERE assessment_id = {aid}"))
    kept = int(sql(f"SELECT count(*) FROM row_result WHERE assessment_id = {aid} AND worker = '{owner}'"))
    attempts = int(sql(f"SELECT attempts FROM assessment WHERE assessment_id = {aid}"))
    result = {
        "assessment": aid, "status": a["status"], "rows_saved": rows, "rows_planned": plan,
        "rows_kept_from_killed_worker": kept, "rows_before_kill": before, "attempts": attempts,
        "killed": owner, "finished_by": new_owner, "seconds_kill_to_draft": round(t_done - t_kill, 1),
    }  # fmt: skip
    print(json.dumps(result, indent=2))
    assert a["status"] == "draft", a["status"]
    assert rows == plan, "rows lost or saved twice"
    assert kept >= before, "rows saved before the kill were redone"
    assert new_owner != owner and attempts == 2
    print("WORKER-KILL DRILL PASSED")


if __name__ == "__main__":
    main()
