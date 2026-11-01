# Release check 2 (is a new release better than the live one?), revised rule

Written 1 November 2026, before any candidate for the next release has been run on these rows.
Approved by Hind on the decision card at 16:33 UTC, 1 November 2026. This rule replaces check 2 in LOCKED.md and
architecture doc Section J.3 row 2. It applies to the NEXT release (v3 or any later one). v2 already shipped under the
old rule and is not re-judged.

## What the old rule says and why it does not work
Old check 2 (LOCKED.md, architecture doc J.3 row 2): the new release must
(a) score a higher macro-F1 than the live release on the new test set N (175 rows),
(b) score no more than 0.02 lower on G1/G2 (115 rows),
(c) catch at most 1 fewer conflict row on each set, and
(d) be at most 15% slower per brief.

The 0.02 limit is much smaller than the measuring error on 115 rows. Measured on the saved v1 and v2 answers
(paired bootstrap, 5,000 resamples, seed 0):

| rows used | v2 minus v1 macro-F1 | 95% interval | interval width |
|---|---|---|---|
| G1/G2 only (115) | +0.143 | +0.048 to +0.239 | 0.19 |
| N only (175) | +0.018 | -0.075 to +0.111 | 0.19 |
| H only (163) | +0.099 | +0.012 to +0.188 | 0.18 |
| G + N + H pooled (453) | +0.084 | +0.033 to +0.133 | 0.10 |

So on G1/G2 alone the score can move by about 0.1 either way by chance. A 0.02 limit there is about one fifth of
the noise: an equally good release would fail it often and a slightly worse one could pass by luck. Part (a) has
the same problem: v2's "higher on N" (+0.018) was a coin flip. Part (d) was ambiguous on 24 October because it did
not say which set, and it measured one-row-at-a-time Mac speed, which is not how production runs.

## Revised rule

Rows: all 453 labelled rows that nothing was ever tuned on, scored pooled (one macro-F1):
G1/G2 (115), N1 to N3 (175), H = B4, B7, B9 (163). 19 conflict rows in total.

How it is run: the live release and the candidate both run all 453 rows ONCE, on the serving GPU, in the serving
mode (vLLM, batch-invariant mode on, all rows of a brief sent together). A row lost to a technical error may be
re-sent; an answered row is never re-run.

The candidate replaces the live release only if ALL hold:
1. Better: candidate macro-F1 is higher than the live release's.
   (Alternative for a release that is meant to be faster or cheaper rather than better: candidate macro-F1 is at
   most 0.03 lower AND the paired bootstrap 95% interval for candidate-minus-live reaches 0 or above AND check 5
   shows at least 20% less GPU time per assessment. Which path applies is written down before the run.)
2. Conflicts: candidate catches at least as many conflict rows as the live release, minus 1 (out of 19).
3. Correct rows: candidate gets at least as many rows right as the live release, minus 14 (3% of 453).
4. Speed is not part of check 2 any more. It is judged only in check 5 (P95 time and GPU-seconds per full
   assessment on the GPU, at the same load), which is how production actually runs.

Reported every time but not a pass rule: per-label scores (no_bearing, reusable, adaptable, conflict, unknown),
because each label has too few rows (as few as 19 to 36) to decide on.

How v2 would have done under this rule (Mac answers): 0.569 vs 0.485 (higher, and the interval +0.033 to +0.133 is
clearly above 0), conflicts 15 vs 16 (allowed), correct 278 vs 254. Clear pass.

## Rules that keep the test fair
- Nothing is tuned on these 453 rows. A new model or prompt is developed only on the training briefs.
- Only the pass/fail and the summary numbers are looked at during development, never row-by-row mistakes on these
  rows.
- Because the same rows are reused by every release, add freshly labelled briefs to this set when possible
  (about 2 to 3 new briefs, about 150 rows, before the final submission if time allows).
