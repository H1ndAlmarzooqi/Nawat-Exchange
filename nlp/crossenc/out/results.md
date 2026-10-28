# Fine-tuned cross-encoder vs prompted Qwen3-4B

## 1. Settings picked on the training-brief folds (F1 = B3,B6,B8; F2 = B1,B2,B5; F3 = B10-B13)

One seed per setting, every epoch scored. The best pooled macro-F1 is the chosen setting.

| base model | learning rate | epochs | pooled macro-F1 | per fold |
|---|---|---|---|---|
| cross-encoder/ms-marco-MiniLM-L-12-v2 | 6e-05 | 9 | 0.293 | F1 0.276, F2 0.25, F3 0.245 |
| BAAI/bge-reranker-base | 4e-05 | 10 | 0.283 | F1 0.265, F2 0.254, F3 0.328 |
| BAAI/bge-reranker-base | 2e-05 | 4 | 0.275 | F1 0.216, F2 0.282, F3 0.287 |
| cross-encoder/ms-marco-MiniLM-L-12-v2 | 3e-05 | 8 | 0.264 | F1 0.285, F2 0.271, F3 0.243 |

Chosen: cross-encoder/ms-marco-MiniLM-L-12-v2, learning rate 6e-05, 9 epochs (best epoch per base model shown above).

## 2. Chosen setting on the folds: 3 seeds averaged + evidence model

Reference on the same fold rows: Qwen3-4B setup macro-F1 0.424, Qwen3-30B-A3B in step 2 0.532.

| setup | right | macro-F1 | balanced acc. | no_bearing | reusable | adaptable | conflict | unknown | evidence right | mean s/row |
|---|---|---|---|---|---|---|---|---|---|---|
| cross-encoder (3 seeds averaged) | 435/740 | 0.251 | 0.281 | 407/428 | 0/39 | 1/88 | 21/53 | 6/132 | 9/180 | - |
| cross-encoder seed 0 alone | 375/740 | 0.268 | 0.278 | 329/428 | 0/39 | 18/88 | 18/53 | 10/132 | 0/180 | - |
| cross-encoder seed 1 alone | 424/740 | 0.214 | 0.248 | 409/428 | 0/39 | 0/88 | 15/53 | 0/132 | 0/180 | - |
| cross-encoder seed 2 alone | 406/740 | 0.24 | 0.289 | 374/428 | 0/39 | 3/88 | 28/53 | 1/132 | 0/180 | - |
| majority label (always no_bearing) | 428/740 | 0.147 | 0.2 | 428/428 | 0/39 | 0/88 | 0/53 | 0/132 | 0/180 | - |

Per fold (averaged): F1 0.217, F2 0.245, F3 0.28

## 3. Held-out briefs B4, B7, B9 (163 rows), scored once

Trained on all 752 training rows on mps (torch 2.14.1, transformers 5.20.2), 437 s for training 3 label models + 1 evidence model and scoring. Memory (peak over training and scoring): {'peak_process_rss_mb': 992, 'mps_driver_allocated_mb_at_end': 2309}. Seconds per row are one row at a time (3 label passes + 1 evidence pass when needed); per 100 rows = 100 x that, before any batching.

| setup | right | macro-F1 | balanced acc. | no_bearing | reusable | adaptable | conflict | unknown | evidence right | mean s/row |
|---|---|---|---|---|---|---|---|---|---|---|
| fine-tuned cross-encoder | 80/163 | 0.17 | 0.239 | 78/78 | 0/29 | 0/16 | 1/6 | 1/34 | 0/51 | 0.026 |
| prompted Qwen3-4B (frozen) | 77/163 | 0.472 | 0.573 | 35/78 | 25/29 | 7/16 | 6/6 | 4/34 | 23/51 | 6.874 |
| prompted Qwen3-30B-A3B (MoE) | 87/163 | 0.571 | 0.616 | 36/78 | 20/29 | 10/16 | 5/6 | 16/34 | 26/51 | 8.267 |
| majority label (always no_bearing) | 78/163 | 0.129 | 0.2 | 78/78 | 0/29 | 0/16 | 0/6 | 0/34 | 0/51 | - |

Paired bootstrap on the same 163 rows (10,000 resamples), cross-encoder minus each prompted model:

- prompted Qwen3-4B (frozen): macro-F1 gap -0.302 (95% interval -0.386 to -0.207); cross-encoder ahead in 0% of resamples; labels differ on 119 rows.
- prompted Qwen3-30B-A3B (MoE): macro-F1 gap -0.401 (95% interval -0.484 to -0.3); cross-encoder ahead in 0% of resamples; labels differ on 119 rows.

### Confusion, cross-encoder (rows = gold, columns = predicted)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown |
|---|---|---|---|---|---|
| no_bearing | 78 | 0 | 0 | 0 | 0 |
| reusable | 17 | 0 | 0 | 11 | 1 |
| adaptable | 16 | 0 | 0 | 0 | 0 |
| conflict | 3 | 0 | 0 | 1 | 2 |
| unknown | 29 | 0 | 0 | 4 | 1 |

### Confusion, prompted Qwen3-4B (frozen)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown |
|---|---|---|---|---|---|
| no_bearing | 35 | 18 | 19 | 0 | 6 |
| reusable | 1 | 25 | 2 | 1 | 0 |
| adaptable | 2 | 6 | 7 | 1 | 0 |
| conflict | 0 | 0 | 0 | 6 | 0 |
| unknown | 4 | 18 | 7 | 1 | 4 |

### Confusion, prompted Qwen3-30B-A3B (MoE)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown |
|---|---|---|---|---|---|
| no_bearing | 36 | 10 | 18 | 0 | 13 |
| reusable | 2 | 20 | 4 | 1 | 1 |
| adaptable | 1 | 3 | 10 | 0 | 1 |
| conflict | 0 | 0 | 0 | 5 | 1 |
| unknown | 2 | 6 | 10 | 0 | 16 |
