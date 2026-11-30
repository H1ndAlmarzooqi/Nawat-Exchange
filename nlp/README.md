# Applied NLP: where each result in the final report comes from

The final report is *Nawat Exchange: Evidence-Grounded Assessment of AI Capability Reuse with Retrieval and
Prompted Language Models*. This page maps every table and number in it to the script that produced it and the
file that holds the saved result. Every final run is a single pass whose raw model answers are saved next to
its scoring script, so all scores can be recomputed from the saved outputs without running a model.

## Report to repository map

| Report | What | Script | Saved result |
|---|---|---|---|
| Section 3.1 | Profiles, briefs, labelled pairs | `data/labelling/original/build_data.py`, `briefs.py`, `parse_profiles.py` | `data/profiles.json`, `data/briefs.json`, `data/final_labels.json`, `data/train.json`, `data/dev100.json`, `data/test_heldout.json` |
| Section 3.1 | Agreement of the two annotation passes (779 / 915, kappa 0.76, 166 adjudicated) | `data/labelling/agreement.py` | prints the numbers; passes in `data/labelling/original/` |
| Appendix B | Step-2 label rules | - | `nlp/prompt_test/finetune/fair/rules_v3.txt` (the step-2 prompt used by v1 and v2, Appendix B). `nlp/prompt_test/rules_v2.txt` is the earlier prompt from the first prompt experiment (14 Oct, after the labels were made); the copy in `data/labelling/original/` is that same prompt file, not the annotation instructions |
| Section 3.2, Table 1 | BM25, dense and hybrid retrieval, Recall@5 | `nlp/retrieval/` (see its `results.md` for the command) | `nlp/retrieval/results.md`, `sensitivity_bge_base/` |
| Section 3.3 | Step-1 relevance filter (LoRA, 656 balanced pairs, threshold 0.41 on 61 validation pairs) and quote search (8.6 to 3.8 quotes, 49 of 57) | `nlp/prompt_test/finetune/ft.py`, `fair.py` | `nlp/prompt_test/finetune/fair/results.md`, `log_report.txt`, `adapters_bearing_bal/adapter_config.json` |
| Section 3.4, Table 2 | Fine-tuned cross-encoder | `nlp/crossenc/cross_encoder.py`, `run_ce.sh` | `nlp/crossenc/results.md`, `out/` |
| Section 4.1 | Training-brief folds F1 to F3 (prompt and model choices) | `nlp/prompt_test/finetune/improve.py` | `nlp/prompt_test/finetune/improve/results.md` |
| Section 4.1 | Locked test sets and the rules written before each run | - | `data/test_new_LOCKED.md` (N1 to N3, with G1 and G2), `data/test_new2_LOCKED.md` (N4 to N6) |
| Section 4.3, Table 2 | v1 (prompted Qwen3-4B) on H, 163 pairs | `nlp/prompt_test/finetune/fair.py` | `nlp/prompt_test/finetune/fair/final_test.md`, `raw_I2_test.json` |
| Section 4.3, Table 2 | v2 (prompted Qwen3-30B-A3B MoE) on H, N1 to N3 and G1, G2 | `nlp/prompt_test/finetune/final_compare.py` | `nlp/prompt_test/finetune/improve/final/final_results.md`, `raw_moe_*.json` |
| Section 4.3, Table 2 | Majority label and all models side by side on H | `nlp/crossenc/cross_encoder.py` (scoring) | `nlp/crossenc/results.md` (headline table) |
| Section 4.3, Table 2 | Unseen-profile slice (124 pairs) | `nlp/unseen_profiles/slice.py` | `nlp/unseen_profiles/results.md` |
| Section 4.3, Table 2, Appendix C | Fine-tuned MoE (QLoRA): folds, N4 to N6, release gate | `nlp/finetune_v2/score_ft.py` (folds), `score_final.py` (N4 to N6 and gate); see its `README.md` | `nlp/finetune_v2/fold_results.md`, `final_results.md`, `DECISION_RULE.md`; raw answers of every run in `nlp/finetune_v2/results/` |
| Appendix B (last paragraph) | Corrected rule set and extra examples, both lower on the folds | `nlp/prompt_fixes/improve2.py` | `nlp/prompt_fixes/results/results_fixes.md`; raw answers per fold in `nlp/prompt_fixes/results/F1` to `F3` |
| Section 4.4, Appendix A | Confusion matrices and error cases on H | as for Table 2 | `nlp/crossenc/results.md`, `nlp/prompt_test/finetune/fair/final_test.md`, raw answers in `raw_*.json` |

`nlp/results.md` is the first model check from week 1 (20 rows). It is kept for the record and is not a final result.

## Models

All base models are public on Hugging Face:

| Role | Model |
|---|---|
| Step 1 filter base, and v1 step 2 | [Qwen/Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B), run as [mlx-community/Qwen3-4B-4bit](https://huggingface.co/mlx-community/Qwen3-4B-4bit) |
| v2 step 2 (final model) | [Qwen/Qwen3-30B-A3B](https://huggingface.co/Qwen/Qwen3-30B-A3B), run as [mlx-community/Qwen3-30B-A3B-4bit](https://huggingface.co/mlx-community/Qwen3-30B-A3B-4bit) on the Mac and [Qwen/Qwen3-30B-A3B-GPTQ-Int4](https://huggingface.co/Qwen/Qwen3-30B-A3B-GPTQ-Int4) on the GPU |
| Dense retrieval | [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2); robustness check [BAAI/bge-base-en-v1.5](https://huggingface.co/BAAI/bge-base-en-v1.5) |
| Cross-encoder baseline | [cross-encoder/ms-marco-MiniLM-L-12-v2](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-12-v2) |

Adapter weights are not stored in the repository (`*.safetensors` is ignored). The step-1 adapter's settings and
training summary are in `nlp/prompt_test/finetune/fair/adapters_bearing_bal/`; it is retrained in about
18 minutes with `ft.py` on an Apple-silicon Mac (MLX). The QLoRA adapter of Appendix C is retrained with
`nlp/finetune_v2/train_lora.py` on one A100 40 GB (about 4 hours per fold).

## Running the code

The experiments were run from one project folder on an Apple M4 Max laptop, in which `nlp/prompt_test/`,
`nlp/crossenc/`, `nlp/retrieval/` and `nlp/finetune_v2/` (then `prompt_test/finetune/ft2/`) sat side by side with
the data files. Some scripts therefore name that layout, for example `prompt_test/finetune/ft2/prepare_ft.py`.
To re-run one, copy its folder and the data files it reads into the same relative places. No script's logic,
settings or prompts were changed after its results were produced. Later edits touched only comments and the
wording of result notes; the one number corrected in a note is the count of unreadable v2 answers on H
(4 changed to 3 on 30 Nov, counted from `raw_moe_H.json`), which the report already gave as 3.

Environments:
- Prompted models and the step-1 adapter: Python 3.12, `mlx-lm 0.32.0`, `mlx 0.32.3` (Apple silicon only).
- Retrieval: `nlp/retrieval/requirements.txt` (CPU only, under 10 s for all briefs).
- Cross-encoder: Python 3.14, `torch 2.14.1`, `transformers 5.20.2` on Apple MPS, under 1 GB (versions recorded by the
  run in `nlp/crossenc/out/final.json`; `nlp/crossenc/requirements.txt`).
- QLoRA fine-tuning and GPU scoring: `nlp/finetune_v2/kai/setup.sh` (`transformers 4.57.6`, `peft 0.21.2`,
  `bitsandbytes 0.50.2`) and vLLM for serving; job files in `nlp/finetune_v2/kai/`.

Checks that need no model: `python3 data/labelling/agreement.py` (annotator agreement) and
`python3 nlp/unseen_profiles/slice.py` (re-scores the saved held-out answers by profile).
The locked test files can be checked against the SHA-256 hashes in `data/test_new_LOCKED.md` and
`data/test_new2_LOCKED.md`.
