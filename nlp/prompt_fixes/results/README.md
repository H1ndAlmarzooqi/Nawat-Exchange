# Prompt fixes on the training folds (Appendix B, last paragraph)

Run on Hind's Mac, 1-2 Nov 2026, with `../improve2.py`; copied here unchanged on 30 Nov 2026.

- `results_fixes.md` / `.json`: the summary (v2 `moe` 0.532, corrected rules `r4` 0.511, rules plus six extra
  examples `r4ex` 0.487, macro-F1 over 734 fold rows; `moe2` is a repeat of v2 on F1, 0 of 221 labels differ).
- `F1/`, `F2/`, `F3/`: raw answers per fold, `raw_moe.json` (v2), `raw_r4.json`, `raw_r4ex.json`.
- `log_fixes.txt`: the run log.
