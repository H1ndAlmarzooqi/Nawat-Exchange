# Experiment 10 results (gpu-01, 15-16 Nov 2026)

Raw files, what ran in each phase and the failed tries: `results/README.md`. Full tables: `results/report_output.md`
(`python3 prod/exp10_scale/report.py`). All phases got 2 clean A100 40 GB cards; no phase fell back to another mode.
Same app (PR #16), same brief (B13, 100 rows), same release (v2), batch-invariant mode on in every phase.

## 1. One check alone (warm runs)

| setup | step-2 KV cache | one check alone |
| --- | --- | --- |
| A. both models on one card (submitted setup) | 49,008 tokens | 28.3-29.6 s |
| B. one model per card | ~178,000 tokens | 28.4-28.5 s |
| **C. step 2 split over 2 cards (TP=2)** | **269,216 tokens** | **21.9-24.7 s** |
| D. C + speculative decoding (n-gram, 4 tokens) | 262,880 tokens | 28.2-30.3 s |

Tensor parallelism makes one check about **20% faster** (two cards' memory bandwidth for writing the answer). More
memory alone (B) does not change the time of one check. TP=2 needs 0.55 of each card for step 2: at 0.60, card 0
(which also holds step 1 at 0.30) ran out of memory while vLLM warmed up (`results/c_tp_oom_20261116/oom.txt`).

## 2. Twenty checks at once, 4 workers (the submitted worker count)

| setup | p50 s | p95 s | waiting for a worker (p50) | step 2 (p50) | checks/min |
| --- | --- | --- | --- | --- | --- |
| Exp 9, 9 Nov (A setup) | 144.6 | 228.4 | 103.4 | 43.6 | 4.8 |
| A, 15 Nov (auto mode; 1 check went to the Mac, 606 s) | 132.1 | 245.7 (227 without that check) | 86.0 | 39.5 | - |
| **C (GPU only)** | 144.7 | **230.3** | 99.6 | 39.6 | 5.2 |

**With 4 workers, splitting the model does not help under load.** Each check's model time is already ~40 s on any
setup; the rest is the queue for 4 workers. So the 180 s target needs more workers, which the autoscaler provides, on a
GPU setup with room for them (C has 5.5x the KV cache of A).

**Not measured: 8 or 12 workers on the TP setup.** Every concurrent run with 8 workers lost rows because the
`kubectl port-forward` on the login node (the only path from the Mac to the pod) dies on one broken connection and
takes ~5 s to restart. Rows sent in that gap fail and skip step 2, so those runs look faster than they are; the report
marks them "not valid GPU timing" (C4_load40, C8_load5/10/20; 152-846 failed rows each). Fixing it needs a sturdier
path to the pod (a Service, or the load client inside the cluster), then one ~25-minute rerun of C with 8 workers at
20 and 40 at once.

Rerun on 16 Nov (phase E, NodePort Service instead of the port-forward): the servers came up the same as C (step-2 KV
cache 269,216 tokens), and the NodePort answered from the login node the whole time, but the Mac's own SSH tunnel to it
dropped about a minute into the 20-at-once load (369 rows through, then 1,631 of 2,000 rows failed to connect; 40 at
once: all 4,000). Those runs are marked not valid too. `run.sh` then kept that tunnel alive and restarted it
(00331a2), and a second rerun the same evening lost the tunnel again at the start of each burst (1,599 of 2,000 and
2,692 of 4,000 rows failed; 2 restarts), while the pod and the NodePort stayed healthy. Our reading (not tested): a
burst opens hundreds of forwarded connections over one SSH connection from the Mac, and that connection drops. We
stopped there. **8 workers on TP=2 is not measured.** A valid measurement needs the load client on the cluster side
(no Mac tunnel in the path), which is out of scope for this deliverable.

## 3. Speculative decoding: measured, not shipped

vLLM's own counters for step 2 (B13 alone, 3 runs, ~145 step-2 requests):

| | tokens written per row | prefill s (sum) | decode s (sum) | decode share | draft tokens accepted |
| --- | --- | --- | --- | --- | --- |
| C (TP=2) | 550 | 7.1 | 1,584 | 99.6% | - |
| D (TP=2 + n-gram speculative decoding) | 549 | 25.7 | 2,085 | 98.8% | 28.8% |

Step 2 spends 99.6% of its model time **writing** (~550 reasoning tokens per row; the ~3.3k-token prompt is 98-100%
prefix-cached), so the part speculative decoding speeds up is the right one in principle. In practice only 29% of the
drafted tokens were accepted (the reasoning text rarely repeats the prompt word for word, which is what n-gram drafting
guesses from), decode time rose 32% and one check took 28-30 s instead of 22-25 s. Under load the GPU is already busy
with up to 256 rows at once, so the extra verification work would cost more. It would also need a new release check.
A draft model (e.g. a small Qwen3) might accept more tokens; that is a separate experiment, not worth it while one
check alone already meets the 90 s target.

## 4. Do the answers change?

Same final label on rows answered in both runs (B13 alone, 3 runs per setup):

| | within one setup | between setups |
| --- | --- | --- |
| range of means | 79-85% | 78-79% |

Between-setup agreement (A vs C: 77-82%) is within the run-to-run noise we already report (Experiments 4-6: 15-20% of
final labels change between identical runs). TP and speculative decoding do not measurably change the answers.

## 5. What the GPU run found in the autoscaling and fallback (fixed)

| Problem (auto mode, A and B) | Evidence | Fix |
| --- | --- | --- |
| One failed GPU health check sent a whole check to the Mac (606-1,573 s instead of < 1 min): checks 31, 54, 61 | `servers = mac` for auto checks; 346 "gpu down, trying again" log lines in bursts (tunnel, not GPU) | 2be736c: GPU counts as down only after 3 failed checks in a row |
| Overflow sent a check while the Mac was busy (1,175 s) | audit `overflow_to_mac` for 56 at place 14 | 2be736c: overflow only onto an idle Mac |
| Overflow counted the workers running right now (1, about to become 8) | log "GPU 38 s x 1 workers" | 253ba91: use the autoscaler's maximum |

B's 20-at-once p95 (1,530 s) is these Mac detours, not the GPU; GPU-only checks in that run had p50 90 s.

## 6. What to use

- Serving: **TP=2 (`serve_tp.yaml`, TP_UTIL 0.55) when two clean cards are free**: 20% faster alone, 5.5x the KV cache
  of the one-card setup, same answers. One card (A) remains the fallback when only one card is free.
- Workers: autoscaler with `NAWAT_WORKERS_MAX=8` on TP=2, 4 on one card. The 8-worker setting is reasoned from the
  KV-cache headroom and the queue-wait share, not timed (section 2). Whether 20 at once meets 180 s is still open.
- Speculative decoding: off.
