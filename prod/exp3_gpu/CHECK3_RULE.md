# Release check 3 (same quality on the GPU as on the Mac), revised rule

Written 31 October 2026, 17:05 UTC (21:05 UAE time), before the GPU has produced any answer on the rows below.
Approved by Hind on the decision card at 16:56 UTC.

## Why the rule changed
The first rule (GPU macro-F1 no more than 0.02 below the Mac on G1/G2, 115 rows) cannot be measured with 115 rows:
on run 2, the paired bootstrap 95% interval for the GPU-minus-Mac macro-F1 gap was -0.144 to +0.067, and two identical
GPU runs already differ by more than 0.02. The G1/G2 results (run 1: 0.427; run 2: 0.487; Mac 0.526) are reported as
they are and are NOT used to decide.

Disclosure: run 2's G1/G2 gap (0.039) would have passed part 1 of the new rule. That is why the decision is made only
on rows the GPU has never answered.

## Rows
The 338 rows the GPU has never answered and that already have Mac v2 answers:
- N: locked new test set, briefs N1 to N3, 175 rows (Mac v2: raw_moe_N.json)
- H: NLP held-out briefs B4, B7, B9, 163 rows (Mac v2: raw_moe_H.json)
Scored pooled (one macro-F1 over 338 rows). Mac v2 on these rows: macro-F1 0.5794, 207/338 correct, conflicts 9/12.

## GPU setup (fixed now; this is the configuration that would ship)
v2 on one A100 80 GB of gpu-02, vLLM 0.13.0; step-1 cutoff 0.50 (re-picked on the 61 validation rows on 31 October);
batch-invariant mode on both servers; all rows of a set sent together; each set run ONCE.
A row with no answer because of a technical error (lost connection) may be re-sent; an answered row is never re-run.

## Pass rule: all four must hold
1. Macro-F1: GPU >= Mac - 0.04. The 0.04 margin is half of v2's average gain over v1 on the three test sets
   (N +0.018, G1/G2 +0.143, H +0.099; mean 0.087), so a passing GPU v2 keeps most of the reason v2 was chosen.
2. No clear drop: the paired bootstrap 95% interval (5,000 resamples of the 338 rows, seed 0) for GPU-minus-Mac
   macro-F1 must reach 0 or above (upper end >= 0).
3. Conflicts caught: GPU >= Mac - 1 (Mac 9 of 12, so at least 8).
4. Correct rows: GPU >= Mac - 10 (Mac 207, so at least 197; 10 rows = 3% of 338).

## If it fails
v2 stays Mac-only for live use; the GPU is reported as a speed result; no further tuning on these rows.
