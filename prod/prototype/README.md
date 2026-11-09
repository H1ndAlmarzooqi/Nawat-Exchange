# Nawat prototype

The Nawat portal from the architecture document. On one page, an analyst pastes an AI
initiative, confirms the requirements Nawat reads from it, and gets one answer per requirement
(Reuse, Adapt, Conflict, Unclear or Gap) against the five closest systems in the portfolio, with
a map of needs to systems. The analyst can change an answer with a reason; a reviewer approves
one exact version. The administrator can promote or roll back a release.

The API, the job queue and four workers work end to end. Where answers come from is set by
`NAWAT_BACKEND`:

| Value | Answers from |
| --- | --- |
| `replay` (default) | Saved answers from Architecture Experiment 1. Only example brief **B13** with its BM25 top 5 (P24, P11, P1, P10, P2) gets labels; any other row is shown as **failed** with the reason, never as "unknown". Reading requirements returns the example's hand-written list. A banner says replay mode is on. |
| `gpu` | vLLM on the university A100, through an SSH tunnel (ports 18431 step 1 + v1, 18432 v2) |
| `mac` | The Mac model server, `macserver/serve.py` (MLX, one row at a time, about 8 minutes for B13) |
| `auto` | The GPU when its health check passes, otherwise the Mac. A row whose GPU call fails, or hits the answer-length limit, is retried on the Mac. |

Each assessment records how long each stage took (build rows, wait for a worker, step 1, step 2,
save). The assessment page shows them under the results, the admin page shows the 7-day medians.

## Run it (Mac, Docker Desktop)

```
cp .env.example .env      # then set NAWAT_DB_PASSWORD and NAWAT_DEMO_PASSWORD
docker compose up --build
```

Compose refuses to start while either password is empty; no password is stored in Git.
Open https://localhost:8443 (the browser warns once about the certificate: it comes from Caddy's own local CA, see web/Caddyfile; http://localhost:8080 redirects there). Demo accounts (password = `NAWAT_DEMO_PASSWORD` from `.env`):

| Account | Role |
| --- | --- |
| analyst@nawat.test | analyst (runs and corrects) |
| analyst2@nawat.test | a second analyst (to show owners-only rules) |
| reviewer@nawat.test | reviewer (approves or rejects) |
| admin@nawat.test | administrator (releases and health) |

A demo run: sign in as the analyst, press New, choose "Load an example… → B13" and press
"Looks right, check". Open an answer, change it with a reason, send for review, then sign in as
the reviewer and approve. "Read the brief again" shows what the model reads from the brief
(live backends only; in replay it returns the example's own list).

## Live mode (once, on the Mac)

If the files were copied with private permissions, make the data folder readable for the
containers first: `chmod -R a+rX data`.


The worker builds the prompts itself and sends token IDs, so it needs the two tokenizers the
experiments used. From the NLP project folder (the one with `.venv` and `prompt_test/`):

```
.venv/bin/python <prototype>/macserver/serve.py --export-tokenizers <prototype>/data/tokenizers
```

`api/tests/test_prompts.py` then checks the 100 B13 prompts are token-for-token the ones
Experiment 3 sent to vLLM.

Mac model server (keep it running; it loads step 1 and v2, about 21 GB):

```
.venv/bin/python <prototype>/macserver/serve.py --port 18500
```

GPU: start the two vLLM servers on gpu-02 as in Experiment 3, check `nvidia-smi` first for a
free GPU, then open the tunnel from the Mac (VPN on):

```
ssh -N -L 18431:localhost:18431 -L 18432:localhost:18432 nawat-gpu02
```

Then:

```
NAWAT_BACKEND=auto docker compose up --build      # NAWAT_GPU_KEY set in .env
```

The containers reach the Mac server and the tunnel through `host.docker.internal`.

## Parts

| Folder | What |
| --- | --- |
| `api/nawat/api.py` | FastAPI: login and roles, requirement reading, initiative versions, BM25 candidates, jobs, answer changes, approval, releases |
| `api/nawat/drafts.py` | One answer per requirement from its checks, answer changes, the content hash the reviewer approves |
| `api/nawat/worker.py` | Job worker: SKIP LOCKED claim, renewed lease, each row saved once, lease-checked finalize (same logic as Experiment 2) |
| `api/nawat/backends.py` | Where a row gets its label: replay, GPU, Mac, and the GPU-then-Mac router |
| `api/nawat/prompts.py` | The step 1 and step 2 prompts, copied exactly from the experiments |
| `macserver/serve.py` | Mac model server: the same API as vLLM, answered by MLX |
| `api/nawat/snapshot.py` | The 31 profiles, BM25 (SQLite FTS5, same query as the NLP retrieval stage), row building |
| `api/nawat/schema.sql` | PostgreSQL tables (architecture Section H.2) |
| `web/` | React portal (one-page journey, needs map in `web/src/Map.jsx`), served with the API behind Caddy on one port |
| `tools/eval_extract.py` | Test of requirement reading on the 18 example briefs against hand-written requirements |
| `data/` | Frozen snapshot, example briefs (gold labels removed), replay answers. Rebuilt by `tools/build_data.py` |

Settings are environment variables (`api/nawat/config.py`); the important one is
`NAWAT_BACKEND` = `replay` | `gpu` | `mac` | `auto`.

## Tests

```
cd api
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
NAWAT_DSN="host=localhost port=5432 user=nawat password=<your test password> dbname=nawat" \
NAWAT_DEMO_PASSWORD=<any> NAWAT_DATA=../data NAWAT_REPLAY_DELAY=0 pytest -q
```

The test wipes the database it points at. It covers the whole flow (run, repeat Run returns the
same job, 100 rows with the same label counts as Experiment 1, correction changes the hash,
stale-hash approval refused, owner cannot approve, rollback and promote), rows without a saved
answer failing visibly, and cancelling a running job. `test_live.py` runs the live path against
stand-in model servers: GPU only, GPU down from the start (all rows on the Mac), and the GPU
failing part-way (the rest finish on the Mac).

## Not yet in

Grafana and Prometheus, the backup service (the restore drill passed separately: 1.3 GB in 54 s),
a timed rollback and worker crash test, HTTPS and hosting for colleagues.
