# Decisions

Newest first. Each line is a decision Hind made, with the date.

- 2026-11-01: Replace release check 2 for every release after v2 (the 0.02 limit on G1/G2 cannot be measured on 115 rows). New rule: all 453 untuned rows pooled, both releases once on the serving GPU, higher macro-F1 (or a declared speed path), at most 1 fewer conflict of 19, at most 14 fewer correct rows; speed only in check 5. Rule: `prod/release_rules/CHECK2_RULE.md`.
- 2026-10-28: Ship v2: the bigger MoE (Qwen3-30B-A3B, 4-bit) for step 2. The scores and the speed check are re-done on the GPU in batched serving mode before release, because batching on the Mac changed 15 to 22 of 100 labels. If v2 fails there, v1 comes back. Production needs a GPU with about 40 to 48 GB (v2 peaks at 20.8 GB on the Mac, v1 at 5.9 GB). Full note: `data/test_new_LOCKED.md`.
- 2026-10-28: Sync all project work for both courses into this repo. The retrieval code goes in through its own pull request.
- 2026-10-25: Put the architecture experiment code in this repo (`prod/`), and keep it in the PDF appendix as well.
- 2026-10-24: Production business baseline is a statement of today's situation (no one compares assessments against past work, so reuse happens by chance) plus a value formula, with no invented numbers. The non-AI comparison is a cost-vs-quality table: majority baseline, cross-encoder, v1, v2, reusing the NLP results.
- 2026-10-24: Keep the Mac as a slow backup node for Production (about 7 to 8 minutes per assessment, v2 only one row at a time).
- 2026-10-24: Get the GPU that is needed (48 GB class, from the university or rented), not limited to the proposal's 24 GB.
- 2026-10-24: Keep every promise in the NLP proposal. Build the retrieval stage (Recall@5 for BM25, dense, hybrid) and the fine-tuned cross-encoder. Settings are chosen on the folds, then each final model runs once on B4, B7, B9.
- 2026-10-24: Release rule for v1 vs v2 approved before the final run (written in `data/test_new_LOCKED.md`). The MoE also runs once on B4, B7, B9 for the NLP report; that run is not part of the rule.
- 2026-10-22: Stopped majority-of-3 voting (no better, about 2.8x slower) and the relevance-first step (worse: 0.305 vs 0.424).
- 2026-10-22: A fix counts only if it beats today's setup on all three folds by more than the gap between folds (about 0.03 to 0.04). If none does, keep today's setup.
- 2026-10-22: Speed is judged per full assessment (all rows of one brief), not per row. The 10 s per row budget is dropped.
- 2026-10-22: Lock the AI labels for the new test set N1 to N3 with no human check. Report says the N labels are AI only. No more blind labelling by Hind.
- 2026-10-22: Start an improvement round: new locked test set, brief-level folds on the training briefs, one fix at a time, one challenger, one final comparison. NLP keeps the 0.472 result frozen.
- 2026-10-22: Final NLP setup for Qwen3-4B frozen at 0.472 on B4, B7, B9 (trained step 1 plus the original prompt on searched quotes). No more tuning on those rows.
- 2026-10-21: Re-test on briefs the model has not seen, because the 14 Oct dev rows shared briefs with the training rows.
- 2026-10-18: Start using this repo now, with a small layout: `data/`, `nlp/`, `docs/`, `prod/`. No rules files for AI tools.
- 2026-10-14: Accept the AI labels in `final_labels.json` as the dataset. Methods wording: two independent AI labelling passes, a stronger AI breaks ties, and a human review of disagreements sided with the AI (that review was not blind). Disclose AI use.
- 2026-10-14: Use Qwen3-4B (4-bit, MLX) as the model for experiments; revisit the MoE model (Qwen3-30B-A3B) later for Production.
- 2026-10-13: Label with two independent AI passes plus a stronger AI tie-break, instead of labelling by hand.
- 2026-10-12: NLP set is 13 briefs (B1 to B13). G1 and G2 are release-check briefs used only by the Production project.
- 2026-10-12: Profiles: 31 company capability profiles from public sources (about half Gulf), invented company aliases, synthetic passages always marked.
- 2026-10-11: One shared codebase and one interface for both courses. Full scope kept, no cuts.
- 2026-10-11: Same small model for both courses (Qwen3-4B) if the week-one check gives sensible output.
- 2026-10-11: Release-check set: two extra synthetic briefs used only for the Production release check.
- 2026-09-30: Production GPU runs only in time windows (beta, pilot, load tests), not always on.
- 2026-09-28: Production setup: cloud GPU with vLLM for the beta and load tests, the Mac for development.
- 2026-09-28: The Production project always serves the prompted small model, whatever wins the NLP comparison.
