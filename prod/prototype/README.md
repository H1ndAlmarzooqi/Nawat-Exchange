# Nawat: implementation (AI in Production)

Nawat checks a new AI initiative against the AI systems an organisation already runs, before
money is spent building it again. An analyst pastes the initiative's brief. Nawat reads the
needs from it and finds the five closest systems in the portfolio (BM25). A two-step model then
labels every need × system part with evidence quoted from the system's write-up. The analyst
gets one answer per need (Reuse, Adapt, Conflict, Unclear or Gap). They can change an answer if
they give a reason, and a reviewer approves one exact version.

This folder is the running system: the portal, the API, the job queue and workers, the model
routing (university GPU, a Mac fallback, or saved answers), and the monitoring, backup, release
and test tooling around them.

| Document | Where |
| --- | --- |
| Final report (December 2026), with the contribution and AI usage declaration in Appendix H | `docs/Nawat_AI_in_Production_Final_Report.pdf` |
| Initial Implementation report and declaration (10 Nov 2026, superseded) | `docs/initial_implementation_2026-11-10/` |
| As-built diagrams (components, sequence, deployment, job states) | `docs/diagrams/` (`.mmd` source, `.svg`, `.png`) |
| Proposal-to-implementation traceability matrix | `docs/TRACEABILITY.md` |
| Testing evidence | `docs/TESTING.md` |
| Architecture decision records | `docs/adr/` |
| API reference (OpenAPI 3) | `docs/openapi.json`, live at `https://localhost:8443/v1/docs` |
| Architecture document (assignment 2) and experiments 1 to 8 | `../architecture/`, `../exp1_batching/` … `../exp8_nonllm/` |

---

## 1. Install

You need Docker with Compose v2 (Docker Desktop on a Mac, or Docker Engine on Linux), about 4 GB
of free disk, and ports 8443, 8080, 3000, 5000 and 9090 free. Nothing else: every part runs in a
container.

```
git clone https://github.com/H1ndAlmarzooqi/Nawat-Exchange.git
cd Nawat-Exchange/prod/prototype
```

Every dependency is pinned. Container images are pinned by digest. Python packages are pinned
with hashes (`api/requirements.txt`, `mlflow/requirements.txt`, compiled with
`uv pip compile --generate-hashes` from the `.in` files and installed with `--require-hashes`).
The portal uses `web/package-lock.json` and the end-to-end test uses `e2e/package-lock.json`.

## 2. Configure

```
cp .env.example .env
```

Then fill in the three passwords in `.env`, using any long random strings, for example from
`openssl rand -hex 16`. `.env` is ignored by Git. Compose refuses to start while a required
value is empty, and no password has a default anywhere in the code.

| Variable | Required | What it is |
| --- | --- | --- |
| `NAWAT_DB_PASSWORD` | yes | PostgreSQL password (database, API, workers, backups) |
| `NAWAT_DEMO_PASSWORD` | yes | Password of the four demo accounts |
| `NAWAT_GRAFANA_PASSWORD` | yes | Grafana `admin` password |
| `NAWAT_BACKEND` | no (`replay`) | Where answers come from: `replay`, `gpu`, `mac` or `auto` (below) |
| `NAWAT_GPU_KEY` | for `gpu`/`auto` | API key the vLLM servers were started with |
| `NAWAT_SITE`, `NAWAT_TLS` | no | A real domain and an email address, to get a Let's Encrypt certificate instead of Caddy's local one |
| `NAWAT_MAX_ACTIVE` / `NAWAT_MAX_PER_USER` | no (20 / 5) | Admission limits: new checks get `429` above these |
| `NAWAT_WORKERS_MIN` / `NAWAT_WORKERS_MAX` | no (1 / 4) | Worker processes the autoscaler keeps (`api/nawat/autoscale.py`): one per waiting or running check, within these limits. Set the maximum to what the GPU setup can run at once (Experiment 10) |
| `NAWAT_SCALE_DOWN_AFTER` | no (60) | Seconds of surplus before idle workers are stopped |
| `NAWAT_OVERFLOW` | no (1) | Auto mode: send a waiting check to the Mac when it would finish sooner there (`NAWAT_GPU_CHECK_S` 45 / `NAWAT_MAC_CHECK_S` 600 are the starting estimates; recent checks replace them) |
| `NAWAT_MAX_ATTEMPTS` | no (3) | Tries per check before it is marked failed |
| `NAWAT_ROW_TRIES` / `NAWAT_ROW_BACKOFF` | no (2 / 2) | Tries per model server when it is briefly down, and the first wait in seconds (doubles each time) |
| `NAWAT_BACKUP_EVERY` / `NAWAT_BACKUP_KEEP` | no (3600 / 48) | Seconds between backups, and how many are kept |
| `NAWAT_OFFHOST` / `NAWAT_OFFHOST_KEY_FILE` / `NAWAT_OFFHOST_KEEP` | no (off / – / 48) | Also copy each backup over SSH to `user@host:path`, with this key, checksum-verified; copies kept there |
| `NAWAT_REPLAY_DELAY` | no (0.15) | Replay mode: seconds each row pretends to take |

Every setting the code reads is in `api/nawat/config.py`.

**Where the answers come from (`NAWAT_BACKEND`)**

| Value | Answers from | Needs |
| --- | --- | --- |
| `replay` (default) | Saved model answers from Experiment 1. These are **mocks**, and the portal shows a banner saying so. Only example brief **B13** with its five proposed systems has saved answers. Any other row is shown as **failed**, never invented. | nothing |
| `gpu` | vLLM 0.13 on a university A100: step 1 on port 18431, step 2 on port 18432, through an SSH tunnel | VPN or campus, the KAI job, `NAWAT_GPU_KEY` |
| `mac` | The Mac model server `macserver/serve.py` (MLX). It answers one row at a time, so B13 takes about 8 minutes | Apple-silicon Mac with about 21 GB free |
| `auto` | The GPU while its health check passes, otherwise the Mac. A row whose GPU call fails is retried on the Mac | both of the above |

## 3. Run

```
docker compose up --build -d --wait
docker compose run --rm mlflow python log_history.py    # once: release history into MLflow
```

| Open | What | Sign in |
| --- | --- | --- |
| https://localhost:8443 | The portal. The browser warns once because the certificate comes from Caddy's own local CA. http://localhost:8080 redirects here | demo accounts below |
| http://localhost:3000 | Grafana, the "Nawat service" dashboard | `admin` / `NAWAT_GRAFANA_PASSWORD` |
| http://localhost:9090/alerts | Prometheus: 15 alert rules and 1 recording rule | none (bound to 127.0.0.1) |
| http://localhost:5000 | MLflow: releases, release checks, the `nawat-labeller` registry | none (bound to 127.0.0.1) |
| https://localhost:8443/v1/docs | Interactive API reference | none |

Demo accounts (the password is `NAWAT_DEMO_PASSWORD`):

| Account | Role |
| --- | --- |
| analyst@nawat.test | analyst: runs checks and corrects answers |
| analyst2@nawat.test | a second analyst, to show the owner-only rules |
| reviewer@nawat.test | reviewer: approves or sends back |
| admin@nawat.test | administrator: releases, rollback and health |

**A 3-minute demo**
1. Sign in as the analyst and press **New assessment**.
2. Choose **Load an example → B13**, then press **Looks right, check**.
3. Open an answer, choose **Change the answer**, give a reason, and press **Send for review**.
4. Sign in as the reviewer and press **Approve**. Under **How this was produced → Replays**, press **Replay this assessment**: it gives 100 of 100 labels the same.
5. Sign in as the admin, then press **Roll back** and **Promote v2**. MLflow's `production` alias follows.

**Live models (the Mac as fallback, the GPU when available)**

```
# 1. Mac model server (keep it running). From the NLP project folder (.venv with mlx, see
#    macserver/requirements.lock.txt):
.venv/bin/python <this folder>/macserver/serve.py --port 18500

# 2. GPU (optional; VPN or campus). From the app host, start the KAI job that uses only clean
#    cards, wait until both servers answer, and forward ports 18431/18432 (deploy/kai/README.md):
deploy/kai/start.sh
#    ... and when finished, give the GPUs back:  deploy/kai/stop.sh

# 3. Restart the stack on the live path
NAWAT_BACKEND=auto docker compose up -d --wait
```

The containers reach the Mac server and the tunnel through `host.docker.internal`. The tokenizers
the worker needs to build prompts are in `data/tokenizers/`.

**Model files (live modes only).** The base models are downloaded from Hugging Face on first use:
`mlx-community/Qwen3-4B-4bit` and `mlx-community/Qwen3-30B-A3B-4bit` on the Mac; `Qwen/Qwen3-4B` and
`Qwen/Qwen3-30B-A3B-GPTQ-Int4` on the GPU. The step-1 LoRA adapter's weights are not in Git (weight
files are ignored); its settings and training summary are in
`../../nlp/prompt_test/finetune/fair/adapters_bearing_bal/`. To rebuild it on an Apple-silicon Mac
(about 18 minutes, 5 GB), run `fair.py prep` and then `fair.py train bearing_bal` from the NLP project
folder (`.venv/bin/python prompt_test/finetune/fair.py …`). `../exp3_gpu/prepare.py` converts it to the
PEFT format vLLM loads. Replay mode needs none of this.

**Stop:** `docker compose down`. Your data stays in volumes. Add `-v` to delete it, including the
database, MLflow and Grafana.

## 4. Test

| What | Command | Result (9 Nov 2026) |
| --- | --- | --- |
| Lint and format | `cd api && ruff check --config pyproject.toml . ../macserver ../tools ../mlflow ../monitoring && ruff format --config pyproject.toml --check . ../macserver ../tools ../mlflow ../monitoring` | clean |
| Unit, integration, negative, security | `cd api && pytest -q --cov=nawat` (needs a throwaway PostgreSQL, below) | 161 passed, 93% line coverage (re-run 3 Dec 2026) |
| Fault injection (500 runs) and ablation (each safety control switched off) | `cd api && pytest -q -m fault` | passed: 0 invariant violations; each control switched off breaks its rule |
| Smoke test of a running stack | `NAWAT_DEMO_PASSWORD=… python3 tools/smoke.py` | passed |
| Browser end-to-end journey | `cd e2e && npm ci && npx playwright install chromium && NAWAT_DEMO_PASSWORD=… SHOTS=shots node journey.mjs` | passed, 8 steps |
| Worker-kill drill | `NAWAT_REPLAY_DELAY=2 docker compose up -d worker && NAWAT_DEMO_PASSWORD=… python3 tools/worker_kill_drill.py` | passed |
| Restore drill | `backup/restore.sh` | passed, healthy in 4 s |
| Off-host backup drill | `NAWAT_OFFHOST`, `docs/evidence/offhost_backup_drill.txt` | copy checksum matched, off-host copy restored, counts equal |
| Alert rules | `docker run --rm --entrypoint promtool -v $PWD/monitoring/prometheus:/etc/prometheus prom/prometheus:v3.5.0 check config /etc/prometheus/prometheus.yml` | 16 rules valid (15 alerts, 1 recording rule) |

The Python tests need a PostgreSQL that they may wipe. For example:

```
docker run -d --name nawat-test-db -e POSTGRES_USER=nawat -e POSTGRES_PASSWORD=test -e POSTGRES_DB=nawat -p 5433:5432 postgres:16.10
cd api && python3.12 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt -r requirements-dev.txt
NAWAT_DSN="host=localhost port=5433 user=nawat password=test dbname=nawat" .venv/bin/pytest -q
```

GitHub Actions (`.github/workflows/prototype.yml`, at the repository root) runs lint, tests with
coverage, the fault suite and the full stack on every pull request and every push to main. The stack job runs the smoke test,
the MLflow history and the browser journey, and uploads the screenshots. `docs/TESTING.md` lists
every test with what it proves and its result.

## 5. Operate

- **Monitoring:**
  - The API serves `/metrics`. It is internal only, because Caddy never exposes it.
  - The service metrics are read from PostgreSQL, so they cover all workers: queue, time per stage, checks by server, failures, workers alive, analyst changes per release (the quality signal) and BM25 best-match score (the drift signal).
  - The blackbox exporter probes the portal over HTTPS, the health endpoint and the model servers.
  - The alert rules are in `monitoring/prometheus/alerts.yml`. The dashboard is generated by `monitoring/grafana/build_dashboard.py`.
- **Logs:**
  - Every line is JSON with a request ID. The same ID is returned in the `X-Request-ID` header and in every error.
  - Use `docker compose logs -f api worker`.
- **Backups:**
  - The `backup` service writes `./backups/nawat_<time>.dump` every hour and records each one.
  - `backup/restore.sh [file]` restores the newest (or a chosen) file and moves the ID counters forward by 10,000, so IDs lost with the failure are never reused.
  - To take a backup now: `docker compose exec backup /backup/backup.sh once`.
- **Releases:**
  - Admin page → Promote (only after the release check has passed) or Roll back (never blocked).
  - Each change moves MLflow's `production` alias and is logged in `nawat-release-events`.
  - Release rules: `../release_rules/CHECK2_RULE.md`, `../exp3_gpu/CHECK3_RULE.md`.
- **Replays (FR7):** any finished assessment can be replayed with its recorded release (`POST /v1/assessments/{id}/replay`), and the labels are compared row by row.

### Running a beta

1. **Tester accounts.** Write `beta/testers.txt` (one line per tester: `email, display name, role`), then run
   `python3 tools/beta_users.py beta/testers.txt`. It writes `beta/users.json` (password hashes only) and
   `beta/passwords.txt` (each new password once, to hand over privately; delete it afterwards). `beta/` is never committed.
2. **Switch the stack to beta.** In `.env`: `NAWAT_BETA=1`, `NAWAT_DEMO_LOGINS=0`,
   `NAWAT_BETA_USERS=/beta/users.json`; then `docker compose up -d api`. The sign-in page then hides the demo
   accounts, which can no longer sign in. The app shows no consent text, so tell testers yourself: public or
   made-up data only; actions are logged and reported without names. Open demo sessions stop working at once.
3. **A link testers can open (optional).** `cloudflared tunnel --url https://localhost:8443 --no-tls-verify
   --http-host-header localhost --origin-server-name localhost` prints a public `https://….trycloudflare.com`
   address with a trusted certificate; no port is opened on the machine. The link works only while this
   command runs and the machine is awake, and it changes when the command is restarted. Grafana, Prometheus
   and MLflow stay on `127.0.0.1` and are not reachable through it.
4. **Results.** `python3 tools/beta_report.py --since <first day>` prints the beta numbers for the report:
   per tester (as T1, T2, ...) initiatives, checks run, finished and failed, answers changed and reviews; then
   time from Run to result, model servers used, failed rows, reviewer approval rate, incidents and availability.

## 6. Troubleshoot

| Symptom | Cause and fix |
| --- | --- |
| `required variable NAWAT_… is missing a value` | A password in `.env` is empty. Fill it in (section 2). |
| `NAWAT_DSN is not set` / `NAWAT_DEMO_PASSWORD is not set` when running Python directly | Export them, or run through Compose. They have no defaults on purpose. |
| Browser says "Your connection is not private" | Caddy's local CA. Continue once, or trust the root certificate: `docker compose cp web:/data/caddy/pki/authorities/local/root.crt .` and add it to your keychain. With a real domain, set `NAWAT_SITE` and `NAWAT_TLS`. |
| 502 from the portal right after `up` | The API is still starting. `docker compose up --wait` waits for its health check. Check `docker compose logs api`. |
| "Too many wrong passwords" (429) | 5 wrong passwords for that email within 15 minutes. Wait, or clear the count: `docker compose exec db psql -U nawat -c "DELETE FROM login_failure"`. |
| "The service is busy" / "You already have 5 checks" (429) | Admission limits. Wait for checks to finish, or raise `NAWAT_MAX_ACTIVE` / `NAWAT_MAX_PER_USER`. |
| Every row "failed: no saved answer" | Replay mode only has answers for brief B13 with its proposed systems. Use B13, or a live backend. |
| Rows failed with "no model server answered" | The GPU tunnel or the Mac server is down. Check Admin → Model servers, Grafana's probes, and `curl localhost:18500/v1/models`. |
| A check shows "Could not finish after 3 tries" | Its reason is on the page and in the audit log. Fix the cause and press Start again. |
| "tokenizer files missing" | `data/tokenizers/` is incomplete. Re-export with `serve.py --export-tokenizers data/tokenizers`. |
| Grafana shows "No data" | Prometheus needs about 1 minute after start. Check http://localhost:9090/targets: every target should be UP (model probes are DOWN in replay mode, which is expected). |
| Grafana says "Dashboard not found" after a `git checkout` | On Docker Desktop for Mac a bind mount can go empty when Git replaces the folder. `docker compose restart grafana`. |
| MLflow page empty / `NawatMlflowRecordFailed` | Run `docker compose run --rm mlflow python log_history.py`. Release changes still happen without MLflow and are always in the audit log. |
| `NawatBackupTooOld` | `docker compose logs backup`. Usually the disk is full or the database is down. |
| Port already in use | Change the left side of the port in `docker-compose.yml`, or `NAWAT_HTTPS_PORT`. |
| GPU job crashes with "Free memory on device … 5.99/39.39 GiB" | KAI placed it on a card that a process outside the scheduler is using. Use `serve_2gpu.yaml`, which only uses clean cards. |

## 7. Code map

| Path | What |
| --- | --- |
| `api/nawat/api.py` | Assembles the app: lifespan (schema, seed, metrics), routers, request-ID middleware, JSON 500s |
| `api/nawat/routes/` | One module per area: `auth` (sign-in limit), `catalog`, `initiatives`, `assessments` (Run, admission), `replay` (FR7), `review` (changes, submit, decide), `releases` (promote, rollback, health) |
| `api/nawat/worker.py` | Job worker: SKIP LOCKED claim, renewed lease, each row saved once, lease-checked finalize, retry limit, heartbeat |
| `api/nawat/backends.py` | Where a row gets its label: replay, GPU, Mac, the GPU-then-Mac router, and output checks |
| `api/nawat/prompts.py` | The step-1 and step-2 prompts, byte-identical to the experiments (`tests/test_prompts.py` checks the token IDs) |
| `api/nawat/snapshot.py` | The 31 capability profiles, BM25 (SQLite FTS5), row building |
| `api/nawat/drafts.py` | One answer per need, answer changes, the content hash a reviewer approves |
| `api/nawat/metrics.py`, `logs.py`, `mlflow_events.py` | Prometheus metrics, JSON logs, MLflow alias and events |
| `api/nawat/schema.sql`, `seed.py`, `release_manifests.py` | Tables (idempotent), demo accounts, the v1 and v2 manifests |
| `web/` | React 19 portal (Vite) and `Caddyfile` |
| `macserver/serve.py` | Mac model server with the same API as vLLM, answered by MLX |
| `mlflow/` | MLflow image and `log_history.py` |
| `monitoring/` | Prometheus config and alerts, blackbox modules, Grafana provisioning and dashboard |
| `backup/` | `backup.sh` (the service), `restore.sh` |
| `tools/` | `smoke.py`, `worker_kill_drill.py`, `load_test.py` (Experiment 9), `build_data.py` (rebuilds `data/`), `eval_extract.py` |
| `deploy/kai/` | GPU serving on the university cluster: KAI Job manifests, `start.sh` / `stop.sh` |
| `e2e/` | Playwright browser journey |
| `data/` | Frozen snapshot (31 profiles), example briefs, replay answers, tokenizers |

## 8. What is mocked or simulated

The rubric asks for every mock to be labelled:
- `replay` backend: saved real model answers, not live inference. A banner says so in the UI.
- The test-suite model servers: `tests/test_live.py` uses stand-ins, and `tests/test_faults.py` injects faults into replayed answers.
- The demo accounts and the made-up company names in the profiles.
- Nothing else. The database, queue, workers, HTTPS, monitoring, backups and MLflow are real.
