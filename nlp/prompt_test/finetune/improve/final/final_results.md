# Final comparison: today's setup (v1, Qwen3-4B step 2) vs challenger (v2, Qwen3-30B-A3B MoE step 2)

Run once on 24 Oct 2026 on Hind's Mac. Nothing was tuned or re-run after the results came in.

## Release rule check (rule fixed in LOCKED.md before the run)

| check | v1 | v2 | result |
|---|---|---|---|
| 1. macro-F1 on N must be higher | 0.554 | 0.572 | pass (small: +0.018, 1 more correct row) |
| 2. macro-F1 on G must not be more than 0.02 lower | 0.383 | 0.526 | pass (+0.143) |
| 3. at most 1 fewer conflict caught, on N and on G | N 4/6, G 6/7 | N 4/6, G 6/7 | pass |
| 4. seconds per brief at most 15% above v1 | see below | see below | unclear: the rule didn't say which set |

Seconds per brief (rows one at a time on the Mac, step 1 included):

| brief | v1 | v2 | change |
|---|---|---|---|
| N1 | 394 | 437 | +11% |
| N2 | 282 | 387 | +37% |
| N3 | 250 | 266 | +6% |
| G1 | 365 | 358 | -2% |
| G2 | 403 | 407 | +1% |
| N average | 309 | 363 | +18% (fails) |
| G average | 384 | 383 | 0% (passes) |
| all 5 release-check briefs | 339 | 371 | +9.5% (passes) |

v2 writes more reasoning on N (587 tokens per row vs 460); on G it writes fewer (514 vs 539).

## NLP: same held-out test pairs (B4, B7, B9, 163 rows; not part of the release rule)

| setup | accuracy | macro-F1 | conflict | unknown | adaptable | reusable |
|---|---|---|---|---|---|---|
| prompted Qwen3-4B (frozen, 22 Oct) | 77/163 | 0.472 | 6/6 | 4/34 | 7/16 | 25/29 |
| prompted Qwen3-30B-A3B (MoE) | 87/163 | 0.571 | 5/6 | 16/34 | 10/16 | 20/29 |

The MoE was chosen on the training-brief folds and ran once on these rows, so this is a fair model-size comparison.

## Things to note
- v2 sometimes returns an answer that can't be read: 3 on N, 2 on G and 3 on H (v1: 1, 0 and 0; the H count was miswritten as 4 here until 30 Nov 2026, see `raw_moe_H.json`). These count as wrong. They weren't fixed, because nothing may change after seeing results.
- v2 gets better at unknown and adaptable, but slightly worse at reusable (N 11 -> 7, H 25 -> 20).
- Mac speeds are not production speeds. On the GPU the rows of one assessment will run as a batch, against the 90 s target.

Full table and confusion matrices: results_full.md (copy of improve/final/results.md on the Mac).

## Extra speed evidence (architecture experiment 1, 24 Oct)
One realistic assessment (B13, BM25 top-5 profiles, 100 rows, about half reaching step 2), run on the Mac one row at a time: v1 took 449 s and v2 took 490 s (+9%). Peak memory was 5.9 GB vs 20.8 GB.
Batching in mlx changed 15 to 22 of the 100 final labels compared with running one row at a time. So the scores above hold only for one-at-a-time decoding, and the batched serving mode needs its own score check before release.
