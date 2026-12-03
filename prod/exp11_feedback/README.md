# Experiment 11: ablation of the serving choices, and the load targets measured again (feedback points 6 and 7)

**Run on gpu-01 on 3 December 2026.** Raw files in `results/` (all JSON, keys stripped; `results/report_output.md`
is `python3 report.py`). Release v2, batch-invariant mode on, vLLM 0.13.0, A100-SXM4 40 GB cards.

## Questions

1. **Ablation (feedback 7).** Which of the serving choices actually earns its place: sending a check's rows together,
   prefix caching, the step-1 filter (two-step cascade), and tensor parallelism (TP)? Each one is added on its own,
   on the same brief and the same day, and measured for time, GPU use, work done and effect on the answers.
2. **Load (feedback 6).** Do the targets hold through the real app, repeated, and with different briefs instead of
   the same brief 20 times? NFR2: 20 checks at once, p95 ≤ 180 s. NFR1: 5 at once, p95 ≤ 90 s.

## Setup

**Ablation** (`ablation.py`, `run_ablation.sh`): runs inside the serve pod next to vLLM, with the app's own model
code (`nawat.backends.run_step1 / run_step2 / check`, same prompts, tokenizers, retries and limits), on brief B13's
100 rows (the rows and 5 systems the app builds; `../exp10_scale/incluster/b13_rows.json`). One check alone per
repeat, 3 repeats per setup, after one unmeasured warm-up check per server start. A fresh vLLM `cache_salt` per
repeat stops a repeat from reusing the previous repeat's cache, so prefix caching only helps **inside** a check,
as it would for a new brief.

| setup | rows | prefix cache | step-1 filter | step 2 runs on | server start |
| --- | --- | --- | --- | --- | --- |
| A | one at a time | off | off (every row to step 2) | 1 card of its own | S1: `serve_2gpu.yaml`, `PREFIX_CACHE=0` |
| B | together (128 in flight, as the app) | off | off | 1 card | S1 |
| C | together | on | off | 1 card | S2: `serve_2gpu.yaml` |
| D | together | on | on | 1 card (step 1 on another) | S2 |
| E = deployed | together | on | on | 2 cards (TP=2), step 1 shares card 0 | S3: `serve_tp.yaml`, `TP_UTIL=0.55` |

`PREFIX_CACHE=0` is a new switch in `deploy/kai/serve_kai.sh` (experiment only). Step-2 KV cache: 178k tokens on one
card (S1, S2), 269k with TP (S3).

**Cards.** KAI first handed the pod gpu-01's card with 33.7 GB in use outside the scheduler again (as on 9 and 22
Nov), which leaves one clean card and makes TP impossible. All three starts therefore asked for 3 cards
(`GPUS=3`); every start got 3 clean cards and used 2 of them, the third stayed idle. The same 3 cards were not
guaranteed between starts.

**GPU-seconds per check**, two ways: *held* = each stage's time × the cards its model sits on (A-C: step 2, 1 card;
D: step 1 on 1 card + step 2 on 1; E: step 1 on 1 + step 2 on 2); *busy* = utilisation sampled every 0.5 s by
nvidia-smi, summed over the cards.

**Label agreement vs E**: share of the 100 rows with the same final label, averaged over all 3 × 3 pairs of repeats
(rows that failed in either run left out). E vs E (its own 3 pairs) is the noise floor: identical runs already
differ on 15-25% of labels (Experiments 4-6).

**Load through the app** (`run_app.sh`, `run_app_rest.sh`, `tools/load_test.py`): the deployed stack on the Mac
(backend `auto`, autoscaler max 8 workers, demo logins and `NAWAT_MAX_PER_USER=10` for the run only, restored after),
the TP servers (S3), reached through a NodePort Service and a small TCP forwarder on the login node (`tcpfwd.py`)
behind the Mac's usual SSH tunnel, so no `kubectl port-forward` sits in the path. Each check is a new initiative
through the API, like a browser. Runs: B13 × 20 at once, 3 runs; mixed briefs (all 10 example briefs in turn) × 20,
2 runs; mixed × 5, 3 runs.

## Results

### 1. Ablation (B13, one check alone, 3 repeats; mean and range)

| setup | s per check | GPU-s held | GPU-s busy | rows to step 2 | step-2 tokens read / written | prefix-cache hits | rows failed (of 300) | same label as E |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 415.8 (404-428) | 415.8 | 365.4 | 100 | 332k / 53.2k | 0% | 7 | 58% (48-64%) |
| B | 94.7 (89-103) | 94.7 | 89.6 | 100 | 332k / 53.2k | 0% | 6 | 52% (37-64%) |
| C | 25.9 (24-27) | 25.9 | 22.9 | 100 | 332k / 53.1k | 95% | 3 | 54% (46-63%) |
| D | 21.9 (21-23) | 21.9 | 18.5 | 51 (50-53) | 171k / 26.9k | 94% | 0 | 77% (75-79%) |
| **E (deployed)** | 22.3 (20-26) | 43.4 | 39.4 | 49 | 163k / 26.8k | 94% | 2 | E vs E: 77% (76-78%) |

Failed rows are step 2 hitting the 1,500-token answer limit (normal; the app sends those to the Mac).

Agreement split by the rows E's step 1 passes in all 3 runs (42 rows) and the rows it filters out in all 3 (44):

| setup | same label as E, rows E sends to step 2 | same label as E, rows E filters | repeats of the same setup agree |
| --- | --- | --- | --- |
| A | 67% | 55% | 63% |
| B | 64% | 45% | 60% |
| C | 62% | 52% | 57% |
| D | 64% | 100% | 76% |
| E | 63% | 100% | 77% |

What each choice does:

- **Rows together (A → B): 4.4× faster** (416 → 95 s), the same work (same tokens). The GPU writes many answers at
  once instead of one.
- **Prefix caching (B → C): 3.7× faster** (95 → 26 s). Inside one check, 95% of step 2's prompt tokens are shared
  (instructions, examples, the brief and the system's passages), so the GPU reads each shared part once.
- **Step-1 filter (C → D): 1.2× faster, half the step-2 work** (100 → 51 rows, 332k → 171k tokens read, 53k → 27k
  written). Smaller in time than in work, because one check alone does not fill the GPU; under load the halved work
  is what counts. It is also the one choice that **changes the answers**: on rows the filter drops, step 2 alone says
  no_bearing only about half the time (A-C: 59-72 of ~130 such labels), mostly "unknown" otherwise, and repeats of the
  no-filter setups agree only 57-63% with each other, against 76-77% with the filter. The filter's answers are close
  to deterministic; step 2's are not.
- **Tensor parallelism (D → E): no faster for one check** (21.9 vs 22.3 s), **twice the GPU-seconds** (22 vs 43 held),
  same answers (77% vs E's own 77%). What TP adds is memory: 269k tokens of step-2 KV cache instead of 178k, i.e. room
  for more checks at once. This run did not test whether that helps under load (no 20-at-once run on D today).
- **Batching, prefix caching and TP do not change the answers** beyond run-to-run noise: on the rows that reach step 2,
  every setup agrees with E 62-67% of the time, the same as E with itself (63%).

**Correction to Experiment 10.** Exp 10 reported TP "about 20% faster" for one check (21.9-24.7 s vs 28.3-29.6 s).
Its baseline was both models on one shared card, or one model per card measured through the app (28.4 s). Here, on the
same day with the same harness, one model per card (D) is as fast as TP (E). Exp 10's 20% is not reproduced against a
card of its own; it holds only against the shared-card setup (A of Exp 10).

### 2. Load through the app (TP servers, 8 workers max)

| run | checks | briefs | p50 s | p95 s | max s | target | within target | rows failed | rows on GPU / Mac |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B13 run 1 | 20 | B13 | 175 | **272** | 285 | 180 | 11 / 20 | 1 | 1,934 / 65 |
| B13 run 2 | 20 | B13 | 132 | **193** | 199 | 180 | 16 / 20 | 0 | 1,988 / 12 |
| B13 run 3 | 20 | B13 | 147 | **221** | 240 | 180 | 14 / 20 | 0 | 1,978 / 22 |
| mixed run 1 | 20 | all 10 | 231 | **300** | 319 | 180 | 6 / 20 | 1 | 1,934 / 36 |
| mixed run 2 | 20 | all 10 | 175 | **381** | 388 | 180 | 10 / 20 | 0 | 1,955 / 16 |
| mixed × 5, run 1 | 5 | B1-B5 | 93 | **136** | 144 | 90 | 2 / 5 | 1 | 516 / 7 |
| mixed × 5, run 2 | 5 | B1-B5 | 124 | **161** | 165 | 90 | 2 / 5 | 1 | 513 / 10 |
| mixed × 5, run 3 | 5 | B1-B5 | 60 | **66** | 67 | 90 | 5 / 5 | 0 | 523 / 1 |
| one alone (warm-up) | 1 | B13 | 23 | 23 | 23 | - | - | 0 | 100 / 0 |

Every check finished as a draft (116 checks, 4 rows failed). "Rows on Mac" are rows whose GPU answer hit the
1,500-token limit and were answered again on the Mac (by design); they are 0.5-3% of rows.

- **NFR2 is not met through the app: p95 193-272 s for B13, 300-381 s for mixed briefs**, against 180 s. Exp 10's
  176 s (one in-cluster run, no app) and "about 185 s through the app" (an estimate: 176 s + ~9 s app overhead) are
  superseded by these measured runs.
- Why: **waiting for a worker.** With 8 workers and 20 checks, the second wave waits for the first: wait p50 61-72 s
  (B13), 87-90 s (mixed), up to 192 s. Step 2 per check also slows under load (p50 54-83 s against 20 s alone), because
  the GPU writes for 8 checks at once. Throughput: 4.2-6.0 checks/min for B13 (wall 200-287 s for 20).
- **Different briefs are harder**: mixed briefs send ~70 rows per check to step 2 against 49 for B13 (+45% step-2 work)
  and share less prompt across checks, so p95 rises by about half (mean 229 → 340 s).
- **NFR1 with different briefs: met in 1 of 3 runs** (p95 136, 161, 66 s against 90 s). With 5 at once nobody waits
  for a worker (wait p50 0.4-2.2 s); the time is step 2, and the first two runs were slower than the third for the same
  5 briefs (step 2 p50 92-114 s vs 54 s). The cause is not known; possible causes are other tester activity on the
  app and the first runs filling the prefix cache. Exp 9's 78 s was one run of the same brief.
- Run-to-run spread is large (B13 p95 193-272 s for identical runs), so one run is not enough to claim a target.

Two VPN drops on the Mac (12:35-12:57 and 13:18-13:33 UTC) cut the GPU path during one B13 run and one mixed run.
Those runs fell back to the Mac and were **discarded**: their unfinished checks were cancelled and the runs repeated.
`tools/load_test.py` now saves after every run, so a later failure no longer loses earlier runs.

## What would fix NFR2 (proposal, not built)

The evidence: under load the time is queue + step 2, and step 2 is decode-bound (Exp 10: 99.7% of model time is
writing ~530 tokens per row). TP does not shorten a check (section 1) and costs two cards.

1. **Two step-2 replicas instead of TP (data parallel).** Run one step-2 server per card (setup D's server, twice) and
   spread rows over both. Section 1 shows one card alone is as fast as TP for a check, at half the GPU-seconds; two
   independent replicas should roughly double the decode throughput that a queue of 20 needs, where TP only doubles the
   memory. This is the first thing to test: 20 at once on 2 × D vs E, same day, 3 runs.
2. **More workers only together with (1).** 4 → 8 workers cut the wait (Exp 10: 95 → 66 s) but made each check's
   step 2 slower (41 → 64 s); today the GPU is already busy for 8 checks at once. More workers on the same GPU move the
   time from the queue into step 2.
3. **Less to write.** Step 2 writes ~530 tokens of reasoning per row. A tighter reasoning budget or a smaller
   `max_tokens` with the Mac retry for the few long ones would cut decode time directly; it changes the answers, so it
   needs a new release check (the release gate).
4. **Admission at the real capacity.** The admission limit (20 active) could be set to what the GPU finishes in
   180 s (about 12-15 checks on today's numbers); the rest would queue visibly instead of all missing the target.

## Files

| file | what |
| --- | --- |
| `ablation.py` | in-pod ablation harness (setups A-E, cache salt, GPU trace, vLLM counters) |
| `run_ablation.sh` | Mac driver: the three server starts, bundle copy, follow, fetch (`GPUS=3`, `RESUME=1`) |
| `run_app.sh`, `run_app_rest.sh` | app load runs and the settings change/restore; `_rest` is the part repeated after the second VPN drop |
| `run_restore.sh` | back to the normal serving setup (`serve_2gpu.yaml`, port-forward) |
| `tcpfwd.py` | TCP forwarder used on the login node during the app runs |
| `report.py` | the tables above, `results/summary.json` |
| `results/ablation/S1..S3/` | per-repeat JSON (times, tokens, GPU trace, every row's label), `serverinfo_*.txt` (cards, KV cache) |
| `app20.json`, `mixed20.json`, `mixed20b.json`, `mixed5.json`, `warm_app1.json` | `load_test.py` output per run (stage times, rows by server, per-row labels) |
| `results/app.log`, `results/run_*.out`, `results/ablation/mac.log` | run logs |
