# Held-out scores on capabilities never seen in training (29 Oct 2026)

**Why:** the NLP proposal says splits will happen "at the complete initiative and capability level". The held-out briefs B4, B7 and B9 are new initiatives, but some of their profiles also appear in training briefs. This note scores the existing held-out predictions separately on profiles the models never saw in training. Nothing was re-run or re-trained. `slice.py` re-scores the saved outputs with the same macro-F1 function as every other reported number.

**Unseen profiles:** P20, P21, P25, P29 and P30, which cover 124 of the 163 held-out rows. None of them has a labelled row in any training brief, and the 12 worked examples in the Qwen prompts all come from training briefs. (Note added 30 Nov 2026: the 15 extra training briefs T1-T15, written on 4 Nov after this note, include P25 in T6. Only the fine-tuned MoE of Appendix C trained on T1-T15, and it was never scored on these rows, so every number in this table is unaffected.) **Seen:** P23 and P5 (39 rows).

| setup | all 163 rows | unseen profiles (124 rows) | seen profiles (39 rows) |
|---|---|---|---|
| prompted MoE (Qwen3-30B-A3B) | 0.571 | **0.551** (64/124 right) | 0.627 (23/39) |
| prompted Qwen3-4B (frozen setup) | 0.472 | **0.453** (55/124) | 0.570 (22/39) |
| fine-tuned cross-encoder | 0.170 | **0.191** (69/124) | 0.092 (11/39) |
| majority label (always no_bearing) | 0.129 | 0.140 (67/124) | 0.088 (11/39) |

Macro-F1 over the 5 labels; the counts in brackets are rows labelled correctly.

**Plain reading:**
- **The ranking holds on unseen capabilities.** MoE is first, then Qwen3-4B, with the cross-encoder near the majority baseline. Both prompted models score only about 0.02 below their all-rows figure, so the held-out result is not driven by profiles they had already seen.
- **The seen slice looks higher, but it is too small to read.** It has only 39 rows, including 3 conflict rows and 6 adaptable rows, so one row can move a label's F1 by a lot. Its label mix also differs from the unseen slice. Do not claim that the models "memorise" seen profiles from this table.
- **The cross-encoder** stays near the majority-label level on both slices. On unseen profiles it labels 106 of 124 rows no_bearing, and it calls 10 of the 18 reusable rows conflict.

**For the write-up:** state that the test split is by initiative, and that 124 of the 163 held-out rows also involve capabilities absent from training. Report the unseen-profile column as the capability-level result. The limitation that stays is that unseen capabilities appear only in B4, B7 and B9, and only five of them.
