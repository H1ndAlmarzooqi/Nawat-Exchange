# Final comparison (run once): today's setup vs challenger

N = locked new test set (N1-N3, 175 rows, AI labels). G = Production release-check set (G1, G2, 115 rows). H = NLP held-out briefs B4, B7, B9 (163 rows; base = the 22 Oct run, tokens not recorded). Same step-1 filter for both. Seconds include step 1, rows run one at a time on the Mac.

| set | setup | accuracy | macro-F1 | no_bearing | reusable | adaptable | conflict | unknown | evidence match | mean tokens (step 2) | seconds per brief |
|---|---|---|---|---|---|---|---|---|---|---|---|
| N | today's setup (I2, Qwen3-4B step 2) | 119/175 | 0.554 | 85/113 | 11/18 | 5/11 | 4/6 | 14/27 | 14/35 | 460 | N1 394, N2 282, N3 250 |
| N | challenger (Qwen3-30B-A3B step 2) | 120/175 | 0.572 | 86/113 | 7/18 | 9/11 | 4/6 | 14/27 | 15/35 | 587 | N1 437, N2 387, N3 266 |
| G | today's setup (I2, Qwen3-4B step 2) | 58/115 | 0.383 | 41/65 | 7/13 | 0/9 | 6/7 | 4/21 | 12/29 | 539 | G1 365, G2 403 |
| G | challenger (Qwen3-30B-A3B step 2) | 71/115 | 0.526 | 47/65 | 6/13 | 2/9 | 6/7 | 10/21 | 15/29 | 514 | G1 358, G2 407 |
| H | today's setup (I2, Qwen3-4B step 2) | 77/163 | 0.472 | 35/78 | 25/29 | 7/16 | 6/6 | 4/34 | 28/51 | 0 | B4 300, B7 448, B9 373 |
| H | challenger (Qwen3-30B-A3B step 2) | 87/163 | 0.571 | 36/78 | 20/29 | 10/16 | 5/6 | 16/34 | 28/51 | 556 | B4 364, B7 544, B9 440 |

## Confusion tables (rows = gold, columns = predicted)

### base_N

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 85 | 7 | 14 | 0 | 7 | 0 |
| reusable | 3 | 11 | 3 | 0 | 1 | 0 |
| adaptable | 1 | 5 | 5 | 0 | 0 | 0 |
| conflict | 2 | 0 | 0 | 4 | 0 | 0 |
| unknown | 1 | 5 | 3 | 3 | 14 | 1 |

### moe_N

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 86 | 3 | 12 | 0 | 12 | 0 |
| reusable | 3 | 7 | 3 | 0 | 3 | 2 |
| adaptable | 1 | 1 | 9 | 0 | 0 | 0 |
| conflict | 0 | 0 | 0 | 4 | 2 | 0 |
| unknown | 4 | 0 | 5 | 3 | 14 | 1 |

### base_G

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 41 | 3 | 10 | 5 | 6 | 0 |
| reusable | 3 | 7 | 2 | 0 | 1 | 0 |
| adaptable | 4 | 3 | 0 | 2 | 0 | 0 |
| conflict | 1 | 0 | 0 | 6 | 0 | 0 |
| unknown | 6 | 6 | 3 | 2 | 4 | 0 |

### moe_G

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 47 | 3 | 5 | 2 | 6 | 2 |
| reusable | 4 | 6 | 2 | 0 | 1 | 0 |
| adaptable | 3 | 2 | 2 | 1 | 1 | 0 |
| conflict | 0 | 0 | 1 | 6 | 0 | 0 |
| unknown | 5 | 1 | 4 | 1 | 10 | 0 |

### base_H

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 35 | 18 | 19 | 0 | 6 | 0 |
| reusable | 1 | 25 | 2 | 1 | 0 | 0 |
| adaptable | 2 | 6 | 7 | 1 | 0 | 0 |
| conflict | 0 | 0 | 0 | 6 | 0 | 0 |
| unknown | 4 | 18 | 7 | 1 | 4 | 0 |

### moe_H

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 36 | 10 | 18 | 0 | 13 | 1 |
| reusable | 2 | 20 | 4 | 1 | 1 | 1 |
| adaptable | 1 | 3 | 10 | 0 | 1 | 1 |
| conflict | 0 | 0 | 0 | 5 | 1 | 0 |
| unknown | 2 | 6 | 10 | 0 | 16 | 0 |

