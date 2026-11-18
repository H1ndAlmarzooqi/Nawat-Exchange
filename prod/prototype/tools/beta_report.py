"""Beta results from the running stack's database, for the "Beta deployment results and feedback" report.

Counts only personal beta accounts (the demo accounts are left out) from --since onwards. Testers are shown
as T1, T2, ... in order of their first sign-in, never by name. Standard library only; it reads the database
through `docker compose exec db psql`, so run it from prod/prototype on the machine that runs the stack:

    python3 tools/beta_report.py --since 2026-11-19 > beta_results.md

Availability comes from Prometheus (recording rule nawat:probe_availability:ratio_1d) when it is reachable
on --prometheus (default http://localhost:9090); otherwise read it on the Grafana dashboard.
"""

import argparse
import json
import subprocess
import urllib.request

DEMO = "%@nawat.test"


def sql(query):
    out = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "nawat",
            "-d",
            "nawat",
            "-At",
            "-c",
            f"SELECT coalesce(json_agg(t), '[]') FROM ({query}) t",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(out.strip() or "[]")


def availability(url):
    try:
        q = urllib.request.quote("nawat:probe_availability:ratio_1d")
        with urllib.request.urlopen(f"{url}/api/v1/query?query={q}", timeout=5) as r:
            res = json.load(r)["data"]["result"]
        return {x["metric"].get("instance", "?"): float(x["value"][1]) for x in res}
    except Exception as e:  # noqa: BLE001 - optional source; the report says where to look instead
        return f"not reachable ({e.__class__.__name__}); read it on the Grafana dashboard"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="first day of the beta, e.g. 2026-11-19")
    ap.add_argument("--prometheus", default="http://localhost:9090")
    a = ap.parse_args()
    s = a.since.replace("'", "")

    testers = sql(f"""
        SELECT u.user_id, u.role, min(l.at) AS first_login
        FROM app_user u JOIN audit_log l ON l.actor = u.email AND l.action = 'login' AND l.at >= '{s}'
        WHERE u.email NOT LIKE '{DEMO}' GROUP BY u.user_id, u.role ORDER BY first_login""")
    alias = {t["user_id"]: f"T{i}" for i, t in enumerate(testers, 1)}
    ids = ",".join(str(i) for i in alias) or "NULL"

    per = {
        r["uid"]: r
        for r in sql(f"""
        SELECT u.user_id AS uid,
          (SELECT count(*) FROM initiative i WHERE i.created_by = u.user_id AND i.created_at >= '{s}') AS initiatives,
          (SELECT count(*) FROM assessment a WHERE a.created_by = u.user_id AND a.created_at >= '{s}') AS checks_run,
          (SELECT count(*) FROM assessment a WHERE a.created_by = u.user_id AND a.created_at >= '{s}'
             AND a.status IN ('draft','submitted','approved','rejected','superseded')) AS checks_finished,
          (SELECT count(*) FROM assessment a WHERE a.created_by = u.user_id AND a.created_at >= '{s}'
             AND a.status = 'failed') AS checks_failed,
          (SELECT count(*) FROM verdict_change v WHERE v.changed_by = u.user_id AND v.changed_at >= '{s}')
          + (SELECT count(*) FROM label_change c WHERE c.changed_by = u.user_id AND c.changed_at >= '{s}') AS answers_changed,
          (SELECT count(*) FROM review r WHERE r.reviewer_id = u.user_id AND r.decided_at >= '{s}') AS reviews
        FROM app_user u WHERE u.user_id IN ({ids})""")
    }

    total = sql(f"""
        SELECT count(*) AS checks,
          count(*) FILTER (WHERE a.finished_at IS NOT NULL) AS finished,
          count(*) FILTER (WHERE a.status = 'failed') AS failed,
          percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM a.finished_at - a.created_at)) AS median_s,
          percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM a.finished_at - a.created_at)) AS p95_s,
          count(DISTINCT a.backend) AS backends, string_agg(DISTINCT a.backend, ', ') AS backend_list
        FROM assessment a WHERE a.created_by IN ({ids}) AND a.created_at >= '{s}'""")[0]
    reviews = sql(f"""
        SELECT r.decision, count(*) AS n FROM review r JOIN assessment a USING (assessment_id)
        WHERE a.created_by IN ({ids}) AND r.decided_at >= '{s}' GROUP BY r.decision""")
    rev = {r["decision"]: r["n"] for r in reviews}
    failed_rows = sql(f"""
        SELECT count(*) FILTER (WHERE r.status = 'failed') AS failed, count(*) AS total
        FROM row_result r JOIN assessment a USING (assessment_id)
        WHERE a.created_by IN ({ids}) AND a.created_at >= '{s}'""")[0]
    incidents = sql(f"""
        SELECT action, count(*) AS n FROM audit_log
        WHERE at >= '{s}' AND action IN ('gave_up','login_blocked','overflow_to_mac') GROUP BY action ORDER BY action""")

    print(f"# Beta results since {s}\n")
    print(f"Testers who signed in: {len(testers)}\n")
    print("| tester | role | initiatives | checks run | finished | failed | answers changed | reviews |")
    print("|---|---|---|---|---|---|---|---|")
    for t in testers:
        r = per.get(t["user_id"], {})
        print(
            f"| {alias[t['user_id']]} | {t['role']} | {r.get('initiatives', 0)} | {r.get('checks_run', 0)} | "
            f"{r.get('checks_finished', 0)} | {r.get('checks_failed', 0)} | {r.get('answers_changed', 0)} | {r.get('reviews', 0)} |"
        )
    decided = rev.get("approved", 0) + rev.get("rejected", 0)
    rate = f"{rev.get('approved', 0)}/{decided} ({rev.get('approved', 0) / decided:.0%})" if decided else "no reviews yet"
    med = f"{total['median_s']:.0f} s" if total["median_s"] is not None else "-"
    p95 = f"{total['p95_s']:.0f} s" if total["p95_s"] is not None else "-"
    print(f"""
| measure | value |
|---|---|
| checks run / finished / failed | {total["checks"]} / {total["finished"]} / {total["failed"]} |
| time from Run to result, median / p95 | {med} / {p95} |
| model servers used | {total["backend_list"] or "-"} |
| rows that failed | {failed_rows["failed"]} of {failed_rows["total"]} |
| reviewer approval rate (approved / decided) | {rate} |
| incidents in the audit log | {", ".join(f"{i['action']} {i['n']}" for i in incidents) or "none"} |
| availability, last day (Prometheus) | {availability(a.prometheus)} |
""")


if __name__ == "__main__":
    main()
