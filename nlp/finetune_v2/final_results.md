# Fine-tune v2: final one-time test (16 Nov 2026, gpu-01, run once)

Final adapter ("ALL": QLoRA r16 attention-only on Qwen3-30B-A3B, 1 epoch, 1,273 examples, 160 steps, val loss 3.15 -> 0.51)
vs shipped v2, on the same GPU server, the same step-1 rows (Qwen3-4B filter), greedy decoding.
Rows that step 1 dropped count as no_bearing for both. N4-N6 step 1 kept 129 of 170 rows; gate rows to step 2: N 109, G 84, H 138.
Rule fixed in advance: DECISION_RULE.md + data/test_new2_LOCKED.md.

| set | model | macro-F1 | no_bearing | reusable | adaptable | conflict | unknown | conflicts caught | correct |
|---|---|---|---|---|---|---|---|---|---|
| N4-N6 (fresh) | v2 | 0.575 | 0.736 | 0.607 | 0.312 | 0.833 | 0.385 | 10/13 | 106/170 |
| N4-N6 (fresh) | fine-tuned | 0.389 | 0.802 | 0.419 | 0.167 | 0.375 | 0.182 | 3/13 | 114/170 |
| N4-N6 (fresh) | difference (ft - v2) | 95% CI [-0.313, -0.052], ft ahead in 0% of resamples | | | | | | | |
| 453-row gate | v2 | 0.515 | 0.695 | 0.477 | 0.29 | 0.636 | 0.477 | 14/19 | 253/453 |
| 453-row gate | fine-tuned | 0.437 | 0.786 | 0.371 | 0.364 | 0.308 | 0.357 | 4/19 | 294/453 |
| 453-row gate | difference (ft - v2) | 95% CI [-0.159, 0.003], ft ahead in 3% of resamples | | | | | | | |

Step-2 generated tokens for all 460 step-2 rows: v2 245,541, fine-tuned 13,689 (18x fewer).
Wall time, all rows at once on one A100 40 GB: v2 80.2 s, fine-tuned 14.4 s (ratio 0.18).

Stage 2 rule: 1 macro-F1 higher on both sets FAIL; 2 no gate label F1 more than 0.05 lower FAIL; 3 conflicts caught >= v2 - 1 FAIL;
4 GPU time <= +15% PASS. Overall FAIL (Stage 1 on the folds had already failed: 0.314 vs 0.535, see fold_results.md).
Decision (Hind, 16 Nov 2026): v2 is the final model.

## Report-ready summary (NLP final report, Evaluation)
We tested whether supervised fine-tuning could replace the prompted v2 assessor. A QLoRA adapter on the same 30B MoE model,
trained on 1,273 labelled rows with short reason + label targets, was chosen against fixed rules written before any test.
It lost on all three brief-level training folds (pooled macro-F1 0.314 vs 0.535) and, run once on the fresh locked briefs N4-N6,
scored 0.389 vs 0.575 (paired bootstrap 95% CI of the difference [-0.313, -0.052]). It answered more rows correctly
(114 vs 106 of 170) only by predicting the majority label no_bearing; it caught 3 of 13 conflicts against 10 of 13 for v2.
Its one advantage is cost: 18x fewer generated tokens and 5.5x less GPU time. With ~1,300 examples, half of them no_bearing,
fine-tuning learns the label prior rather than the distinctions between rare labels, so the prompted model with reasoning remains final.
N4-N6 labels come from two independent annotation passes + adjudication; nothing was tuned on N4-N6 or the gate.
