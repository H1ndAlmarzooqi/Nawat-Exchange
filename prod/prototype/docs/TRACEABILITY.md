# Proposal-to-implementation traceability

Each row of the proposal (objectives O1–O5, experiments E1–E4) and of the architecture document
(FR1–FR8, NFR1–NFR9, BR1–BR4, ADR 1–9, components) is listed with its status and the evidence.
Paths are relative to `prod/prototype/` unless they start with `../`.

**Status key:**
- **Completed**: built and tested as specified.
- **Modified**: built differently from the plan; the reason is given.
- **Partial**: part of it is built or measured.
- **Not implemented**: not built; the reason is given.

## 1. Functional requirements

| ID | Requirement | Status | Where in the code | Evidence |
| --- | --- | --- | --- | --- |
| FR1 | An analyst creates an initiative and confirms its requirements; each confirmation is a new version | Completed. The model now also proposes the requirements from the brief, and the analyst edits them | `routes/initiatives.py`, `backends.propose_requirements` | `test_flow.py::test_full_flow`, `test_propose_requirements_replay`; E2E step 2 |
| FR2 | 5 closest profiles proposed (BM25); the analyst can remove or add | Completed | `snapshot.py` (SQLite FTS5 BM25), `routes/initiatives.py` candidates | `test_unit_config_snapshot.py`; `test_negative.py::test_unknown_and_empty_profile_lists`; E2E step 2 |
| FR3 | One job per (version, candidates, snapshot, release), however often Run is clicked | Completed | `routes/assessments.py` (unique job key, `ON CONFLICT`) | `test_flow.py::test_full_flow` (Run twice → same id) |
| FR4 | Every requirement × component row gets a label with a quote, or is marked failed | Completed | `worker.run_job`, `backends.check` | Fault suite rules 2–5, 500 runs, 0 violations |
| FR5 | A system failure is shown as a failure, never as "unknown" | Completed | `backends.run_step2`, `worker.result("failed")`; UI "Could not finish" | Fault suite rule 3; ablation: switching it off saves 38–64 rows as "unknown" (three runs) |
| FR6 | A reviewer approves one exact draft version; analysts cannot approve their own work | Completed | `routes/review.py::decide` (content-hash check, owner ≠ reviewer) | `test_flow.py` (stale hash 409, analyst 403); `test_negative.py` |
| FR7 | Every assessment records release, snapshot and version, and can be replayed | Completed | `routes/replay.py`; columns `release_id`, `snapshot_id`, `iv_id`, `replay_of` | `test_replay.py` (100/100 after a rollback, in replay mode, where stored answers are returned; this proves the record and the routing, not that a live model gives the same labels; for that see `../../exp4_capacity/RESULTS_exp4-6.md`, section 2); E2E step 6 (also replay mode) |
| FR8 | Promote only after the release check passes; roll back in one step | Completed | `routes/releases.py` (promote needs a passed check on every server the deployment may use; rollback never blocked); `backends.route` sends a release only to servers whose check it passed; MLflow alias follows | `test_negative.py::test_a_release_that_failed_its_check_cannot_go_live`; `test_release_gate.py`; `test_unit_mlflow.py`; E2E steps 7–8 |

## 2. Service requirements (NFR)

| ID | Target | Status | Evidence |
| --- | --- | --- | --- |
| NFR1 | P95 ≤ 90 s from Run to saved draft, 5 at once (GPU path) | Partial (met for the same brief; met in 1 of 3 runs with different briefs) | Exp 4 (80 GB card): 5 at once p95 43 s (`../exp4_capacity/raw/`). Exp 9 (submitted system, shared 40 GB card, through the portal): 5 at once p95 78 s, one run, every check the same brief (B13). Exp 11 (3 Dec, `../exp11_feedback/`, TP setup, through the app, 5 different briefs B1-B5, 3 runs): p95 136, 161 and 66 s, so met in 1 of 3 runs. Nobody waits for a worker at 5 at once; the time is step 2, and different briefs send ~45% more rows to step 2 than B13. The app records every stage time (`assessment.claimed_at`, `step1_done_at`, `step2_done_at`, `finished_at`). Admin page and Grafana show p50/p95. |
| NFR2 | 20 at once with P95 ≤ 180 s; report where it saturates and why | Partial (saturation measured and explained; the 180 s target is not met through the app on 40 GB cards, only on one 80 GB card in Exp 7) | Exp 7 (one 80 GB card, several client processes, no app): 20 at once p95 133 s. Exp 9 (submitted system, one shared 40 GB card, 4 workers): p95 228 s. Exp 10 (TP over two 40 GB cards, 8 workers, load client inside the cluster without the app): p95 176 s in one run; its "about 185 s through the app" was an estimate. **Exp 11 (3 Dec, `../exp11_feedback/`) measured it through the app, TP, 8 workers, 3 runs: p95 272, 193 and 221 s (B13), and 300 and 381 s with 20 different briefs.** Where and why it saturates: the queue for a worker (wait p50 61-90 s, up to 192 s) plus step 2 slowing under load (p50 54-85 s vs 20 s alone); step 2 is decode-bound, and TP adds memory, not decode speed (Exp 11 ablation: one check 22 s with or without TP). Throughput 4.2-6.0 checks/min. The admission limit (`NAWAT_MAX_ACTIVE=20`) stops overload. Proposed next (not built): two step-2 replicas instead of TP, then more workers; see Exp 11 README. |
| NFR3 | ≥ 2× throughput vs one row at a time, same GPU | Completed | One assessment: 313 s one at a time vs 23–25 s batched (Exp 3) |
| NFR4 | ≥ 30% fewer GPU-seconds per assessment | Completed | ~313 vs ~6.6 GPU-s at load (Exp 3, Exp 7) |
| NFR5 | 0 invalid, unpermitted, duplicated or outage-as-unknown records over ≥ 500 fault runs | Completed | `docs/evidence/fault_report.json`: 500 runs, 4,060 faults, 0 violations (re-run 30 Nov: `fault_report_2026-11-30.json`, 4,041 faults, 0 violations). Ablation proves each control matters. Exp 2: a naive worker wrote 528 duplicates. |
| NFR6 | API/portal ≥ 99%; model service ≥ 95% counting the Mac | Partial | Blackbox probes for the portal, API and both model servers. Recording rule `nawat:probe_availability:ratio_1d` and alert `NawatPartDown`. No 2-week beta window was run (E4), so there is no measured percentage. |
| NFR7 | Rollback < 5 min; restore < 30 min, ≤ 24 h lost | Completed | Rollback is one transaction (E2E step 7, seconds). Restore: 4 s for the live stack, 54.3 s year-sized (Exp 7). Backups are hourly, so at most 1 h is lost. |
| NFR8 | University A100s, a small CPU server, the Mac as backup | Modified | gpu-02 (A100 80 GB) for Exp 3–7. gpu-01 (8× A100 40 GB) via the KAI scheduler under Hind's own account for serving (`deploy/kai/`). The app server is a laptop or one VM running Docker Compose. |
| NFR9 | About AED 115–205 for the project | Completed | No paid cloud was used. University GPUs and own machines only. |

## 3. Business requirements

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| BR1 | Labels agree with the answer key (release gate) | Completed | v2 macro-F1 0.571 vs v1 0.472 (held-out 163 rows). Release check 2 and check 3 (GPU vs Mac, 338 unseen rows, F1 0.576 vs 0.579) are recorded in MLflow (`mlflow/log_history.py`). |
| BR2 | Reviewers keep the advice (share unchanged) | Partial | Built and measured live: every analyst change is stored with its reason, and `nawat_analyst_changes` per release is on Grafana with alert `NawatAnalystChangesRising`. No beta users, so no real rate yet. |
| BR3 | The problem is worth solving | Completed (estimate) | `../business/` estimate: US federal AI inventory, 2,133 use cases, about 25% in 8 repeated capability families. Money is given only as labelled scenarios. |
| BR4 | Beats a simple non-AI method | Completed | Exp 8 (`../exp8_nonllm/`): v2 0.571 > embedding + rules 0.419 > keyword + rules 0.391 > cross-encoder 0.170 > majority 0.129. The v2 lead is significant; the v1 lead is not. |

## 4. Objectives and experiments (proposal)

| ID | Objective / experiment | Status | Evidence and gap |
| --- | --- | --- | --- |
| O1 / E4 | Deploy and run a beta with 3–5 coworkers | Partial | Fully containerised deployment with HTTPS, roles, monitoring and backups. The demo accounts reproduce the analyst → reviewer → admin flow (E2E). The planned 2-week beta with coworkers was not run. Instead, Hind ran in-person sessions with testers on the beta deployment in late November 2026 (GPU first, Mac fallback, tester accounts from `tools/beta_users.py`); their feedback is summarised in `../../docs/beta_feedback.md`. It is not a formal survey, so it gives no measured acceptance or availability figures. The data is public or synthetic only. Every assessment is traceable to its release, snapshot and version (FR7). |
| O2 / E1 | Faster inference, measured capacity | Completed | Exp 1 (Mac: batching saves only 6–9%). Exp 3 (GPU: 313 s → 23–25 s). Exp 4–7 (concurrency curves, saturation and bottleneck). Prefix caching and batch-invariant mode were tested. The staged naive → batching → prefix caching → structured output comparison was run as Exp 1, 3 and 5, not as one sweep. |
| O3 | Lower cost | Completed | ~6.6 GPU-s per assessment at load. Cost per assessment at an assumed USD 2/GPU-hour is about AED 0.013, with idle time dominating (report Section 6). |
| O4 / E2 | Reliable results under failure | Completed | 500-run fault suite, 0 violations. Ablation of 3 controls; Exp 2 for the lease. Recoverable: 99% of runs at a 1% crash rate finish; 93% of rows hit only by outages recover within 2 tries per server. |
| O5 / E3 | Safe model updates | Completed | Replay of every stored assessment (FR7). A release without a passed check is refused (FR8 test). v2 promoted through check 2 and check 3. Rollback in one step, with MLflow's alias following. |

## 5. Architecture decisions (ADR 1–9)

| ADR | Decision | Status |
| --- | --- | --- |
| 1 | vLLM on university A100s | Completed: vLLM 0.13.0, Exp 3–7 |
| 2 | The model is a release slot (v1/v2) chosen by a fixed rule | Completed: `release_manifests.py`, `../release_rules/` |
| 3 | Rows of one assessment run together, shared prompt computed once | Completed: the worker sends all rows of a phase concurrently; prefix cache on |
| 4 | Mac as slow backup | Completed: `NAWAT_BACKEND=auto`, `macserver/serve.py`. Passed release check 3 separately. |
| 5 | BM25 proposes 5; the analyst confirms | Completed |
| 6 | Small custom worker, PostgreSQL queue, row checkpoints | Modified: `worker.py`, threads instead of asyncio (same behaviour, simpler with the sync DB driver). |
| 7 | One model per GPU, no splitting | Modified. One model per GPU on gpu-02 (Exp 3–7). In Exp 9 only one clean 40 GB card was free on gpu-01, so both models shared it (memory split 0.55 / 0.35, `deploy/kai/serve_2gpu.yaml`). That is why NFR2 was missed there. Since 18 Nov, when two clean cards are free, step 2 can be split across both with tensor parallelism (`deploy/kai/serve_tp.yaml`; Exp 10 measured it about 20% faster than both models on one shared card; Exp 11 found it no faster than step 2 on a card of its own, at twice the GPU-seconds, same answers within run-to-run noise) |
| 8 | Docker Compose on the app server, Slurm on the GPU | Modified: the cluster moved from Slurm (broken) to Kubernetes with the KAI scheduler, so the GPU side is a KAI Job (`deploy/kai/`) |
| 9 | Nightly off-server backup + timed restore drill | Modified: hourly (better), but kept on the same host (`./backups`). Copying off-server is a deployment setting (mount the folder on other storage), not shown here. |

## 6. Components (architecture Section B.1)

| Component | Status | Notes |
| --- | --- | --- |
| Reverse proxy (Caddy) | Completed | HTTPS (local CA or Let's Encrypt), HSTS, CSP, 256 KB body limit, only public port |
| Portal (React) | Completed | One-page journey; failed, queued and replay states |
| API (FastAPI) | Modified | psycopg 3 directly instead of SQLAlchemy: every write is one explicit transaction |
| Retrieval (SQLite FTS5 BM25) | Completed | The snapshot ID is recorded on every assessment |
| PostgreSQL 16 | Completed | Pinned by digest |
| Worker | Modified | An autoscaler (`api/nawat/autoscale.py`) runs `NAWAT_WORKERS_MIN` to `NAWAT_WORKERS_MAX` worker processes (default 1 to 4; 8 for 20 at once on two cards, Exp 10), one per waiting or running check, and can send overflow to an idle Mac. The plan had 2 fixed workers; one client process was the bottleneck in Exp 7 |
| Model router | Modified | When no server answers, the row is saved as **failed** with its reason, and the check can be started again. The plan said the job would wait. Failing visibly keeps the analyst informed and never blocks a worker. |
| Model server (GPU, vLLM) | Completed | Exp 3–7. KAI deployment in `deploy/kai/` |
| Model server (Mac, MLX) | Completed | `macserver/serve.py`, packages pinned in `macserver/requirements.lock.txt` |
| Monitoring | Partial | Prometheus, blackbox, Grafana, 15 alert rules and JSON logs are built. **No GPU metrics exporter** (vLLM's own `/metrics` was used in the experiments). Alerts are shown in Prometheus and Grafana; no email delivery. |
| Experiment and release tracking (MLflow) | Completed | Registry `nawat-labeller`, alias `production`, release events |
| Backup job | Modified | Hourly `pg_dump` service with a verified dump and a recorded log. Kept on the same host (see ADR 9). |

## 7. Professor feedback on the proposal

| Point | Response in the implementation |
| --- | --- |
| 3. No baseline of duplication, cost or effort | BR3 estimate (`../business/`) |
| 4. Separate business and service problems; add a non-LLM comparison | Two scorecards (NFR vs BR above); Exp 8 keyword and embedding matchers |
| 5. 90 s end to end, including queue and retries | Stage timestamps on every job; p50/p95 per stage on the admin page and Grafana |
| 6. Throughput and GPU-seconds measured separately | NFR3 and NFR4 rows above |
| 7. Show harness, optimisation, scalability, orchestration, hybrid | Worker and queue (harness), Exp 1–7 (optimisation and scaling), admission control, GPU → Mac fallback (hybrid) |
| 8. Backup and recovery: real rollback and restore | Restore drill (4 s live, 54 s year-sized), worker-kill drill, rollback in the E2E test |

## 8. Professor feedback on the Initial Implementation (received 3 Dec 2026)

| Point | Response in the implementation | Evidence |
| --- | --- | --- |
| 1. No company-level filtering of profiles | Each profile has a company and an access label (`data/access.json`: shared or restricted). Each user has a coverage: the whole portfolio (the central holdco team, who must see across companies to find reuse) or a list of companies. The filter applies to the profile list, the BM25 shortlist and starting a check. The worker checks again before any model call and once more before the result is ready (`nawat/access.py`, `worker.recheck_access`). | `test_access.py` (9 tests, including the ablation where the filter is off and a restricted system leaks) |
| 2. No data-level authorisation | Initiatives carry a company. Initiatives and assessments are visible only to their creator, users covering that company, the central team and admins; others get 404. Systems a viewer may not see are withheld from an assessment, and a reviewer who cannot see one cannot approve. | `test_access.py` |
| 3. Release gate not enforced per backend | A release runs only on the servers whose check it passed; with none left, rows fail with the reason. Promote needs a passed check on every server the deployment may use (GPU and Mac under `auto`). | `test_release_gate.py` |
| 4. Own test cases | Answered in the report (Hind's own runs, 22–29 Nov). | `docs/beta_feedback.md` |
| 5. Admission control under simultaneous arrival | Admission runs under a transaction-level PostgreSQL advisory lock. | `test_admission_concurrency.py` (16 simultaneous requests, limit 5, exactly 5 admitted, three rounds) |
| 6. Not fully validated: no real-user beta, little workload diversity, incomplete disaster recovery | Beta: in-person sessions with testers on the GPU-first deployment (29 Nov, `docs/beta_feedback.md`); a longer beta is still future work. Load measured again through the app, repeated (3 runs of 20 at once) and with different briefs (`tools/load_test.py --briefs mixed`); results reported as measured, including the missed targets (NFR1, NFR2 rows above). Backups: every hourly dump is also copied over SSH to a second machine, checksum-verified, newest 48 kept (`NAWAT_OFFHOST`, `backup/backup.sh`); the off-host copy was restored into a throwaway database with the same counts as live. | `../exp11_feedback/README.md` section 2; `docs/TESTING.md` section 7, `evidence/offhost_backup_drill.txt` |
| 7. Optimisations not isolated; 20-at-once target not shown on the deployed system | One-variable-at-a-time ablation on the same cards and brief, 3 repeats: rows together 4.4× faster, prefix caching 3.7× faster, the step-1 filter halves step-2 work and is the only choice that changes answers (repeat agreement 77% with it, 57-63% without), tensor parallelism no faster for one check at twice the GPU-seconds. 20 at once measured through the deployed app: target missed (NFR2 row above). | `../exp11_feedback/README.md` sections 1 and 2 |
