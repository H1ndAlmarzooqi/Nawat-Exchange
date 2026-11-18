# Fine-tune v2: Stage 1 fold results (15 Nov 2026, gpu-01, 1 epoch QLoRA r16 attention-only)

Same rows and same step-1 decisions for both; v2 = shipped prompt (rules_v3 + 12 examples, thinking on) on the same GPU server.
Rows that step 1 dropped count as no_bearing for both.

| setup | fold | macro-F1 | correct | no_bearing | reusable | adaptable | conflict | unknown | step-2 tokens/row | unreadable |
|---|---|---|---|---|---|---|---|---|---|---|
| v2 (GPU) | F1 | 0.504 | 115/224 | 0.611 | 0.509 | 0.276 | 0.737 | 0.388 | 509.4 | 1 |
| fine-tuned | F1 | 0.285 | 123/224 | 0.698 | 0.235 | 0.0 | 0.261 | 0.231 | 29.0 | 0 |
| v2 (GPU) | F2 | 0.607 | 138/235 | 0.664 | 0.762 | 0.438 | 0.667 | 0.504 | 523.3 | 3 |
| fine-tuned | F2 | 0.365 | 148/235 | 0.784 | 0.211 | 0.0 | 0.571 | 0.261 | 29.2 | 0 |
| v2 (GPU) | F3 | 0.499 | 155/281 | 0.69 | 0.323 | 0.366 | 0.756 | 0.359 | 536.4 | 6 |
| fine-tuned | F3 | 0.249 | 175/281 | 0.779 | 0.0 | 0.122 | 0.25 | 0.093 | 28.8 | 0 |

Pooled macro-F1: v2 Mac 0.532, v2 GPU 0.535, fine-tuned 0.314.
Per label pooled, fine-tuned vs v2 GPU: no_bearing 0.757 vs 0.66, reusable 0.171 vs 0.505, adaptable 0.061 vs 0.366, conflict 0.373 vs 0.726, unknown 0.207 vs 0.42.

## Verdict under DECISION_RULE.md
Stage 1 FAILS: the adapter is lower than v2 on all 3 folds (by 0.22, 0.24, 0.25), far from the required +0.03 on each. v2 stays.

## What happened
- The adapter collapses toward no_bearing (F1 step-2 answers: no_bearing 128 of 154, adaptable 2). It gets slightly more rows right
  (accuracy 446/740 vs 408/740) because no_bearing is the largest class, but it loses the rare, important labels (conflict, adaptable).
- Answers are complete and valid (0 unreadable): a one-line reason then the label JSON, ~29 generated tokens vs ~510 for v2
  (about 17x fewer tokens; fold scoring took 3-4 s vs 35-44 s on one GPU). So it is far cheaper but not good enough.
- Training was clean: 1 epoch, ~134 steps per fold, ~3h55m each on one A100 40 GB, val loss 3.19 -> 0.48-0.52, no preemption.
- Likely causes: half the training targets are no_bearing; one-line targets remove the reasoning that v2 uses; only ~1,100 examples.
