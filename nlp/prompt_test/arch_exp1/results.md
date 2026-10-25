# Architecture experiment 1: time for one assessment, one row at a time vs batched

One assessment = brief B13 x every component of its BM25 top-5 profiles P24, P11, P1, P10, P2 = 100 rows. Timing only, no scoring. Times exclude model load and one warm-up row. Step 1 = Qwen3-4B + fair-test step-1 adapter (fair/adapters_bearing_bal), threshold 0.4073 (fair/raw_H.json), as in I2. Step 2 = I2 prompt (rules_v3 + 12 examples, searched quotes, thinking on, greedy, max 1500 tokens); v1 = Qwen3-4B-4bit, v2 = Qwen3-30B-A3B-4bit.

| release | mode | N | total s | total min | step-1 s | step-2 s | rows to step 2 | gen tokens | tokens/s (step 2) | peak GB | load s (step1+step2) | step-1 keep same as seq | label same as seq |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 | seq | 1 | 448.9 | 7.48 | 47.5 | 401.4 | 49 | 21579 | 53.8 | 5.88 | 2.5+0.7 | - | - |
| v1 | batch | 8 (prefill 8) | 422.3 | 7.04 | 51.6 | 370.6 | 52 | 24526 | 66.2 | 17.47 | 2.2+0.7 | 95/100 | 85/100 (37/48 of rows both sent to step 2) |
| v1 | batch | 16 (prefill 8) | 407.0 | 6.78 | 56.8 | 350.2 | 50 | 24869 | 71.0 | 27.73 | 2.4+0.7 | 91/100 | 78/100 (28/45 of rows both sent to step 2) |
| v2 | seq | 1 | 489.6 | 8.16 | 40.5 | 449.1 | 49 | 24970 | 55.6 | 20.79 | 2.5+4.3 | - | - |
| v2 | batch | 8 (prefill 2) | 431.4 | 7.19 | 39.1 | 392.2 | 52 | 28651 | 73.0 | 28.82 | 2.4+4.3 | 95/100 | 80/100 (31/48 of rows both sent to step 2) |

**Runs that did not finish** (GPU out of memory, `RuntimeError: [METAL] ... Insufficient Memory`; logs kept as `log_*_OOM.txt`):

| release | mode | N | what happened |
|---|---|---|---|
| v1 | batch | 32 (prefill 8) | step 1 done (50 kept), crashed ~8 min into step 2 with 1 row finished |
| v2 | batch | 8 (prefill 8) | crashed in a later prefill after 15/52 step-2 rows; rerun once with prefill 2 = the row in the table |
| v2 | batch | 16 (prefill 8) | crashed early in step 2 (1 row finished); not retried, since v2 batch 8 already peaks at 28.8 GB |
| v2 | batch | 32 | not run (skipped for memory, as the plan said) |

The real memory ceiling is not 36 GB: MLX reports `max_recommended_working_set_size` = 29.0 GB on this M4 Max, and runs crash when they go past it. v2 keeps both models loaded (4B step-1 model + 30B MoE ≈ 19.4 GB), which leaves ~9.5 GB for KV caches and prefill.

## What the numbers say

- **Batching saves little here: 6–9% at best.** v1: 449 s one at a time → 422 s (batch 8) → 407 s (batch 16). v2: 490 s → 431 s (batch 8). Step-2 throughput rises only from 54–56 to 66–73 tokens/s. Likely reason: every row carries a ~3.3k-token prompt (rules + 12 examples) plus up to 1.5k thinking tokens, so each decode step reads the KV caches of all rows in the batch as well as the weights. Bigger batches add memory traffic rather than free work. Prefill of 8 long prompts at once also stalls generation.
- **Batched step 1 is not faster** (40–57 s vs 41–48 s for 100 rows; ~0.4–0.5 s per row either way).
- **Batched runs do not give the same answers.** Step 1 flips 5–9 of 100 keep/drop decisions: P(yes) comes from bf16 logits in ~0.03 steps, and the threshold 0.4073 sits exactly on a common value, so tiny kernel differences flip borderline rows. In step 2, among rows sent to step 2 in both runs, only 58–77% get the same label (37/48, 28/45, 31/48). Greedy thinking chains drift once one token differs. Batched runs also ran into the 1500-token cap more often (1–3 rows each, all unparseable; 0 in either one-at-a-time run). No scoring was done, so this does not say which is better, only that batching changes the outputs.
- **v2 costs only ~9% more time than v1 one at a time** (490 s vs 449 s; the 30B MoE has ~3B active parameters and ran at 56 vs 54 tokens/s, with ~16% more thinking tokens per row: 510 vs 440). It needs 20.8 GB vs 5.9 GB.
- Step 1 kept 49/100 rows in both one-at-a-time runs (same 49 rows). Model load is 3 s (v1) / 7 s (v2) from the disk cache.

## Setup details

- Rows: `rows.json`, built by `exp1.build_rows()`. This Mac has no briefs.json / profiles.json / retrieval results, so the 100 rows were rebuilt from the labelled row files (train, dev100, test_heldout, test_new_LOCKED, gate_G1G2, examples10): B13's 5 requirements × the 4 components of each of P24, P11, P1, P10, P2. Component text, maturity and quotes are copied from that profile's rows in other briefs. P1 had two versions differing only by a "[synthetic]" tag on quote Q1.S1; the majority version was used. The top-5 profile list was taken from the brief as given, not re-derived. 60 of the 100 rows have gold labels (P24/P11/P10); the 40 P1/P2 rows have none. Not scored anyway.
- Step 1 adapter/threshold: the fair-test adapter `finetune/fair/adapters_bearing_bal` with threshold 0.4073 from `fair/raw_H.json`, i.e. what I2 and `final_compare.py` use. B13 is a training brief for this adapter, so step-1 decisions on B13 are optimistic. That doesn't matter for timing, apart from how many rows reach step 2.
- v1 loads two Qwen3-4B copies (with and without adapter); v2 loads the 4B step-1 model plus the 30B MoE. Both stay loaded for the whole run.
- seq mode: `fair.p_yes` per row, then `stream_generate` per kept row (as in improve.py / final_compare.py). batch mode: step 1 right-padded in chunks of N via the full `model(x)` call, reading logits at each row's last real token; step 2 through mlx_lm `BatchGenerator` (continuous batching, at most N rows generating, prefill in groups of min(N, 8) unless `--prefill-size`).
- Warm-up: step 1 on one batch/row plus 32 step-2 tokens through the same code path; not timed. Peak memory = `mx.get_peak_memory()` reset after load and warm-up (includes weights).

Versions: mlx 0.32.3, mlx_lm 0.32.0. Machine: Hind's Mac, 36 GB unified memory (other apps were open; nothing else heavy started by me).

## Commands (from the project folder)

```
.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode seq --batch-size 1
.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode batch --batch-size 8
.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode batch --batch-size 16
.venv/bin/python prompt_test/arch_exp1/exp1.py --release v2 --mode seq --batch-size 1
.venv/bin/python prompt_test/arch_exp1/exp1.py --release v2 --mode batch --batch-size 8 --prefill-size 2
```
Run in this order by `prompt_test/arch_exp1/run_all.sh` (under caffeinate).


## Limitations

- One assessment (one brief, 100 rows), one machine (M4 Max, 36 GB), one run per setting. No repeat runs, so expect a few % timing noise. Differences of under ~5% are not meaningful.
- The laptop had other apps open (browser, Claude, VM service; ~10 GB of swap in use when checked mid-experiment). Absolute times may be slightly pessimistic.
- 49–52 of 100 rows reached step 2. A brief whose profiles pass more rows to step 2 will take longer, roughly 8–9 s per kept row one at a time.
- v2 batch 8 needed `--prefill-size 2` to fit and ran at 28.8 / 29.0 GB, with no margin. It is not safe as a production setting on this Mac.
- Not tried (possible follow-ups): reusing the shared prompt prefix (rules + 12 examples, ~3k tokens) as a cached prompt across rows; freeing the step-1 model before step 2 in v2; a 4- or 8-bit KV cache.
