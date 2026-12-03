"""Load test of a running stack through the portal API, like a browser (standard library only).

Each assessment gets its own NEW initiative from an example brief (B13 unless --briefs says otherwise: its
hand-written requirements and the 5 proposed systems), so jobs never dedupe. N assessments are started at once (alternating analyst@ and
analyst2@), each polled until it leaves queued/running. Per assessment it records the stage times the API
returns (created_at -> claimed_at = queue wait, -> step1_done_at = step 1, -> step2_done_at = step 2,
-> finished_at), failed rows and which server answered each row.

    NAWAT_DEMO_PASSWORD=... python tools/load_test.py --n 5 --tag load5 --out ../exp9_system_gpu
    python tools/load_test.py --n 1 --repeat 3 --tag single ...      # 3 runs of 1 alone, one after another
    python tools/load_test.py --n 20 --briefs mixed --tag mixed20 ...  # 20 different briefs, not B13 twenty times

--briefs: B13 (default, as in Experiments 9 and 10), "mixed" (all example briefs in turn, so prompts differ in
size and content and prefix caching helps less: Initial Implementation feedback point 6), or a comma list of ids.

Writes <out>/<tag>.json (raw) and prints a summary line per run.
"""

import argparse
import concurrent.futures as cf
import http.cookiejar
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

USERS = ["analyst@nawat.test", "analyst2@nawat.test"]


class Portal:
    def __init__(self, base, email, password):
        self.base = base
        tls = ssl._create_unverified_context()  # noqa: S323 (Caddy's local CA)
        self.op = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=tls), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.call("POST", "/login", {"email": email, "password": password})

    def call(self, method, path, body=None):
        req = urllib.request.Request(
            self.base + "/v1" + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.op.open(req, timeout=60) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: HTTP {e.code} {e.read().decode()[:300]}") from None


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def secs(a, b):
    return (ts(b) - ts(a)).total_seconds() if a and b else None


def one(p, ex, tag, k, timeout):
    t0 = time.time()
    # the exact B13 title: the title is part of the BM25 query, so a tag in it could change the 5 proposed systems
    # (Experiment 10 found 3 of 10 checks with a different system). A new initiative per check still avoids dedupe.
    iid = p.call("POST", "/initiatives", {"title": ex["title"]})["initiative_id"]
    v = p.call(
        "POST",
        f"/initiatives/{iid}/versions",
        {
            "sector": ex["sector"],
            "description": ex["description"],
            "example_id": ex["id"],
            "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]],
        },
    )
    pids = [c["id"] for c in p.call("GET", f"/initiative-versions/{v['iv_id']}/candidates")["proposed"]]
    aid = p.call("POST", "/assessments", {"initiative_version_id": v["iv_id"], "profile_ids": pids})["assessment_id"]
    while (s := p.call("GET", f"/assessments/{aid}"))["status"] in ("queued", "running"):
        if time.time() - t0 > timeout:
            break
        time.sleep(2)
    rows = s.get("rows") or []
    endpoints, labels = {}, {}
    for r in rows:
        e = r.get("endpoint") or "(none)"
        endpoints[e] = endpoints.get(e, 0) + 1
        lab = r.get("label") if r.get("status") == "ok" else "failed"
        labels[lab] = labels.get(lab, 0) + 1
    return {
        "assessment_id": aid,
        "brief": ex["id"],
        "requirements": len(ex["requirements"]),
        "status": s["status"],
        "release_id": s.get("release_id"),
        "backend": s.get("backend"),
        "attempts": s.get("attempts"),
        "rows_total": s.get("rows_total"),
        "rows_saved": len(rows),
        "rows_failed": s.get("rows_failed"),
        "failure": s.get("failure"),
        "profiles": pids,
        "client_s": time.time() - t0,
        "total_s": secs(s.get("created_at"), s.get("finished_at")),
        "wait_s": secs(s.get("created_at"), s.get("claimed_at")),
        "step1_s": secs(s.get("claimed_at"), s.get("step1_done_at")),
        "step2_s": secs(s.get("step1_done_at"), s.get("step2_done_at")),
        "save_s": secs(s.get("step2_done_at"), s.get("finished_at")),
        "build_ms": s.get("build_ms"),
        "endpoints": endpoints,
        "labels": labels,
        "times": {k: s.get(k) for k in ("created_at", "claimed_at", "step1_done_at", "step2_done_at", "finished_at")},
        # per row, for comparing answers between setups and for the token counts (Experiment 10)
        "rows": [
            {k: r.get(k) for k in ("row_key", "profile_id", "status", "label", "endpoint", "tokens_out", "latency_ms", "p_yes")}
            for r in rows
        ],
    }


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def summary(res, wall):
    med = lambda k: pct([r[k] for r in res], 0.5)  # noqa: E731
    eps = {}
    for r in res:
        for e, n in r["endpoints"].items():
            eps[e] = eps.get(e, 0) + n
    return {
        "n": len(res),
        "draft": sum(r["status"] == "draft" for r in res),
        "failed": sum(r["status"] == "failed" for r in res),
        "other": sorted({r["status"] for r in res} - {"draft", "failed"}),
        "total_p50_s": pct([r["total_s"] for r in res], 0.5),
        "total_p95_s": pct([r["total_s"] for r in res], 0.95),
        "wait_p50_s": med("wait_s"),
        "step1_p50_s": med("step1_s"),
        "step2_p50_s": med("step2_s"),
        "rows_failed": sum(r["rows_failed"] or 0 for r in res),
        "rows_missing": sum((r["rows_total"] or 0) - r["rows_saved"] for r in res),
        "endpoints": eps,
        "wall_s": round(wall, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="https://localhost:8443")
    ap.add_argument("--n", type=int, default=1, help="assessments started at once")
    ap.add_argument("--repeat", type=int, default=1, help="runs one after another")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", default="../exp9_system_gpu")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--briefs", default="B13", help='B13, "mixed" (every example brief in turn) or a comma list of ids')
    a = ap.parse_args()
    pw = os.environ.get("NAWAT_DEMO_PASSWORD") or sys.exit("set NAWAT_DEMO_PASSWORD")
    portals = [Portal(a.base, USERS[k % 2], pw) for k in range(min(a.n, 2))]
    examples = {e["id"]: e for e in portals[0].call("GET", "/examples")}
    ids = list(examples) if a.briefs == "mixed" else [b.strip() for b in a.briefs.split(",")]
    briefs = [examples[i] for i in ids]
    runs = []
    for rep in range(a.repeat):
        t0 = time.time()
        with cf.ThreadPoolExecutor(a.n) as pool:
            futs = [
                pool.submit(one, portals[k % len(portals)], briefs[k % len(briefs)], f"{a.tag}.{rep}", k, a.timeout) for k in range(a.n)
            ]
            res = [f.result() for f in futs]
        s = summary(res, time.time() - t0)
        runs.append({"run": rep, "started": datetime.now().astimezone().isoformat(), "summary": s, "assessments": res})
        print(f"{a.tag} run {rep}: " + json.dumps(s), flush=True)
        # saved after every run, so a run lost later (VPN drop, Experiment 11) does not lose the earlier ones
        os.makedirs(a.out, exist_ok=True)
        path = os.path.join(a.out, f"{a.tag}.json")
        with open(path, "w") as f:
            json.dump({"tag": a.tag, "n": a.n, "repeat": a.repeat, "base": a.base, "briefs": ids, "runs": runs}, f, indent=1)
    print("saved", path)


if __name__ == "__main__":
    main()
