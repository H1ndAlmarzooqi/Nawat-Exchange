# Improvement round: brief-level folds on the training briefs

Each fold's rows come from briefs its step-1 adapter never saw. Scores pool all fold rows. Seconds include step 1. '+ev' = evidence check applied after the answer (no extra time).

| setup | folds | accuracy | macro-F1 | F1 per fold | no_bearing | reusable | adaptable | conflict | unknown | mean s/row | p90 s/row |
|---|---|---|---|---|---|---|---|---|---|---|---|
| today's setup (I2) | F1, F2, F3 | 355/740 | 0.424 | F1 0.41, F2 0.442, F3 0.411 | 232/428 | 29/39 | 20/88 | 41/53 | 33/132 | 6.62 | 11.22 |
| today's setup (I2) + evidence check | F1, F2, F3 | 366/740 | 0.444 | F1 0.45, F2 0.483, F3 0.4 | 232/428 | 24/39 | 18/88 | 41/53 | 51/132 | 6.62 | 11.22 |
| bigger MoE model in step 2 | F1, F2, F3 | 416/740 | 0.532 | F1 0.518, F2 0.577, F3 0.504 | 256/428 | 26/39 | 39/88 | 38/53 | 57/132 | 7.07 | 12.32 |
| bigger MoE model in step 2 + evidence check | F1, F2, F3 | 413/740 | 0.53 | F1 0.525, F2 0.571, F3 0.501 | 256/428 | 18/39 | 35/88 | 38/53 | 66/132 | 7.07 | 12.32 |
| extra relevance check | F1, F2, F3 | 354/740 | 0.305 | F1 0.261, F2 0.314, F3 0.326 | 283/428 | 26/39 | 17/88 | 5/53 | 23/132 | 5.24 | 11.02 |
| extra relevance check + evidence check | F1, F2, F3 | 364/740 | 0.327 | F1 0.298, F2 0.351, F3 0.32 | 283/428 | 22/39 | 15/88 | 5/53 | 39/132 | 5.24 | 11.02 |

## Confusion tables (rows = gold, columns = predicted)

### base

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 232 | 50 | 65 | 10 | 67 | 4 |
| reusable | 4 | 29 | 5 | 0 | 0 | 1 |
| adaptable | 18 | 43 | 20 | 1 | 5 | 1 |
| conflict | 1 | 3 | 3 | 41 | 4 | 1 |
| unknown | 27 | 30 | 27 | 12 | 33 | 3 |

### base+ev

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 232 | 19 | 36 | 10 | 127 | 4 |
| reusable | 4 | 24 | 2 | 0 | 8 | 1 |
| adaptable | 18 | 33 | 18 | 1 | 17 | 1 |
| conflict | 1 | 2 | 1 | 41 | 7 | 1 |
| unknown | 27 | 20 | 19 | 12 | 51 | 3 |

### moe

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 256 | 18 | 86 | 2 | 63 | 3 |
| reusable | 4 | 26 | 6 | 0 | 2 | 1 |
| adaptable | 17 | 21 | 39 | 1 | 8 | 2 |
| conflict | 1 | 0 | 3 | 38 | 10 | 1 |
| unknown | 25 | 11 | 35 | 3 | 57 | 1 |

### moe+ev

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 256 | 1 | 52 | 2 | 114 | 3 |
| reusable | 4 | 18 | 6 | 0 | 10 | 1 |
| adaptable | 17 | 15 | 35 | 1 | 18 | 2 |
| conflict | 1 | 0 | 1 | 38 | 12 | 1 |
| unknown | 25 | 4 | 33 | 3 | 66 | 1 |

### rel

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 283 | 44 | 54 | 2 | 42 | 3 |
| reusable | 7 | 26 | 5 | 0 | 0 | 1 |
| adaptable | 26 | 40 | 17 | 1 | 3 | 1 |
| conflict | 42 | 3 | 2 | 5 | 1 | 0 |
| unknown | 50 | 29 | 24 | 4 | 23 | 2 |

### rel+ev

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 283 | 17 | 32 | 2 | 91 | 3 |
| reusable | 7 | 22 | 2 | 0 | 7 | 1 |
| adaptable | 26 | 30 | 15 | 1 | 15 | 1 |
| conflict | 42 | 2 | 1 | 5 | 3 | 0 |
| unknown | 50 | 20 | 17 | 4 | 39 | 2 |

