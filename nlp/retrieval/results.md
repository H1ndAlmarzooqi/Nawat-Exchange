# Stage 1 retrieval: results (24 Oct 2026)

What the NLP proposal promised: BM25 (SQLite FTS5) plus sentence embeddings (FAISS), merged into about five candidates, with Recall@5 for BM25-only, dense-only and hybrid. This is that experiment.

## Setup (fixed before scoring, nothing tuned)

- **Query:** the whole initiative brief (title, sector, description, all requirements).
- **Search space:** all 31 capability profiles.
- **BM25:** SQLite FTS5 with stemming, over each profile's full text (summary, known/unknown note, components, quotes).
- **Dense:** all-MiniLM-L6-v2 (the standard Sentence-BERT model), FAISS index. Each profile is split into chunks (header, one per component with its quotes, the known/unknown note), and the profile's score is its best chunk. That gives 173 chunks, and none was cut short by the 256-token limit.
- **Hybrid:** reciprocal rank fusion of the two rankings (k = 60, the usual default).
- **Answer key:** each brief's `relevant` list (2 to 5 profiles, 62 in total over 18 briefs). Near-misses are look-alike profiles. They are counted when they get into the top 5, but they are not counted as errors.
- **Briefs:** all 18 (B1 to B13, G1, G2, N1 to N3). Since nothing was tuned, using the locked sets here does not leak into later work.

## Results

| | BM25 only | Dense only | Hybrid |
|---|---|---|---|
| **Recall@5** (mean over 18 briefs) | **0.86** | 0.81 | 0.85 |
| Relevant profiles found | 53 / 62 | 50 / 62 | 52 / 62 |
| Briefs with every relevant profile in the top 5 | 10 / 18 | 9 / 18 | 9 / 18 |
| Top-ranked profile is relevant | 18 / 18 | 17 / 18 | 18 / 18 |
| Near-misses pulled into the top 5 | 7 | 17 | 15 |
| Recall@5, old held-out briefs B4, B7, B9 | 0.89 | 1.00 | 0.89 |
| Recall@5, locked briefs G1, G2, N1 to N3 | 0.87 | 0.67 | 0.87 |

**Plain reading:** BM25 and hybrid are tied, and both do better than dense alone. Hybrid does not beat BM25. With 18 briefs, a gap of 0.01 to 0.05 is one to three profiles, so none of these differences is reliable. The clear finding is that dense alone is weaker and pulls in more look-alikes.

## Why hybrid does not beat BM25

Hybrid and BM25 reach the same Recall@5 on 17 of the 18 briefs. They differ only on B6 (utility load and solar forecasting), where BM25 finds all 4 relevant profiles and hybrid finds 3. On B6, dense alone is poor (0.50) and pulls two look-alike profiles (P4, P31) up the ranking.

The two retrievers mostly miss the same profiles. Dense finds 3 relevant profiles that BM25 misses (B7 P20, B11 P28, B13 P23). BM25 finds 6 that dense misses (B6 P13 and P16, B13 P10, G1 P19, N1 P10, N2 P18). Reciprocal rank fusion gives both lists equal weight and rewards profiles that both rank fairly high. So a profile that only one retriever finds tends to lose its place to profiles both rank in the middle. For example, in B7 dense ranks P20 third and BM25 ranks it 24th, so hybrid ends up ranking it 12th. Hybrid keeps 1 of the 3 dense-only finds and 4 of the 6 BM25-only finds, and ends one profile below BM25.

The deeper reason is the data. The briefs were written with the profiles in view, so they use the same words. That is exactly where BM25 is strong. The case the proposal gives for embeddings, capabilities "expressed differently", hardly occurs in these 18 briefs. So this test cannot show the benefit hybrid is meant to bring. It does not show that hybrid is useless. I did not change the fusion weights, because choosing a weight on these same 18 briefs would be tuning on the test.

## Sensitivity check: a stronger embedding model (29 Oct)

A fair question is whether dense retrieval lost only because MiniLM is the smallest standard model. To test this I re-ran the comparison once with BAAI/bge-base-en-v1.5, using its own retrieval instruction as a query prefix. It is a larger model that does well on retrieval benchmarks. The model was chosen before the run, and nothing else changed: same chunks, same best-chunk scoring, same fusion. It ran on Hind's Mac, because this cloud machine cannot reach Hugging Face. Output: `sensitivity_bge_base/retrieval_results.json`.

| | BM25 | Dense | Hybrid |
|---|---|---|---|
| Recall@5, MiniLM (main run) | 0.86 (53/62) | 0.81 (50/62) | 0.85 (52/62) |
| Recall@5, bge-base | 0.86 (53/62) | **0.77 (48/62)** | 0.86 (53/62) |
| Briefs with all relevant found, bge-base | 10 | 8 | 11 |
| Near-misses in top 5, bge-base | 7 | 15 | 13 |

**Plain reading:** the conclusion does not depend on the embedding model. With the stronger model, dense alone is still below BM25, and in fact slightly worse than MiniLM. Hybrid again ties BM25. It now gains B13 (finds P23) and loses G2 (drops P5). Report MiniLM as the main result, as fixed in advance, and this run as the robustness check.

## Where retrieval fails (short error note)

BM25 misses 9 relevant profiles, hybrid 10 and dense 12. Most misses share one pattern. The missed profile is relevant because of **one requirement**, not because of the brief's overall topic:

- B1 (port documents and crane alerts) misses P5, edge defect inspection, at rank 17 to 20. P5 matters only for R7, "alerts keep working when the network is down".
- B7 (petrochemical safety cameras): BM25 and hybrid miss P20, port auto-gate recognition (rank 12 to 24). Dense finds it.
- B8 (bank offers) misses P3, destination suggestions, and P28, marketplace recommendations, with all three methods.
- G2 (chest X-ray triage) misses P21, flare-stack cameras at the edge, with all three methods.
- N1 (municipal permits) misses P9, the telecom chatbot, with all three methods.

A query built from the whole brief is dominated by the main topic, so a profile that only covers a side requirement drops out. The likely fix is to also search once per requirement and merge the results. I have **not** run that: it would be a second round of design on the same 18 briefs, and the stop rule for this item was three numbers and an error note.

## Caveats for the write-up

- **Shared wording may flatter BM25.** The briefs were written with the profiles in view, so they share words with them. That helps BM25 more than it would on real initiative documents.
- **Small sample.** There are only 18 briefs and 31 profiles. Report the results as a proof of concept, as the proposal already says.

## Knock-on effects (read this)

1. **More rows per assessment.** Today each labelled brief has rows only for its hand-picked relevant profiles: on average 67 rows (range 48 to 95). Running the top 5 retrieved profiles instead gives every requirement × component of 5 profiles: on average **97 to 100 rows (range 85 to 140)**. That is about 45% more model calls per assessment. On the Mac, one row at a time at about 7 s per row, that is about 11 to 12 minutes per assessment (up from about 8). The 90-second target in the Production proposal already needed batched parallel rows on a GPU. Now it needs that for about 100 rows instead of about 67, so the batching experiment should use about 100 rows per assessment.
2. **Unlabelled rows.** Retrieved profiles that are not on the relevant list (on average about 1 per brief) have no gold labels. A full end-to-end score (retrieval plus labelling) cannot be computed on them. The labelling score stays on the labelled relevant pairs, and the extra rows should mostly come out as "no bearing". This matches the two-stage evaluation in the proposal.
3. **Speed and hardware.** Retrieval itself is negligible: about 5 s to index all profiles once, and about 15 to 22 ms per brief on a 4-core CPU. It needs no GPU and no Mac.

## Reproduce

From the repo root: `pip install -r nlp/retrieval/requirements.txt`, `./nlp/retrieval/get_model.sh` (downloads the model and checks its checksum), then `python nlp/retrieval/retrieval.py`. It needs `data/briefs_new.json` and `data/final_labels_new.json` for N1 to N3. Without them it scores the other 15 briefs. On 28 Oct, a re-run with the pinned package versions gave identical rankings for all 18 briefs. The run takes under 10 seconds on a 4-core CPU.

## Files

- `retrieval.py`: the experiment (one script).
- `retrieval_results.json`: the top 5 for every brief and method, the missed profiles and their ranks, the row counts, and a summary block (totals, hybrid vs BM25, profiles found by only one retriever).
- `requirements.txt`, `get_model.sh`: pinned packages and the model download.
- `sensitivity_bge_base/retrieval_results.json`: the bge-base run (`--st-model BAAI/bge-base-en-v1.5 --query-prefix "Represent this sentence for searching relevant passages: "`; needs sentence-transformers and Hugging Face access).
- Embedding model: all-MiniLM-L6-v2 ONNX export (Chroma's mirror, sha256 of the tar 913d7300…ec3), run with onnxruntime. Packages: faiss-cpu, onnxruntime, tokenizers, numpy.
