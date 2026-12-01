# Status (historical, 28 Oct 2026)

> **Superseded.** This file records the state on 28 Oct 2026 and is not kept up to date. For the current state see the root `README.md`, `prod/prototype/docs/TRACEABILITY.md` (status of every requirement) and `nlp/README.md`.

Last updated: 28 Oct 2026. Both projects are due around the end of November 2026. The AI in Production architecture document was submitted on 26 Oct 2026.

## Data

- 1,030 labelled pairs in `data/final_labels.json` (B1 to B13 for NLP, G1 and G2 for the Production release check).
- New locked test set: `data/test_new_LOCKED.json`, 175 rows from three new briefs N1 to N3. Labels come from two independent annotation passes and an adjudicating pass. Nothing is tuned on these rows. Lock note and hash: `data/test_new_LOCKED.md`.
- How the labels were made (both annotation passes and the adjudication): `data/labelling/original/` for B1 to B13, G1, G2 and `data/labelling/newtest/` for N1 to N3. Release-check rows in model format: `data/gate_G1G2.json`.
- NLP held-out set `data/test_heldout.json` (B4, B7, B9, 163 rows) has now been used for the final runs and is closed for tuning.

## NLP project (Applied NLP)

The proposal promises four things on the same test pairs: a majority-label baseline, a prompted Qwen3-4B, a fine-tuned cross-encoder, and Recall@5 for BM25, dense and hybrid retrieval.

| Part | State | Result |
|---|---|---|
| Prompted Qwen3-4B (setup chosen on unseen briefs, run once on B4, B7, B9) | done | macro-F1 0.472, 77/163 correct, about 7 s per row on the Mac |
| Prompted Qwen3-30B-A3B (MoE) for the labelling step, chosen on folds, run once on B4, B7, B9 | done | macro-F1 0.571, 87/163 |
| Retrieval Recall@5 (all 18 briefs, nothing tuned) | done; code goes into `nlp/retrieval/` in a separate pull request | BM25 0.86, dense 0.81, hybrid 0.85 |
| Fine-tuned cross-encoder (MiniLM-L-12, chosen on folds, run once on B4, B7, B9) | done | macro-F1 0.170, 80/163; collapses to no_bearing (0/29 reusable, 0/16 adaptable); 0.026 s per row |
| Majority-label baseline (always no_bearing) | done | macro-F1 0.129, 78/163 |
| Write-up | not started | |

Notes:
- The 49/100 score from 14 Oct was inflated: the dev rows shared briefs with the training rows. On unseen briefs the same trained setup scored 0.16. Reported as a lesson in the write-up.
- Answer to the proposal's question: with about 750 training rows, fine-tuning a cross-encoder does not pay off. It is behind Qwen3-4B by 0.30 macro-F1 (95% interval 0.21 to 0.39). Training took 437 s and under 1 GB on the Mac, so Colab was not needed.
- Retrieval misses profiles that match only one requirement of a brief (for example B1 misses P5, which matters only for "alerts keep working when the network is down").
- Retrieval is light (15 to 22 ms per brief on a CPU) but using the real top 5 profiles means about 100 rows per assessment instead of about 67.

## AI in Production project

- Professor feedback on the proposal received 21 Oct (8 points). No resubmission required.
- Final comparison of today's setup (v1, Qwen3-4B) and the challenger (v2, MoE), run once under a release rule fixed beforehand: v2 is better on quality (new set 0.572 vs 0.554, release-check set 0.526 vs 0.383, same conflicts caught). The speed check was unclear because the rule did not say which set (+18% on N1 to N3, +9.5% over all five release-check briefs).
- **Decided 28 Oct: ship v2.** Condition: the scores and the speed check are re-done on the GPU in batched serving mode before release. If v2 fails there, v1 comes back.
- Experiment 1 (one 100-row assessment on the Mac): v1 449 s and 5.9 GB, v2 490 s and 20.8 GB. Batching helps by 10% at most on the Mac and changes 15 to 22 of 100 labels, so the batched serving mode needs its own score check before release.
- Experiment 2 (crash and stall recovery of the worker, CPU container with PostgreSQL): 0 duplicated and 0 missing rows in 55 runs; a naive worker gave 528 duplicates in 10 runs.
- Architecture document submitted 26 Oct (55 pages): `prod/architecture/Nawat_Exchange_Architecture_FINAL.pdf`. Experiment code: `prod/exp1_batching/`, `prod/exp2_recovery/`.
- GPU: university cluster access granted 25 Oct (8x A100 40 GB on one node, SSH through a login node, VPN needed off campus, shared with classmates). Nothing has run on it yet. Next: experiment 3 (vLLM on the GPU, v2 re-check in batched mode) and the prototype.

## Not in this repo

- Model weights (LoRA adapters, cross-encoder checkpoints), virtual environments and generated `*.jsonl` training files stay on the Mac, as does `nlp/crossenc/out/grid.json` (6.7 MB, every epoch of the settings search; `grid_summary.json` has the table). `nlp/prompt_test/finetune/ft.py prep` rebuilds the training files.
