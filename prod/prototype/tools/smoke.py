"""Smoke test of a running stack, through the portal like a browser (standard library only).

Signs in as the analyst, creates an initiative from example brief B13, runs the check, waits for
the draft and checks that every planned row has a result; then checks /v1/health and that
Prometheus scrapes the API. Used by CI on every push and after a deploy:

    NAWAT_DEMO_PASSWORD=... python tools/smoke.py [http://localhost:8080] [--prometheus http://localhost:9090]
"""

import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://localhost:8080")
    ap.add_argument("--prometheus", default="http://localhost:9090")
    ap.add_argument("--timeout", type=float, default=600)
    a = ap.parse_args()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method, path, body=None):
        req = urllib.request.Request(
            a.base + "/v1" + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=30) as r:
            return json.loads(r.read() or b"null")

    t0 = time.time()
    for _ in range(30):  # the stack may still be starting
        try:
            assert call("GET", "/health")["ok"]
            break
        except (urllib.error.URLError, ConnectionError):
            time.sleep(2)
    else:
        sys.exit("FAIL: /v1/health did not answer within 60 s")
    call("POST", "/login", {"email": "analyst@nawat.test", "password": os.environ["NAWAT_DEMO_PASSWORD"]})
    ex = next(e for e in call("GET", "/examples") if e["id"] == "B13")
    iid = call("POST", "/initiatives", {"title": f"{ex['title']} (smoke test {int(t0)})"})["initiative_id"]
    v = call(
        "POST",
        f"/initiatives/{iid}/versions",
        {
            "sector": ex["sector"],
            "description": ex["description"],
            "example_id": "B13",
            "requirements": [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]],
        },
    )
    pids = [c["id"] for c in call("GET", f"/initiative-versions/{v['iv_id']}/candidates")["proposed"]]
    aid = call("POST", "/assessments", {"initiative_version_id": v["iv_id"], "profile_ids": pids})["assessment_id"]
    while (s := call("GET", f"/assessments/{aid}"))["status"] in ("queued", "running"):
        if time.time() - t0 > a.timeout:
            sys.exit(f"FAIL: assessment {aid} still {s['status']} after {a.timeout:.0f} s")
        time.sleep(2)
    assert s["status"] == "draft", f"assessment ended as {s['status']}: {s.get('failure')}"
    assert len(s["rows"]) == s["rows_total"], f"{len(s['rows'])} rows saved of {s['rows_total']}"
    print(f"assessment {aid}: draft with {s['rows_total']} rows, {s['rows_failed']} failed, in {time.time() - t0:.0f} s")

    if a.prometheus:
        deadline = time.time() + 60
        while True:
            with urllib.request.urlopen(a.prometheus + "/api/v1/targets", timeout=10) as r:
                targets = json.load(r)["data"]["activeTargets"]
            api = [t for t in targets if t["labels"]["job"] == "api"]
            if api and api[0]["health"] == "up":
                print("prometheus: api target up")
                break
            if time.time() > deadline:
                sys.exit(f"FAIL: prometheus api target not up: {api}")
            time.sleep(3)
    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    main()
