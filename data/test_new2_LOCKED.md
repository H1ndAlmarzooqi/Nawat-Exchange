# Fresh test set N4-N6: LOCKED 2026-11-01

170 rows from 3 new briefs written 1 Nov 2026 (briefs_new2.json, mk_new2.py), before any model saw them:
- N4 mobile operator network faults and fraud (P19, P25, P9), 55 rows
- N5 hospital group X-ray triage, claims, WhatsApp follow-up (P22, P24, P8), 55 rows
- N6 refinery planning, flare watch, pump maintenance (P31, P21, P4), 60 rows
Profiles are reused from earlier briefs in new combinations (same as N1-N3).

Labels: two independent AI passes (A: opus, B: sonnet; separate folders, neither saw the other) agreed on 126 rows;
a stronger AI tie-break (opus) settled the 44 rows where label or proof differed (6 low confidence). No human labelling (Hind's standing choice).
Label mix: no_bearing 101, reusable 30, unknown 15, conflict 13, adaptable 11.
File test_new2_LOCKED.json sha256 bbc119051f766ceebbd41cf48b3744c6c27f34990d847fb3727638eea2d2db8d (same row format as test_new_LOCKED.json).

Rule: nothing is tuned on these rows. Fixes are chosen on the training folds only (fixes/improve2.py).
The chosen candidate and v2 each run ONCE on this set and once on the 453-row release gate (G1/G2 + N + H), GPU shipping setup.

## Release rule (fixed 1 Nov 2026, before any model answered these rows; approved as part of the plan by Hind)
The candidate replaces v2 only if ALL hold:
1. macro-F1 higher than v2 on N4-N6 AND on the 453-row gate;
2. on the gate, no single label's F1 lower than v2's by more than 0.05;
3. conflicts caught at most 1 fewer than v2 on each set;
4. GPU time per assessment at most 15% above v2.
Otherwise v2 stays.
