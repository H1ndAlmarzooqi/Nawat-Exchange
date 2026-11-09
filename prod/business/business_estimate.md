# How often the same AI capability gets built twice: a first estimate from a public sample

Made on 3 Nov 2026 for the AI in Production implementation draft. It answers the professor's tip: "Sample past portfolio initiatives and count overlaps to produce a first estimate of duplicated spend."

## Why this sample

No sovereign fund or holding group publishes a full list of its companies' AI projects. The closest public equivalent is the **2024 US Federal AI Use Case Inventory**: one owner (the US federal government), 41 agencies that run their own budgets and IT, and 2,133 AI use cases reported in a fixed format (name, purpose, outputs, stage, whether it was built under contract or in-house, and whether it reuses other AI work). Structurally it matches the Nawat problem: many semi-independent units under one owner, each starting AI work on its own. It is a proxy, not a portfolio of companies. Say so in the write-up.

Source: OMB, 2024 Federal AI Use Case Inventory, consolidated file `2024_consolidated_ai_inventory_raw_v2.csv`, https://github.com/ombegov/2024-Federal-AI-Use-Case-Inventory (summary as of 23 January 2025).

## Method

1. Eight common capability families were defined as keyword patterns before counting (`families.py`): chatbot or virtual assistant; document data extraction / OCR; speech to text; machine translation; summarisation; code assistant; enterprise search / retrieval; cybersecurity threat detection. Families that turned out too vague to count (fraud/anomaly, triage, image detection, forecasting) were dropped after the precision check below, and are not in the totals.
2. Each use case's name, purpose and output description were matched against the patterns.
3. **Precision check:** 10 random matches per family (fixed seed) were read by hand and judged as truly in that family or not (`precision_samples.txt`). Counts are scaled down by that precision.
4. When a use case matched several families, it was counted once, in the first matching family in a fixed order (most specific first).

## Results

| Capability family | Use cases | Hand check (of 10) | Adjusted | Agencies | Repeats inside the same agency |
|---|---|---|---|---|---|
| Chatbot or virtual assistant | 123 | 8 | ~98 | 26 | ~78 |
| Enterprise search / retrieval | 89 | 9 | ~80 | 20 | ~62 |
| Summarisation | 78 | 7 | ~55 | 22 | ~39 |
| Document extraction / OCR | 77 | 8 | ~62 | 20 | ~46 |
| Speech to text | 65 | 9 | ~58 | 20 | ~40 |
| Cybersecurity threat detection | 42 | 10 | 42 | 15 | 27 |
| Machine translation | 40 | 9 | ~36 | 15 | 22 |
| Code assistant | 11 | 10 | 11 | 10 | 1 |
| **Total** | **525 of 2,133 (25%)** | | **~442** | | **~316** |

"Repeats inside the same agency" counts the entries beyond the first one per agency and family, scaled by precision. It is the conservative count: it allows every agency one of each, and counts only what the same agency reported again. 84 agency-and-family pairs have two or more separate entries.

Two more facts from the same file:
- Of the 1,064 use cases that answered the reuse question, **477 (45%) say they reuse no internally developed tooling, code or infrastructure from any other AI effort in their agency.** Only 123 (12%) reuse production code from another use case.
- 33% of all use cases were built fully or partly under contract, so a repeat often means a separate procurement.

## What this does and does not show

- It shows that **about one in four AI projects in a large multi-unit organisation falls into a handful of capabilities that many units build separately**, and that most units do not reuse each other's work. That is the "how often" baseline the professor asked for.
- It does **not** show that every repeat was waste. A chatbot for veterans and one for tax staff may rightly be separate. Telling which repeats could really be reused, given language, hosting, data location and licensing, is exactly the judgement Nawat makes. So the ~316 repeats are the pool of candidates for reuse, not the amount of waste.
- The file has no project costs, and the US spending database could not be reached from my sandbox. So money is shown as a scenario below, using the value formula already in architecture Section A.3 (BR3), with every input labelled as an assumption.

## Money: scenario only (assumptions, not measurements)

Avoidable spend = repeats × share that could really reuse × cost of one separate build.

| Share that could really reuse | Build cost USD 50,000 | USD 150,000 | USD 500,000 |
|---|---|---|---|
| 10% (32 repeats) | USD 1.6 M | USD 4.7 M | USD 15.8 M |
| 25% (79 repeats) | USD 4.0 M | USD 11.9 M | USD 39.5 M |
| 50% (158 repeats) | USD 7.9 M | USD 23.7 M | USD 79.0 M |

All three build costs and all three shares are assumptions chosen to span a plausible range, not sourced figures. Hind can replace the build cost with a figure from her own experience. Even the most pessimistic cell (USD 1.6 M) is far above the system's yearly running cost (architecture Section I.4), so the conclusion does not hinge on the exact numbers.

## Files

`families.py` (patterns and counting), `family_counts.json` (raw counts before the one-family-per-use-case step), `precision_samples.txt` (the 10 random matches per family that were checked by hand).
