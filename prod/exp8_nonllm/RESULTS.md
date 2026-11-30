# Experiment 8: keyword and embedding matchers as the non-LLM comparison

Run on 3 Nov 2026. It answers the professor's tip: "Use a keyword or embedding matcher as your non-LLM comparison." The keyword matcher was run in the cloud and again on the Mac (same score, 0.391). The embedding matcher and the paired comparison ran on Hind's Mac (M4 Max, existing `retrieval_check/.venv`, BAAI/bge-base-en-v1.5). Mac folder: `~/Desktop/NLP/Project/nonllm_check/`.

## Method (`nonllm.py`)

- **Keyword matcher:** the share of the requirement's content words (simple stemming, stop words removed) that appear in the component's description and its own quotes.
- **Embedding matcher:** cosine similarity between the requirement and the same component text, with bge-base-en-v1.5.
- Both turn the similarity into a label with three cut-offs: above the highest one is reusable, then adaptable, then unknown, and below all three is no bearing.
- **Conflict rules** (the "+ rules" rows): five fixed keyword rules covering a required cloud vendor against a different vendor, a data-location requirement against a foreign region, a self-hosted or no-third-party requirement against a managed service, a production requirement against R&D or pilot maturity, and Arabic required against English-only. I wrote them after reading the conflict reasons in the **training** rows only. On those rows they catch 40 of 55 conflicts and fire on 61 rows.
- The cut-offs were chosen on the 752 training rows (train.json + dev100.json) by macro-F1. The 163 held-out rows (briefs B4, B7 and B9, the same rows as the BR4 table) were then scored once. Scoring is the same five-label macro-F1 as the cross-encoder and Qwen runs.
- `compare.py`: paired bootstrap on the same rows, 10,000 resamples, seed 0. v1 = `nlp/prompt_test/finetune/fair/raw_I2_test.json`, v2 = `nlp/prompt_test/finetune/improve/final/raw_moe_H.json`. They reproduce 0.472 and 0.571.

## Results (163 held-out rows)

| Method | Macro-F1 | Reusable found (of 29) | Adaptable (of 16) | Conflict (of 6) | Unknown (of 34) | No bearing (of 78) | Seconds per row | Minus v1 (95% interval) | Minus v2 (95% interval) |
|---|---|---|---|---|---|---|---|---|---|
| v2: Qwen3-4B step 1 + Qwen3-30B-A3B step 2 | **0.571** | 20 | 10 | 5 | 16 | 36 | 8.27 (Mac) | | |
| v1: Qwen3-4B two-step | **0.472** | 25 | 7 | 6 | 4 | 35 | 6.87 (Mac) | | |
| Embedding (bge-base) + conflict rules | 0.419 | 5 | 2 | 3 | 14 | 56 | 0.013 | -0.053 (-0.199 to +0.081) | -0.152 (-0.289 to -0.033) |
| Keyword + conflict rules | 0.391 | 6 | 1 | 3 | 8 | 59 | 0.00002 | -0.081 (-0.225 to +0.050) | -0.180 (-0.317 to -0.055) |
| Embedding alone | 0.283 | 5 | 2 | 0 | 14 | 56 | 0.010 | -0.189 (-0.293 to -0.076) | -0.288 (-0.391 to -0.169) |
| Keyword alone | 0.256 | 6 | 1 | 0 | 8 | 59 | 0.00002 | -0.216 (-0.318 to -0.101) | -0.315 (-0.419 to -0.193) |
| Fine-tuned cross-encoder (NLP project) | 0.170 | 0 | 0 | 1 | 1 | 78 | 0.026 | | |
| Majority label (always no bearing) | 0.129 | 0 | 0 | 0 | 0 | 78 | | | |

Cut-offs (unknown / adaptable / reusable): keyword 0.091 / 0.167 / 0.400; embedding 0.457 / 0.516 / 0.593. Evidence quote right with the right label: keyword + rules 3 of 51, against 23 (v1) and 26 (v2).

## What it means (plain)

1. **v2 is clearly better than both simple matchers.** It is ahead by 0.15 to 0.18 macro-F1, and the 95% intervals stay below zero.
2. **v1 is not clearly better than a matcher with hand-written conflict rules.** The gap (0.05 to 0.08) is inside the noise of 163 rows. This corrects the architecture document, which says the cheap methods "barely beat always saying no bearing". That was true of the cross-encoder, not of a keyword matcher with rules.
3. **Where the matchers lose matters for the business case.** They find 5 or 6 of 29 reusable components, against 20 to 25 for the model, and almost never the right quote (3 of 51). Reuse is the thing Nawat exists to find. The matchers' macro-F1 is held up mostly by the conflict rules (3 of 6 conflicts) and by unknown and no bearing.
4. **The conflict rules flatter the matchers on this data.** The synthetic briefs state constraints in explicit words ("only on the group's Azure tenant", "inside the UAE"), and the rules were written for exactly those phrasings. Real initiative documents phrase constraints less predictably. Without the rules, both matchers drop to 0.26 to 0.28.
5. **Design consequence (cheap, optional):** the five conflict rules cost nothing to run and catch explicit constraint clashes. They could run next to the model as a cross-check: a row the rules call conflict but the model calls reusable gets flagged for the analyst. This is not part of the current design. Raise it as an option, don't add it silently.

## Data note

The Mac's `retrieval_check/repo/data/` copy of test_heldout.json tags one passage in 24 B4 rows (profile P25) with "[synthetic]". Other copies do not. Labels and row IDs are identical, so the release scores are unaffected, and the keyword score was 0.391 on both copies.

## Files

`nonllm.py`, `compare.py`, `out_keyword/` (cloud keyword run). `out_embedding/` holds the embedding rows (with and without rules), `results_both.json` and `compare.json`, copied unchanged from the Mac's `nonllm_check/out/` on 30 Nov 2026.
