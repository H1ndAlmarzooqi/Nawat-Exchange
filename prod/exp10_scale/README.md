# Experiment 10: tensor parallelism, worker autoscaling, Mac overflow (final deliverable)

**Status: code ready and tested locally; the GPU run on gpu-01 is not done yet.** Numbers go in `RESULTS.md`
once `run.sh` has run (`report.py` prints the tables).

## Why

The submitted setup missed the 20-at-once target on gpu-01 (Experiment 9: p95 228 s vs 180 s). Experiment 9's
own stage times say why, and it is two things, not one:

1. **Waiting for a worker.** With 4 fixed workers, a check at 20 at once waited 103 s (p50) before any model
   call, and its model work (step 2) took 44 s. Most of the time was the queue.
2. **Little GPU memory for step 2.** Both models shared one 40 GB card (only one clean card was free), so the
   30B step-2 model had 4.5 GiB of KV cache (49,008 tokens) instead of ~18 GiB on a card of its own. More
   checks at once would slow each other down there.

v2's two models need about 23 GB of weights (15.7 + 7.6 GiB); "56 GB" in Experiment 3 was the memory budget
given to vLLM on an 80 GB card, not a requirement.

## What changed

| Part | Where | What |
| --- | --- | --- |
| Tensor parallelism | `prototype/deploy/kai/serve_tp.yaml`, `serve_kai.sh` (`WHICH=tp`) | Step 2 split over 2 A100 40 GB cards (`--tensor-parallel-size 2`, NVLink), 0.60 of each card; step 1 on the first card (0.30). Needs both cards clean, else falls back to one model per card. |
| Model-agnostic serving | `serve_kai.sh` | `STEP1_MODEL`, `STEP1_ADAPTER`, `STEP2_MODEL` env (a fine-tuned model swaps in without editing scripts); `BATCH_INVARIANT=0`, `SPEC_NGRAM=k`, `ONE_CARD=1` for the experiment; `start.sh` takes `EXTRA_ENV="K=V ..."`. |
| Worker autoscaling | `prototype/api/nawat/autoscale.py`, `docker-compose.yml` | One supervisor per worker container keeps `NAWAT_WORKERS_MIN`..`NAWAT_WORKERS_MAX` worker processes, one per waiting or running check; scales down only idle workers after `NAWAT_SCALE_DOWN_AFTER` s; replaces dead workers. Events in the audit log (`scale_up`, `scale_down`). |
| Mac overflow | `autoscale.overflow_take`, `worker.claim_overflow` | In auto mode one extra worker sends the **newest** waiting check to the Mac, only while it would finish sooner there: place in queue ≥ `overflow_position(W, gpu_s, mac_s)`, with `gpu_s`/`mac_s` the medians of recent finished checks (defaults 45 s / 600 s). Example: 4 workers, 45 s vs 600 s → place 49. The job's backend becomes `mac`; audit `overflow_to_mac`. |
| Bug found under load | `snapshot.py` | The API ranked systems on one SQLite connection shared by request threads; with 10 checks started at once one request failed with HTTP 500 (`bm25()` returned None). Now behind a lock; regression test runs 400 rankings from 16 threads. |
| Load test | `prototype/tools/load_test.py` | Uses B13's exact title (a tag in the title changed the 5 proposed systems for 3 of 10 checks); saves per-row labels, tokens and latency. |

We do not control the cluster, so the autoscaler scales what we own (worker processes and the Mac), not GPU
servers. The maximum number of workers is the GPU's limit: beyond it, checks only slow each other down.

## Tests (no GPU)

- `api/tests/test_autoscale.py` (9 tests, real PostgreSQL): scaling rule, scale-down delay, overflow
  position against the wait formula, the overflow claim (newest check only, only from the computed place,
  fixed-backend checks untouched, job really runs on the Mac, skips while the GPU is down), the supervisor
  scaling real worker processes 1 → 3 → 1 for a burst of 6 checks, and replacing a killed worker. Whole suite:
  134 passed.
- Full stack in Docker, replay mode (`local_replay/`): 10 checks at once → the supervisor went 1 → 4 workers
  (`scale_up`, 8 waiting + 1 running) and back to 1 after the quiet period (`scale_down`), twice; all 10 drafts,
  0 failed rows. Worker-kill drill with the autoscaler: worker process killed with SIGKILL at 14/100 rows, the
  supervisor replaced it, the replacement finished the check from the lease (14 rows kept, 100/100, 73.5 s).

## The GPU run (`run.sh`, ~80 min of 2 borrowed A100 40 GB cards)

| Phase | Setup | Max workers | Loads |
| --- | --- | --- | --- |
| A | both models on one card (the submitted setup, same day) | 4 | alone x3, 5, 10, 20 |
| B | one model per card | 8 | alone x3, 20, 40 |
| C | step 2 split over 2 cards (TP=2) | 4, 8, 12 | 4: 20, 40 (overflow case); 8: alone x3, 5, 10, 20, 40; 12: 40 |
| D | C + speculative decoding (n-gram, 4 draft tokens) | 8 | alone x3, 20 |

Each load also records vLLM's own prefill/decode counters for step 2 (`vllm_metrics.py`) and a GPU trace. "Alone
x3" runs give per-row labels, so `report.py` can say whether the answers change between setups (identical runs
already differ on ~15-20% of final labels, Experiment 4-6, so a setup only "changes answers" if it differs
clearly more than that).

Risks we know before running: batch-invariant mode may refuse TP=2 (then `run.sh` retries without it, and the
answers' repeatability must be reported for that setting); the borrowed second card can be taken back mid-run
(the app falls back to the Mac; the run would be repeated); KAI may hand us the card with ~34 GB used outside
the scheduler, in which case `tp` falls back to one model per card (recorded in `serverinfo_*.txt`).

## Speculative decoding: why we do not ship it (draft; numbers from phase D to be added)

What we already measured points the other way from "inputs are long, outputs are short": step 2 *writes*
about 510 reasoning tokens per row (Experiment 1) while its ~3.3k-token prompt is 95-100% prefix-cached
(Experiment 3), so for one check alone most model time is decoding, the part speculative decoding speeds up.
We still do not ship it, because (1) the target we miss is under load, where step 2 already runs up to 256 rows
in one batch (Experiment 7) and the GPU is busy computing; checking draft tokens then costs extra compute and
the gain shrinks or reverses; (2) one check alone already takes 20-32 s against the 90 s target; (3) it changes
the arithmetic, so it would need a new release check, and our untouched test rows are used up. Phase D measures
the acceptance rate and the time alone and at 20 at once, so this paragraph can cite our own numbers.
