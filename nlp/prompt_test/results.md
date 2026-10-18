# Prompt experiment: Qwen3-4B-4bit

Greedy decoding. Macro-F1 averages the F1 of the 5 labels. Evidence match counts rows with a gold quote id.

## dev100 (100 rows, 20 per label)

| setup | accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row |
|---|---|---|---|---|---|---|---|---|---|---|
| A original zero-shot | 40/100 | 0.365 | 4/20 | 11/20 | 14/20 | 11/20 | 0/20 | 22/60 | 0 | 0.55 |
| B rules_v2 | 45/100 | 0.404 | 7/20 | 15/20 | 10/20 | 13/20 | 0/20 | 10/60 | 0 | 0.82 |
| C rules_v2 + 10 examples | 32/100 | 0.276 | 4/20 | 14/20 | 3/20 | 11/20 | 0/20 | 22/60 | 0 | 4.94 |
| C + thinking | 49/100 | 0.438 | 9/20 | 17/20 | 1/20 | 16/20 | 6/20 | 33/60 | 0 | 8.85 |

Best on dev by macro-F1 (ties: faster): **C + thinking**

## test_heldout (163 rows, 3 held-out briefs) — C + thinking

Only 6 conflict rows: conflict recall here is not reliable.

| accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row |
|---|---|---|---|---|---|---|---|---|---|
| 71/163 | 0.413 | 31/78 | 26/29 | 3/16 | 5/6 | 6/34 | 23/51 | 0 | 8.96 |

Confusion (rows = gold):

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 31 | 33 | 7 | 2 | 5 | 0 |
| reusable | 1 | 26 | 1 | 1 | 0 | 0 |
| adaptable | 5 | 7 | 3 | 0 | 1 | 0 |
| conflict | 1 | 0 | 0 | 5 | 0 | 0 |
| unknown | 8 | 17 | 1 | 2 | 6 | 0 |

## Confusion tables on dev100 (rows = gold, columns = predicted)

### A original zero-shot

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 4 | 2 | 11 | 1 | 2 | 0 |
| reusable | 1 | 11 | 7 | 1 | 0 | 0 |
| adaptable | 1 | 5 | 14 | 0 | 0 | 0 |
| conflict | 2 | 2 | 5 | 11 | 0 | 0 |
| unknown | 1 | 3 | 15 | 1 | 0 | 0 |

### B rules_v2

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 7 | 3 | 9 | 1 | 0 | 0 |
| reusable | 1 | 15 | 4 | 0 | 0 | 0 |
| adaptable | 2 | 8 | 10 | 0 | 0 | 0 |
| conflict | 3 | 3 | 1 | 13 | 0 | 0 |
| unknown | 4 | 5 | 8 | 3 | 0 | 0 |

### C rules_v2 + 10 examples

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 4 | 7 | 4 | 4 | 1 | 0 |
| reusable | 2 | 14 | 4 | 0 | 0 | 0 |
| adaptable | 6 | 11 | 3 | 0 | 0 | 0 |
| conflict | 5 | 2 | 2 | 11 | 0 | 0 |
| unknown | 5 | 9 | 3 | 3 | 0 | 0 |

### C + thinking

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 9 | 5 | 0 | 1 | 5 | 0 |
| reusable | 2 | 17 | 1 | 0 | 0 | 0 |
| adaptable | 4 | 12 | 1 | 3 | 0 | 0 |
| conflict | 2 | 2 | 0 | 16 | 0 | 0 |
| unknown | 6 | 4 | 0 | 4 | 6 | 0 |

