# Fine-tuning v2's step 2 (from 4 Nov 2026)

Why: two prompt fixes (nlp/prompt_fixes/, rules_v4 and extra examples) scored lower than v2 on the training folds
(0.511 and 0.487 vs 0.532). The training set was too thin (21 reusable rows), so 840 new training rows were built
(data/train2.json: 15 invented client briefs T1-T15 over the same 31 public-source system profiles; two independent
annotation passes + adjudication of the 163 disagreements).

Steps:
1. Mac: `.venv/bin/python prompt_test/finetune/ft2/prepare_ft.py` -> ft_pkg.tgz (token IDs; no test or gate rows).
2. GPU node (/data/nawat): unpack, `SMOKE=1 bash ft/run_ft.sh` first, then the full run.
   QLoRA (r 16, attention only) on Qwen/Qwen3-30B-A3B; served on the production GPTQ base with vLLM LoRA.
   Target answers are a short reason + label json, so answers are ~10x shorter than v2's thinking.
3. Mac: `score_ft.py` -> fine-tuned vs v2 on the GPU, same fold rows and step-1 decisions.
A fold win does not ship anything: the final adapter then runs once on the fresh set (data/test_new2_LOCKED.json)
and the 453-row gate under the rule in data/test_new2_LOCKED.md.

Saved outputs (copied from the Mac on 30 Nov 2026, unchanged): `results/` holds the raw answers of every scored run,
`ctl_F1..F3.json` (v2 control on the GPU) and `ft_F1..F3.json` (fold adapters) for the folds, `final_ctl.json` and
`final_ft.json` for N4 to N6 plus the 453-row gate, and the training logs `train_F1..F3.log`, `train_ALL.log`.
`score_ft.py` and `score_final.py` re-create `fold_results.md` and `final_results.md` from them exactly
(put `results/*.json` under `ft/results/` next to the scripts, in the Mac layout described in `nlp/README.md`).
`DECISION_RULE.md` was written on 15 Nov 2026 before training started and first committed on 18 Nov with the results.
