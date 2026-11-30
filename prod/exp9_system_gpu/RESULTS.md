# Experiment 9: the submitted system on the GPU (9 Nov 2026)

**What ran.** `origin/main` at db1fc9e (`prod/prototype`, compose project `nawat`, 4 workers), `NAWAT_BACKEND=auto`
(GPU first, Mac model server `macserver/serve.py` as fallback), release v2 live, limits 20 per user / 40 active.
Every check is a NEW initiative from example B13 (5 hand-written requirements, the 5 proposed systems, 100 rows),
started through the portal API as analyst@ and analyst2@ (alternating) and polled until it left queued/running.

**GPU.** gpu-01 through the KAI scheduler, Hind's own account (`prod/prototype/deploy/kai/serve_2gpu.yaml`).
The pod got 2 borrowed A100 40 GB cards: GPU-98e673b8 already had 33.7 GB used outside the scheduler, so it was
skipped; both vLLM servers ran on the clean card GPU-87148977 (Experiment 3 run-3 flags: batch-invariant,
FLASH_ATTN, max-model-len 8192):

| Server | util | weights | KV cache |
| --- | --- | --- | --- |
| step 2: Qwen3-30B-A3B-GPTQ-Int4 (v2) | 0.55 | 15.7 GiB | 4.49 GiB (49,008 tokens) |
| step 1: Qwen3-4B + step-1 LoRA (also v1) | 0.35 | 7.6 GiB | 4.72 GiB (34,336 tokens) |

GPU 1 memory in use with both servers loaded: 40,132 of 40,960 MiB. This is a **shared 40 GB card**, not the
80 GB card of Experiment 3, so step 2 has about a quarter of its KV room there.

## Results (times in seconds, created_at to finished_at from the API)

| Run | Checks | draft / failed | total p50 | total p95 | queue wait p50 | step 1 p50 | step 2 p50 | rows failed | rows answered by gpu / mac | wall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 alone, run 1 | 1 | 1 / 0 | 31.5 | 31.5 | 0.1 | 0.6 | 30.9 | 0 | 99 / 1 | 32 |
| 1 alone, run 2 | 1 | 1 / 0 | 29.5 | 29.5 | 0.2 | 0.6 | 28.7 | 0 | 99 / 1 | 30 |
| 1 alone, run 3 | 1 | 1 / 0 | 19.6 | 19.6 | 0.0 | 0.6 | 18.9 | 0 | 100 / 0 | 20 |
| 5 at once | 5 | 5 / 0 | 60.6 | 78.3 | 0.3 | 0.6 | 47.6 | 0 | 497 / 3 | 81 |
| 10 at once | 10 | 10 / 0 | 110.4 | 150.2 | 71.9 | 0.7 | 55.9 | 0 | 986 / 9 | 156 |
| 20 at once | 20 | 20 / 0 | 144.6 | 228.4 | 103.4 | 0.6 | 43.6 | 0 | 1,984 / 11 | 252 |

- All 38 checks (3 alone + 5 + 10 + 20) ended as drafts, 3,800 rows saved, 0 failed rows, 0 missing rows; 25 rows were answered by the Mac. (This line said 36 until 30 Nov 2026; the counts come from the JSON files in this folder.) The few rows answered by the Mac are rows the
  worker retried there (auto mode re-sends a row whose GPU answer fails or hits the answer-length limit).
- A check alone takes 20-32 s, almost all of it step 2. With 4 workers, the 5th and later checks wait in the
  queue: from 10 at once the queue wait is the largest part (p50 72 s at 10, 103 s at 20), while step 2 per
  check stays 44-56 s. Throughput at 20 at once: 20 checks in 252 s, about 4.8 checks/min.

## Unplanned GPU drop (gpu_drop_incident.json)

During the first attempt the VPN to the cluster dropped (about 18:51-18:59 UTC), so the GPU became unreachable:

| Check | What happened | total | rows gpu / mac | failed |
| --- | --- | --- | --- | --- |
| 4 | before the drop | 33 s | 100 / 0 | 0 |
| 5 | GPU lost mid-run, auto fell back to the Mac | 553 s | 51 / 49 | 0 |
| 6 | GPU unreachable for the whole check | 625 s | 0 / 100 | 0 |

Those three were rerun after the VPN came back (the table above). The fallback finished every row; nothing failed.

## Found while running

- `docker-compose.yml` does not pass `NAWAT_MAX_PER_USER` / `NAWAT_MAX_ACTIVE` from `.env` to the API, so the
  documented limits stay at their defaults (5 / 20); the first 20-at-once attempt got HTTP 429 after 5 per user.
  For this run a local, uncommitted `docker-compose.override.yml` passed them to the api service. **Fixed after
  the run:** `docker-compose.yml` now passes all limit and retry settings, and the worker count is `NAWAT_WORKERS`.
- `deploy/kai/start.sh` ran `kubectl wait` before the pod existed ("no matching resources"); fixed (it now waits for
  the pod to appear first), in the repository too.

## Commands (from prod/prototype, NAWAT_DEMO_PASSWORD from .env)

    python3 tools/load_test.py --n 1 --repeat 3 --tag single --out ../exp9_system_gpu
    python3 tools/load_test.py --n 5  --tag load5  --out ../exp9_system_gpu
    python3 tools/load_test.py --n 10 --tag load10 --out ../exp9_system_gpu
    python3 tools/load_test.py --n 20 --tag load20 --out ../exp9_system_gpu

Afterwards: `deploy/kai/stop.sh` (Job, key secret and vLLM logs deleted, GPUs returned), tunnel closed, app
back to `NAWAT_BACKEND=mac`.
