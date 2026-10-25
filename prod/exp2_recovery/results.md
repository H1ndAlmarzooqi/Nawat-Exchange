# Experiment 2: crash and stall recovery (24 Oct 2026)

Environment: cloud Linux container, 4 vCPU, 15 GB RAM, PostgreSQL 16.15, Python 3.13, psycopg 3.3.6. Mock model (deterministic label, 0.2-0.6 s delay).

| Scenario | Runs | Finished | Duplicated rows | Missing | Same answer as no fault | Takeover median (max) | Saved draft median (max) | Extra model calls |
|---|---|---|---|---|---|---|---|---|
| Crash, 6 s lease | 30 | 30 | 0 | 0 | 30/30 | 4.9 s (6.0) | 8.1 s (9.3) | 8 |
| Crash, 60 s lease | 5 | 5 | 0 | 0 | 5/5 | 57.8 s (58.6) | 61.0 s (62.4) | 7-8 |
| Stall + wake, 6 s lease | 20 | 20 | 0 | 0 | 20/20 | 4.9 s (6.1) | 7.7 s (9.6) | 13 (max 16) |
| Naive control, crash | 10 | 10 | 528 total | 0 | 0/10 | 3.1 s (4.6) | 8.4 s (10.0) | 64 (max 88) |

Stalled workers wrote 0 rows after waking in all 20 runs. Reproduce: `./run_all.sh` (needs PostgreSQL on /tmp port 5433, or set DSN).
