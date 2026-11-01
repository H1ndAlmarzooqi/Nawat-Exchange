# New test set N1-N3: LOCKED 2026-10-22

175 rows, labels = two independent AI passes (opus, sonnet) + opus tie-break on 16 disagreements. Hind chose no human check for this set (22 Oct).
File test_new_LOCKED.json sha256 d32e3de2a567178c4987569998f497e968c6db9edb4a27a5f9bd1e5a56f2ab83
Label mix: {'no_bearing': 113, 'unknown': 27, 'adaptable': 11, 'reusable': 18, 'conflict': 6}
Rule: nothing is tuned on these rows. They are run once per setup in the final comparison (today's setup vs one challenger).

## Release rule, fixed before the final run (2026-10-22, after the fold results, before any N or G result)
Challenger = Qwen3-30B-A3B-4bit for step 2 (same step-1 filter, prompt, examples and quote search as I2).
The challenger replaces today's setup only if ALL hold:
1. macro-F1 on N is higher than today's setup on N;
2. macro-F1 on G (G1+G2) is not lower than today's setup on G by more than 0.02;
3. on N and on G, the challenger catches at most 1 fewer conflict row than today's setup (only 6 and 7 conflict rows, so 1 row is noise; conflicts are the costly misses);
4. total seconds per brief (rows one at a time on the Mac) is at most 15% above today's setup.
Otherwise today's setup stays (rollback). Each setup runs once on N and once on G; no re-runs after seeing results.

## Added 2026-10-24 (Hind approved the rule above)
For the NLP report (same test pairs for every model), the challenger also runs once on the old held-out briefs B4, B7, B9 (test_heldout.json). Today's setup already ran there once (0.472). This set is NOT part of the release rule.

## Decision 2026-10-28: ship v2 (Hind)
Final comparison (24 Oct, run once; final_results.md): checks 1-3 pass (N 0.572 vs 0.554; G 0.526 vs 0.383; conflicts equal, N 4/6 and G 6/7).
Check 4 was ambiguous because the rule did not name a set: N +18% (fail), G 0%, all five release-check briefs +9.5% (pass). A realistic 100-row assessment (B13, architecture experiment 1) was +9%.
Hind decided on 28 Oct to ship the bigger MoE (Qwen3-30B-A3B-4bit for step 2) as v2.
Conditions: the speed check and the scores are re-done on the real GPU in the batched serving mode before release (mlx batching changed 15-22 of 100 labels, so Mac one-at-a-time scores don't carry over). If v2 fails there, v1 comes back (rollback).
Knock-on: production needs a GPU with about 40-48 GB (v2 peaks at 20.8 GB on the Mac vs 5.9 GB for v1).

## Update 2026-11-01: check 2 replaced for future releases (Hind approved)
The 0.02 limit on G1/G2 (115 rows) is far below the measuring error there (95% interval width about 0.19), so check 2 is replaced by `prod/release_rules/CHECK2_RULE.md` for every release after v2: all 453 untuned rows (G1/G2 + N + H) pooled, both releases run once on the serving GPU, pass = higher macro-F1 (or the written-in-advance speed path), conflicts at most 1 fewer of 19, at most 14 fewer correct rows; speed judged only in the GPU performance check. v2's ship decision (28 Oct) is not re-judged.
