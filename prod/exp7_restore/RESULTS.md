# Experiment 7: timed database restore drill

Run on 3 Nov 2026 on the prototype (build as synced on 3 Nov, replay backend, PostgreSQL 16 in Docker), in the cloud sandbox. It answers the professor's tip: "Run one timed database restore drill and report the result alongside your rollback test" (architecture Section K.1, NFR7: restore under 30 minutes, at most 24 hours of data lost).

## What the drill does (`drill.py`)

1. Starts the prototype (PostgreSQL, API, 2 workers) and makes 3 assessments of brief B13 in different states: approved after an analyst correction (v2), draft (v2), and draft made under v1 after a rollback (then v2 promoted again).
2. Records a fingerprint: row counts of all 12 tables, a digest of every stored row answer, which review approved which content hash, and each assessment's status, hash and label counts as the API shows them.
3. Backs up with `pg_dump -Fc` to a folder outside the database volume, and records the file's SHA-256 checksum.
4. Makes a 4th assessment **after** the backup. It should be lost, because a nightly copy can lose up to a day.
5. Disaster: stops every container and deletes the database volume. The clock starts here.
6. Restores: new empty volume, checks the backup's checksum, `pg_restore`, starts the API and workers, waits for the health check, then re-checks the fingerprint. The clock stops when the data checks pass.
7. Extra checks: re-labels every row of the 3 assessments with its **recorded** release and compares, then logs in and runs a new assessment end to end.

## Results

| | Small database | Year-sized database |
|---|---|---|
| Content | 3 assessments (300 rows) | 3 + 6,000 past assessments (600,300 rows), 1.3 GB |
| Backup | 0.3 s, 0.14 MB | 37.6 s, 219 MB |
| Database container ready | 2.1 s | 2.1 s |
| Data restored | 2.4 s | 47.9 s |
| Service healthy | 4.1 s | 50.8 s |
| **Restored and verified** | **6.3 s** | **54.3 s** (target: 30 minutes) |
| Fingerprint identical (all tables, every row answer, review bindings) | yes | yes |
| Approved assessment still bound to the same content hash | yes | yes |
| Re-labelling with the recorded release matches (rows) | 300/300 | 300/300 |
| Assessment made after the backup | lost, as expected | lost, as expected |
| New assessment after the restore | ran, 100 rows, 0 failed | ran, 100 rows, 0 failed |

The 6,000 past assessments are copies of a real stored assessment, with full row answers and reasoning text. That is about one year at the planning assumption of 500 assessments a month.

## Finding to fix: a lost assessment's number gets reused

After the restore, the next new assessment got the same ID as the lost one (4 in the small run, 6004 in the year run). Any link or email that mentioned the lost assessment would now open a different one. Cheap fix: after `pg_restore`, the restore script moves every ID sequence forward by a safe margin, for example `SELECT setval(seq, max(id) + 100000)`. Alternatively, use random IDs for assessments. I passed this to the prototype thread with the script.

## Limits (say these in the write-up)

- The "off-site" copy here is a folder on the same machine. In the design it goes to object storage off the app server. Upload and download time are not included; at 219 MB they add seconds to a few minutes.
- The clock starts when the volume is deleted. Detection (uptime probe and alert) and a person reacting are not included.
- Replay mode returns saved answers, so the 300/300 match proves the restore kept the inputs and release records. It says nothing about model repeatability. On the GPU, a re-run of the same 100 rows agrees on about 77 to 85 (Experiments 4 to 6).
- Rebuilding a lost app server (target under 2 hours) was not tested.

## Files

`drill.py` (the drill), `replay_check.py` (runs inside the API container), `compose.drill.yml` (exposes the API port for the drill), `Dockerfile.drill` (sandbox-only: adds the sandbox's certificate so pip works; not needed on the Mac), `run_small/` and `run_year/` (results, logs, fingerprints).

Run: `python drill.py <prototype dir> <out dir>`, or `DRILL_SCALE=6000 python drill.py ...` for the year-sized database.
