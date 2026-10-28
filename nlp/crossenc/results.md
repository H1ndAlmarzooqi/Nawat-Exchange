# NLP comparison: fine-tuned cross-encoder vs prompted small language models

Run on 24 Oct 2026 on Hind's Mac (M4 Max, PyTorch on MPS). Settings were fixed on the training-brief folds, then the held-out briefs B4, B7, B9 (163 rows) were scored once. Nothing was changed after that score. Code: `cross_encoder.py` and `run_ce.sh` in this folder (the Mac copy is `~/Desktop/NLP/Project/crossenc/`, with outputs in `crossenc/out/`).

## Headline (held-out B4, B7, B9, 163 rows, same rows for every model)

| setup | right | macro-F1 | no_bearing | reusable | adaptable | conflict | unknown | seconds per row |
|---|---|---|---|---|---|---|---|---|
| prompted Qwen3-30B-A3B (MoE) | 87/163 | **0.571** | 36/78 | 20/29 | 10/16 | 5/6 | 16/34 | 8.27 |
| prompted Qwen3-4B (frozen setup) | 77/163 | **0.472** | 35/78 | 25/29 | 7/16 | 6/6 | 4/34 | 6.87 |
| fine-tuned cross-encoder (MiniLM-L-12) | 80/163 | **0.170** | 78/78 | 0/29 | 0/16 | 1/6 | 1/34 | 0.026 |
| majority label (always no_bearing) | 78/163 | **0.129** | 78/78 | 0/29 | 0/16 | 0/6 | 0/34 | - |

Paired bootstrap on the same 163 rows (10,000 resamples):
- Cross-encoder minus Qwen3-4B: -0.302 macro-F1 (95% interval -0.386 to -0.207). The cross-encoder is ahead in 0% of resamples.
- Cross-encoder minus MoE: -0.401 (95% interval -0.484 to -0.300). Ahead in 0% of resamples.

**Answer to the proposal's question** ("does supervised specialization improve decision quality enough to justify annotation and training?"): no, not at this data size. With about 750 labelled training rows, the fine-tuned cross-encoder barely beats always answering no_bearing. It mostly collapses to that label: it got 0 of 29 reusable rows and 0 of 16 adaptable rows. The prompted models, which get the label rules in plain words, are far better. The cross-encoder is about 260 times faster per row (0.026 s against 6.9 s), but that speed doesn't buy usable answers.

## How the settings were picked (training-brief folds, 740 rows, same rows as the Qwen fold numbers)

| base model | learning rate | best epoch | pooled macro-F1 | per fold |
|---|---|---|---|---|
| cross-encoder/ms-marco-MiniLM-L-12-v2 (chosen) | 6e-5 | 9 | 0.293 | F1 0.276, F2 0.250, F3 0.245 |
| BAAI/bge-reranker-base | 4e-5 | 10 | 0.283 | F1 0.265, F2 0.254, F3 0.328 |
| BAAI/bge-reranker-base | 2e-5 | 4 | 0.275 | F1 0.216, F2 0.282, F3 0.287 |
| cross-encoder/ms-marco-MiniLM-L-12-v2 | 3e-5 | 8 | 0.264 | F1 0.285, F2 0.271, F3 0.243 |

Reference on the same fold rows: Qwen3-4B setup 0.424, MoE in step 2 0.532, majority label 0.147.

The chosen setting with 3 seeds averaged plus the evidence model scored 0.251 on the folds (seeds alone: 0.268, 0.214, 0.240). The final model used the same recipe (3 seeds averaged), which was fixed before the run.

microsoft/deberta-v3-base was in the grid first. On MPS its loss became NaN on folds F2 and F3, and on F1 it never moved off all-no_bearing, at about 40 minutes per job. It was replaced by bge-reranker-base before any setting was chosen.

## Things to say in the write-up (limitations and honest notes)

1. **Collapse to the majority label.** 430 of the 752 training rows are no_bearing, and the other labels are much rarer (41 reusable, 55 conflict, 92 adaptable, 134 unknown). The class weighting I used (inverse square root of frequency) was mild. Averaging 3 seeds pushed predictions further toward no_bearing: on the folds, the average scored below the best single seed. A stronger weighting or oversampling might help, but it would have to be chosen on the folds. The held-out set is now used up for the cross-encoder.
2. **Inputs were not cut off.** Every pair fits within the 512-token limit: the longest is about 220 words, project and system quotes included. So truncation does not explain the result.
3. **An error the prompted models don't make:** the cross-encoder called 11 reusable rows "conflict".
4. **Evidence numbers.** This table counts evidence as right only when the label is right too. That gives 23/51 for Qwen3-4B and 26/51 for the MoE, against 28/51 in final_test.md and results.md, which count the evidence quote on its own. The macro-F1 values match the earlier reports exactly (0.472 and 0.571). The cross-encoder got 0/51 because its labels were wrong on those rows. Use macro-F1 as the main comparison.
5. **Compute** (this answers the NLP professor's note): the whole cross-encoder experiment took about 2.5 h on the Mac, mostly the settings search. The final training of 3 label models and 1 evidence model on 752 rows, plus scoring, took 437 s on MPS. Peak process memory was 992 MB, and MPS memory at the end was 2.3 GB. Colab was not needed.
6. **For the Production doc (non-LLM comparison):** 0.026 s per row, one row at a time (3 label passes plus 1 evidence pass when needed), so about 2.6 s per 100 rows before batching, on MPS, using under 1 GB of process memory. Quality: macro-F1 0.170, against 0.472 and 0.571.
