"""Runs inside the api container after the restore. For each stored assessment given on
argv, re-labels every row with its RECORDED release (not the live one) and compares the
answer with the stored model answer (before any analyst correction).
Prints one JSON line."""
import json
import sys

import psycopg
from psycopg.rows import dict_row

from nawat import backends as be
from nawat.config import settings

out = {}
with psycopg.connect(settings.dsn, row_factory=dict_row) as c:
    for aid in map(int, sys.argv[1:]):
        job = c.execute("SELECT release_id, backend FROM assessment WHERE assessment_id = %s", (aid,)).fetchone()
        manifest = c.execute("SELECT manifest FROM release WHERE release_id = %s", (job["release_id"],)).fetchone()["manifest"]
        rows = c.execute("""SELECT p.row_key, p.payload, r.status, r.label, r.evidence_quote_id
                            FROM row_plan p JOIN row_result r USING (assessment_id, row_key)
                            WHERE p.assessment_id = %s ORDER BY p.row_key""", (aid,)).fetchall()
        servers = be.route(job["backend"])
        same = 0
        for r in rows:
            # same two steps as worker.run_job, on the RECORDED release
            try:
                p, keep, _, _ = be.run_step1(r["payload"], manifest, servers)
                if keep:
                    label, quote, *_ = be.run_step2(r["payload"], manifest, servers)
                    label, quote = be.check(r["payload"], label, quote, manifest)
                else:
                    label, quote = "no_bearing", None
                status = "ok"
            except be.RowFailed:
                label, quote, status = None, None, "failed"
            same += (status, label, quote) == (r["status"], r["label"], r["evidence_quote_id"])
        out[aid] = {"release": job["release_id"], "rows": len(rows), "same": same}
print(json.dumps(out))
