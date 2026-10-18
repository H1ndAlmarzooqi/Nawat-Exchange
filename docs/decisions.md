# Decisions

Newest first. Each line is a decision Hind made, with the date.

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
