# Fair test: Qwen3-4B-4bit on 224 rows from briefs B3, B6, B8 (never trained on)

Training used only briefs B1, B2, B5, B10, B11, B12, B13. Label mix of the fair rows: {'no_bearing': 117, 'reusable': 22, 'unknown': 44, 'conflict': 19, 'adaptable': 22}. Unlike dev100 this is not balanced, so macro-F1 matters more than accuracy.

| setup | accuracy | macro-F1 | old leaky score (dev100) | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | median s/row | step 1 kept related |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D rules + 10 examples + thinking (no training) | 84/224 | 0.355 | 49/100 | 45/117 | 17/22 | 3/22 | 14/19 | 5/44 | 35/63 | 9.8 | - |
| F trained model, one step | 120/224 | 0.193 | 41/100 | 117/117 | 0/22 | 0/22 | 3/19 | 0/44 | 3/63 | 0.91 | - |
| G2 two steps, trained (last round's setup) | 117/224 | 0.157 | 49/100 | 116/117 | 0/22 | 0/22 | 1/19 | 0/44 | 1/63 | 0.43 | 1/107 |
| H0 = G2 with lenient step 1 | 95/224 | 0.248 | - | 54/117 | 0/22 | 0/22 | 3/19 | 38/44 | 3/63 | 5.03 | 91/107 |
| H = H0 + quote search | 88/224 | 0.346 | - | 54/117 | 3/22 | 16/22 | 13/19 | 2/44 | 24/63 | 1.34 | 91/107 |
| I = H's step 1, then D's prompt on searched quotes | 110/224 | 0.401 | - | 71/117 | 14/22 | 0/22 | 14/19 | 11/44 | 30/63 | 5.79 | 91/107 |
| J = D, but H's answer when H says adaptable | 67/224 | 0.318 | - | 28/117 | 7/22 | 16/22 | 14/19 | 2/44 | 37/63 | 12.84 | - |
| I2 = I with sharper adaptable rule + 2 more adaptable examples | 101/224 | 0.41 | - | 62/117 | 15/22 | 4/22 | 14/19 | 6/44 | 32/63 | 6.33 | 91/107 |

Best on the fair rows by macro-F1 (ties: faster): **I2 = I with sharper adaptable rule + 2 more adaptable examples**

- H0 step-1 threshold 0.4073 (picked on 61 validation rows: kept 24/25 related, caught 13/36 no_bearing). On the fair rows: kept 91/107 related, caught 54/117 no_bearing.
- H step-1 threshold 0.4073 (picked on 61 validation rows: kept 24/25 related, caught 13/36 no_bearing). On the fair rows: kept 91/107 related, caught 54/117 no_bearing.
- I step-1 threshold 0.4073 (picked on 61 validation rows: kept 24/25 related, caught 13/36 no_bearing). On the fair rows: kept 91/107 related, caught 54/117 no_bearing.
- I2 step-1 threshold 0.4073 (picked on 61 validation rows: kept 24/25 related, caught 13/36 no_bearing). On the fair rows: kept 91/107 related, caught 54/117 no_bearing.
- Quote search: 8.64 quotes per row become 3.78; the gold quote survives in 49/57 fair rows that cite one (120/125 on training rows).
- Dropped from scoring because they are worked examples in D's prompt: B6-R1-P16-C16.3.

## Training

- label: 816 examples, LoRA rank 8, 250 iterations, best checkpoint iter 100 (val loss 0.076), 31.2 min, peak 6.13 GB.
- label_rag: 816 examples, LoRA rank 8, 250 iterations, best checkpoint iter 150 (val loss 0.0522), 28.1 min, peak 5.7 GB.
- bearing_bal: 656 examples, LoRA rank 8, 250 iterations, best checkpoint iter 250 (val loss 0.0811), 18.0 min, peak 4.91 GB.

## Confusion tables (rows = gold, columns = predicted)

### D rules + 10 examples + thinking (no training)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 45 | 35 | 2 | 6 | 27 | 2 |
| reusable | 3 | 17 | 1 | 0 | 1 | 0 |
| adaptable | 5 | 13 | 3 | 0 | 1 | 0 |
| conflict | 5 | 0 | 0 | 14 | 0 | 0 |
| unknown | 10 | 20 | 3 | 4 | 5 | 2 |

### F trained model, one step

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 117 | 0 | 0 | 0 | 0 | 0 |
| reusable | 22 | 0 | 0 | 0 | 0 | 0 |
| adaptable | 22 | 0 | 0 | 0 | 0 | 0 |
| conflict | 16 | 0 | 0 | 3 | 0 | 0 |
| unknown | 44 | 0 | 0 | 0 | 0 | 0 |

### G2 two steps, trained (last round's setup)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 116 | 0 | 0 | 0 | 1 | 0 |
| reusable | 22 | 0 | 0 | 0 | 0 | 0 |
| adaptable | 22 | 0 | 0 | 0 | 0 | 0 |
| conflict | 18 | 0 | 0 | 1 | 0 | 0 |
| unknown | 44 | 0 | 0 | 0 | 0 | 0 |

### H0 = G2 with lenient step 1

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 54 | 0 | 0 | 0 | 63 | 0 |
| reusable | 4 | 0 | 0 | 0 | 18 | 0 |
| adaptable | 6 | 0 | 0 | 0 | 16 | 0 |
| conflict | 0 | 0 | 0 | 3 | 16 | 0 |
| unknown | 6 | 0 | 0 | 0 | 38 | 0 |

### H = H0 + quote search

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 54 | 0 | 52 | 3 | 8 | 0 |
| reusable | 4 | 3 | 12 | 0 | 3 | 0 |
| adaptable | 6 | 0 | 16 | 0 | 0 | 0 |
| conflict | 0 | 0 | 2 | 13 | 4 | 0 |
| unknown | 6 | 0 | 28 | 8 | 2 | 0 |

### I = H's step 1, then D's prompt on searched quotes

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 71 | 18 | 4 | 2 | 22 | 0 |
| reusable | 6 | 14 | 1 | 1 | 0 | 0 |
| adaptable | 12 | 10 | 0 | 0 | 0 | 0 |
| conflict | 2 | 2 | 1 | 14 | 0 | 0 |
| unknown | 13 | 16 | 2 | 2 | 11 | 0 |

### J = D, but H's answer when H says adaptable

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 28 | 15 | 52 | 6 | 14 | 2 |
| reusable | 3 | 7 | 12 | 0 | 0 | 0 |
| adaptable | 3 | 2 | 16 | 0 | 1 | 0 |
| conflict | 3 | 0 | 2 | 14 | 0 | 0 |
| unknown | 4 | 5 | 28 | 4 | 2 | 1 |

### I2 = I with sharper adaptable rule + 2 more adaptable examples

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 62 | 15 | 21 | 3 | 16 | 0 |
| reusable | 4 | 15 | 3 | 0 | 0 | 0 |
| adaptable | 7 | 11 | 4 | 0 | 0 | 0 |
| conflict | 0 | 1 | 2 | 14 | 1 | 1 |
| unknown | 7 | 15 | 13 | 2 | 6 | 1 |

