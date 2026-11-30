# GPU capacity and repeatability: Experiments 4 to 7 (1 and 3 November 2026)

**Update 3 November (Experiment 7): the step-1 wait in Experiments 4-6 was our single-process test client, not the servers. See section 0. Treat the Exp 4-6 step-1 times under load as a test-client artefact.**

## 0. Experiment 7: several client processes (3 November, GPU 7, Exp 4 A servers)

| test | assessments | p50 s | p95 s | step 1 s | step 2 s | wall s | assessments/min |
|---|---|---|---|---|---|---|---|
| 1 client process x 20 | 20 | 190.5 | 196.2 | 87.5 | 94.0 | 196.8 | 6.1 |
| 4 processes x 5 | 20 | 116.9 | 133.1 | 7.9 | 101.9 | 134.8 | 8.9 |
| 8 processes x 5 | 40 | 191.2 | 262.7 | 9.1 | 171.8 | 264.5 | 9.1 |

- The single client process used a full CPU core (84% average, 100% peak). The step-1 server never queued a request (Running/Waiting 0 in every log line) and its API server used 2% CPU.
- With the client fixed, step 2 is the real ceiling: 256 requests running (its cap) the whole time, up to 1,737 waiting, KV cache ~52% full. Raising the cap to 512 did not help in Exp 4.
- **One GPU tops out at about 9 assessments per minute (~6.6 s of GPU time each).** 40 at once: p50 191 s instead of 440-518 s.
- 8 processes: 13 requests hit a connection error and were re-sent automatically; all 40 assessments completed.
- For the app: send model requests from several worker processes (not one), and add a second GPU running step 2 for more than ~9 per minute.


Setup in all runs: v2 on gpu-02 (A100 80 GB), vLLM 0.13.0, step 1 = Qwen3-4B + step-1 adapter (cutoff 0.50), step 2 = Qwen3-30B-A3B-GPTQ-Int4, batch-invariant mode, prefix caching on unless stated. One assessment = brief B13, 100 rows, about 50 of which reach step 2. Each setting was run once (single repeats), so differences under about 5% are noise. Raw results: `raw/exp4_raw.tgz`, `exp5_raw.tgz`, `exp6_raw.tgz`, `exp6b_raw.tgz`, `exp7_raw.tgz` with the run logs `raw/exp*.log` (copied from the Mac's `prompt_test/arch_exp1/` on 30 Nov 2026; the vLLM server logs are left out because they print the GPU access key). Each archive holds the per-assessment JSON from `client.py` and the GPU trace. The table below shows p50; the archives also hold p95 for every run (Exp 4 A: 5 at once p95 43.0 s, 10 at once 88.0 s, 20 at once 206.1 s; Exp 4 B: 20 at once 190.3 s, 40 at once 514.1 s).

## 1. Time per assessment when several run at once

p50 = the median wait one user sees. Step 1 and step 2 are mean seconds per assessment.

| run | setting | at once | p50 s | step 1 s | step 2 s |
|---|---|---|---|---|---|
| Exp 3 run 2 | old client (one shared connection pool) | 20 | 230 | 140 | 79 |
| Exp 4 A | separate connection pools | 1 | 20-24 | 0.4 | 19-21 |
| Exp 4 A | separate connection pools | 5 | 41 | 7 | 34 |
| Exp 4 A | separate connection pools | 10 | 83 | 24 | 57 |
| Exp 4 A | separate connection pools | 20 | 190 | 91 | 84 |
| Exp 4 B | + step 2 max 512 rows at once | 20 | 185 | 86 | 81 |
| Exp 4 B | + step 2 max 512 rows at once | 40 | 440 | 341 | 125 |
| Exp 5 A | + step 1 more memory (0.30) and bigger chunks (16,384 tokens) | 20 | 191 | 86 | 94 |
| Exp 5 A | same | 40 | 518 | 328 | 160 |
| Exp 6 part 2 | step 1 on its own GPU (GPU 2), step 2 alone on GPU 7 | 20 | 192 | 92 | 85 |
| Exp 6 part 2 | same | 40 | 531 | 327 | 173 |

What this says:
- Separate connection pools cut 20 at once from 230 s to about 190 s. Nothing after that helped: neither a higher step-2 row limit, nor more step-1 memory, nor bigger chunks, nor a separate GPU for step 1.
- Throughput is best at 5 to 10 assessments at once, about 9 s of GPU time per assessment (roughly 6 to 7 assessments per minute on one GPU).
- Beyond 10 at once, most of the wait is step 1. Step 1 alone handles 100 rows in 0.4 s, and its GPU sat almost idle (5% average use) while it took 327 s at 40 at once. So the step-1 wait is not GPU work. The remaining suspects are on the CPU side: the vLLM API server process, or the single-process test client. Not tested yet. If it is the test client, real capacity is better than these numbers.
- Under load, about 0.6 to 0.9 rows per assessment hit the 1,500-token limit and come back without a label.

## 2. Repeatability: same rows run twice, same settings

| comparison | step-1 decisions same (of 100) | final labels same (of 100) |
|---|---|---|
| Exp 3 run 2, one at a time vs together | 98-100 | 83-87 |
| Exp 4, single runs, 6 pairs | 98-100 | 77-85 |
| Exp 5, single runs, prefix cache on, 3 pairs | 100 | 83-90 |
| Exp 5, single runs, prefix cache off, 3 pairs | 99-100 | 81-85 |
| Exp 6 part 1, rows sent one at a time, 1 pair | 93 | 79 |
| Exp 5, 20 at once vs single run | 91-100 | 76-87 |

What this says:
- About 15 to 20 of 100 final labels change between identical runs, so about a third of the roughly 50 rows that reach step 2. Byte-identical step-2 answers are rare (0 to 4 of about 50); the reasoning text drifts after a few hundred characters even at temperature 0.
- Ruled out as the cause: prefix caching (Exp 5) and sending rows together (Exp 6 part 1). The GPU run itself is not deterministic for this model; the exact mechanism is not pinned down.
- Step-1 values come in steps of about 0.03, so rows that score right at the 0.50 cutoff can flip.
- The overall score is much more stable than single rows: on 338 unseen rows the GPU scored macro-F1 0.576 vs 0.579 on the Mac (Exp 3 release check 3, passed).

## 3. What to use

- Keep: separate connection pools for the two models, prefix caching on, batch-invariant mode, default step-2 row limit (256).
- In the app: an admission queue that runs at most about 5 to 8 assessments at once per GPU and shows each user their place and an estimated wait (about 9 s of GPU time per assessment ahead of them).
- Capacity beyond about 6 to 7 assessments per minute: a second GPU through the KAI scheduler (a second copy of both models), or first rule out the client as the limit (several client processes against the same servers, a short test on one GPU).
- Repeatability: report it in the write-up as measured row-level noise (about 15 to 20% of final labels), with the stable overall score. For rows that matter, the reviewer screen already lets a person check and change labels.
