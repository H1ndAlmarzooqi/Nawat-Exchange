# Fine-tune v2 vs shipped v2: decision rule (written 15 Nov 2026, before any fine-tuned answer exists)

Candidate: v2 step 2 (Qwen3-30B-A3B) + LoRA adapter (QLoRA r16, attention only, 1 epoch), short-reason targets.
Current: shipped v2 (same model, prompt rules_v3 + 12 worked examples, thinking on).
Step 1 (Qwen3-4B filter) is identical for both, so only step-2 answers differ.

## Stage 1: training folds (choose, no test rows)
Fold adapters F1, F2, F3 are each trained without that fold's briefs (old train briefs + dev100 + all 840 train2 rows),
then the adapter and v2 answer the same fold rows in the same GPU run.
Pass only if the adapter's macro-F1 beats v2 on ALL 3 folds by more than 0.03 each
(the between-fold gap; same bar MoE had to clear on 22 Oct).

## Stage 2: fresh locked set N4-N6 (170 rows) + 453-row release gate, ONCE
The final adapter (trained on all training rows, "ALL") and v2 each answer N4-N6 and the gate once, GPU serving setup.
The adapter replaces v2 only if Stage 1 passed AND all of the rules fixed in
data/test_new2_LOCKED.md (1 Nov) hold:
1. macro-F1 higher than v2 on N4-N6 AND on the 453-row gate;
2. on the gate, no single label's F1 lower than v2's by more than 0.05;
3. conflicts caught at most 1 fewer than v2 on each set;
4. GPU time per assessment at most 15% above v2.

If Stage 1 fails, v2 stays. Both models still answer N4-N6 once so the NLP report has clean numbers
for both, but those numbers cannot change the decision.

## Deadline
If Stage 2 results are not in by 24 Nov 2026 23:59 UAE time, v2 stays and the run is reported as unfinished.

## What gets reported either way
Fold macro-F1 per fold, per-label F1, N4-N6 and gate macro-F1 with paired bootstrap 95% CI (5000, seed 0),
generated tokens and GPU seconds per assessment, training time and peak memory.
N4-N6 labels come from two independent annotation passes + adjudication; nothing was tuned on N4-N6 or the gate.
