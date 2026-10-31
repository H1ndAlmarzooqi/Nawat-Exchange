# Revised release check 3: result (rule in CHECK3_RULE.md, written before this run)

Rows: 338 (N 175, H 163), never answered by the GPU before. GPU runs: {'n': {'threshold': 0.5, 'batch_invariant': '1', 'resent': 0, 'seconds': 33.93}, 'h': {'threshold': 0.5, 'batch_invariant': '1', 'resent': 0, 'seconds': 30.48}}

| part | result | numbers |
|---|---|---|
| 1. macro-F1: GPU >= Mac - 0.04 | PASS | GPU 0.5760, Mac 0.5794, gap -0.0034 |
| 2. no clear drop: upper end of 95% interval >= 0 | PASS | interval -0.050 to +0.044 |
| 3. conflicts caught: GPU >= Mac - 1 | PASS | GPU 9, Mac 9 of 12 |
| 4. correct rows: GPU >= Mac - 10 | PASS | GPU 206, Mac 207 of 338 |

**Overall: PASS**

| run | macro-F1 | correct | per label |
|---|---|---|---|
| Mac v2 (final comparison, one row at a time) | 0.579 | 207/338 | no_bearing 122/191, reusable 27/47, adaptable 19/27, conflict 9/12, unknown 30/61 |
| GPU v2 (shipping configuration) | 0.576 | 206/338 | no_bearing 119/191, reusable 21/47, adaptable 20/27, conflict 9/12, unknown 37/61 |

Same label on GPU and Mac: 250/338; same step-1 decision: 314/338.
