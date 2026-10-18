# Status

Last updated: 18 Oct 2026. Both projects are due around the end of November 2026.

## NLP project (Applied NLP)

- Proposal finalized by the professor on 18 Oct 2026. Only note: say what compute the training uses (Mac M4 Max with MLX, Colab as backup).
- Dataset done: 1,030 labelled pairs in `data/final_labels.json`. 915 are for NLP (briefs B1 to B13), 115 belong to the release-check briefs G1 and G2, which are kept for the Production project.
- NLP splits: `data/train.json` (652 rows), `data/dev100.json` (100 rows, 20 per label), `data/test_heldout.json` (163 rows, briefs B4, B7, B9).
- Experiments so far, all with Qwen3-4B on the Mac (scripts and results in `nlp/`):
  - Model check on 20 rows: Qwen3-4B 10/20, Qwen3-30B-A3B 9/20. Picked Qwen3-4B.
  - Prompt setups on dev100: best was D (rules + 10 examples + thinking), 49/100, macro-F1 0.44, 8.9 s per row.
  - Held-out run of D, done once: 71/163, macro-F1 0.41.
  - Fine-tuned two-step setup G2 on dev100: 49/100, macro-F1 0.44, 0.4 s per row (about 20x faster than D), but weak on adaptable and reusable.
- Known caveat: dev100 rows share briefs with the training rows, so the fine-tuned scores may look better than they really are.
- Next (proposed, waiting for a yes): a fair test round with dev rows from unseen briefs, a step 1 that leans to "related" when unsure, and a quote search step before labelling.

## AI in Production project

- Proposal submitted; waiting for the professor's feedback. `prod/` stays empty until then.

## Not in this repo

- Fine-tuned adapter weights (about 30 MB each) and the generated training files (`*.jsonl`) stay on the Mac. `nlp/prompt_test/finetune/ft.py prep` rebuilds the training files.
