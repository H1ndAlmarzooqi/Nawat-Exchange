# Architecture decision records

ADR 1–9 were made in the architecture document (assignment 2, Section A.5). The table in
`../TRACEABILITY.md` (Section 5) gives the status of each one. The records below were made while
building, each when the plan met the code or the cluster. They use one format: context, decision,
alternatives, consequences.

---

## ADR 10. Plain psycopg 3 with explicit transactions, no ORM

- **Context:** Every write must be one transaction. Examples: claiming a job, saving a row only while the lease is held, finalising a draft with its content hash. The safety of the queue lives in SQL (`FOR UPDATE SKIP LOCKED`, `ON CONFLICT DO NOTHING`, `WHERE EXISTS (lease)`).
- **Decision:** Use psycopg 3 with a connection pool. Each request and each worker step opens one `with pool().connection()` block. The schema is in `schema.sql` and is idempotent.
- **Alternatives:** SQLAlchemy ORM (planned in B.2).
- **Consequences:** The SQL that keeps the rules is visible and reviewable in one place. The fault suite and the ablation test it directly. Schema changes are hand-written `ALTER … IF NOT EXISTS` rather than migrations, which is acceptable for one database.

## ADR 11. When no model server answers, the row fails visibly; the job does not wait

- **Context:** The architecture (B.1, model router) said a job would wait as "waiting for model server". In the prototype, a waiting job would hold a worker and its lease for an unknown time and give the analyst nothing.
- **Decision:**
  - A passing outage is retried on the same server: `NAWAT_ROW_TRIES`, with a doubling wait.
  - It is then retried on the next server.
  - After that, the row is saved as **failed** with its reason.
  - The check finishes as a draft that shows the failed rows, and it can be started again.
  - Unexpected worker errors retry the whole job up to `NAWAT_MAX_ATTEMPTS`; after that it is marked failed with its reason.
- **Alternatives:** Wait indefinitely; retry forever; turn failures into "unknown" (forbidden by FR5).
- **Consequences:**
  - Never silent, never stuck.
  - The ablation shows that turning failures into "unknown" corrupts 40–63 labels in 60 runs.
  - The cost: in a long outage, the analyst must press Start again.

## ADR 12. Admission control: a global and a per-person limit

- **Context:** One GPU finishes about 9 assessments a minute (Exp 7). Past 20 at once, waits pass 180 s (NFR2).
- **Decision:**
  - New checks get 429 with Retry-After 60 while 20 are waiting or running (`NAWAT_MAX_ACTIVE`), or while that person already has 5 (`NAWAT_MAX_PER_USER`).
  - The check is made inside the creating transaction, so a refused request leaves nothing behind.
  - Queued checks show their place in line.
- **Alternatives:** Unlimited queue; per-person only.
- **Consequences:** Waits stay bounded and one person cannot starve others. Beyond the limit, users are told to come back rather than wait.

## ADR 13. GPU serving through the KAI scheduler under a personal account

- **Context:** The cluster's Slurm was broken (29 Oct). The lab then moved gpu-01 to Kubernetes with the KAI scheduler and personal accounts (5 Nov):
  - each person has 0.5 GPU guaranteed;
  - whole GPUs can only be borrowed, and are preemptible.
- **Decision:**
  - vLLM runs as a KAI Job under Hind's own account, using only cards with no outside processes (`deploy/kai/serve_2gpu.yaml`).
  - Ports are forwarded through the login node to the app host.
  - No hostNetwork, hostPath or privileged pods.
- **Alternatives:** Root processes outside the scheduler (refused: they bypass the lab's sharing rules); a paid cloud GPU.
- **Consequences:**
  - The GPU can be taken back at any time, which is why the Mac fallback (ADR 4) matters.
  - One gpu-01 card was found 34 GB full from a process outside KAI on 9 Nov, which made the step-1 server crash at start. This was reported to the lab admin.

## ADR 14. Hourly verified backups with an ID gap on restore

- **Context:** NFR7 allowed 24 h of loss. Experiment 7 found that a restored database would reuse the IDs of assessments lost after the backup, so an old link could open a different assessment.
- **Decision:**
  - A `backup` service runs `pg_dump -Fc` every hour.
  - Each dump is checked with `pg_restore --list` and recorded in `backup_log`.
  - `restore.sh` moves every ID sequence forward by 10,000 and writes an audit row.
  - Alert `NawatBackupTooOld` fires if no backup succeeded in 2 hours.
- **Alternatives:** Nightly (the plan); WAL archiving or replication (too heavy for one host).
- **Consequences:**
  - At most 1 h is lost and lost IDs are never reused.
  - Backups stay on the same host unless `./backups` is mounted elsewhere (limitation).

## ADR 15. Replay creates a new, read-only assessment

- **Context:** FR7 needs every assessment replayable with its recorded versions, and the result compared.
- **Decision:**
  - A replay copies the original's row plan (the exact rows and prompts) and its candidates.
  - It runs them with the **recorded** release, not the live one, as a new assessment with `replay_of` set.
  - Replays are hidden from the lists, cannot be changed, reviewed or replayed again, and are compared row by row.
- **Alternatives:** Re-run in place (would destroy the record); compare only hashes.
- **Consequences:** The original stays untouched. The comparison also measures GPU non-determinism (77–87 of 100 labels repeat on the GPU; 100 of 100 in replay mode).

## ADR 16. Service metrics come from PostgreSQL, not process counters

- **Context:** Four worker processes and one API process run in separate containers. Counters in each process would need a push gateway or multiprocess mode.
- **Decision:** A Prometheus collector in the API reads queue length, stage times, failures, workers alive (heartbeats), analyst changes per release and the BM25 drift signal from the database at each scrape. Only HTTP request metrics are in-process.
- **Alternatives:** Pushgateway; per-worker `/metrics` endpoints.
- **Consequences:**
  - The numbers are correct across all workers and survive restarts.
  - A scrape costs a few small queries.
  - If the database is down, `nawat_metrics_db_up` is 0 and an alert fires.

## ADR 17. MLflow follows releases; it never gates them

- **Context:** Releases must be tracked (O5), but an MLflow outage must not block an emergency rollback.
- **Decision:**
  - The release pointer lives in PostgreSQL.
  - After each promote or rollback commits, a background thread moves the `production` alias of `nawat-labeller` and logs an event through the MLflow REST API.
  - A failure increments `nawat_mlflow_errors_total` and fires `NawatMlflowRecordFailed`.
  - History (releases, check 2, check 3) is loaded once by `log_history.py`.
- **Alternatives:** Use the MLflow registry as the source of truth; skip MLflow.
- **Consequences:** Rollback works with MLflow down. MLflow can lag until the next change or a rerun of `log_history.py`, and the audit log stays authoritative.
