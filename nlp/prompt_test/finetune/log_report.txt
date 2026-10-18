# Two-step labelling and LoRA fine-tuning: Qwen3-4B-4bit on dev100

Greedy decoding, thinking off for E/F/G. D is last run's best setup, kept as the reference.

| setup | accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row | step-1 bearing acc. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D rules_v2 + 10 examples + thinking (reference) | 49/100 | 0.438 | 9/20 | 17/20 | 1/20 | 16/20 | 6/20 | 33/60 | 0 | 8.85 | - |
| E two-step, prompt only | 35/100 | 0.273 | 16/20 | 11/20 | 8/20 | 0/20 | 0/20 | 14/60 | 0 | 0.37 | 49/100 |
| F LoRA, single step | 41/100 | 0.352 | 19/20 | 5/20 | 0/20 | 15/20 | 2/20 | 16/60 | 0 | 0.82 | - |
| G two-step, LoRA both steps | 20/100 | 0.067 | 20/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/60 | 0 | 0.38 | 20/100 |
| G2 = G with balanced yes/no training for step 1 | 49/100 | 0.441 | 19/20 | 4/20 | 1/20 | 14/20 | 11/20 | 16/60 | 0 | 0.43 | 64/100 |

Best on dev by macro-F1 (ties: faster): **G2 = G with balanced yes/no training for step 1**

- E step 1: bearing accuracy 49/100; caught 33/80 relevant rows and 16/20 no_bearing rows; 0 unreadable answers (sent to step 2); step 2 needed the 4-label fallback on 0 rows.
- G step 1: bearing accuracy 20/100; caught 0/80 relevant rows and 20/20 no_bearing rows; 0 unreadable answers (sent to step 2); step 2 needed the 4-label fallback on 0 rows.
- G2 step 1: bearing accuracy 64/100; caught 45/80 relevant rows and 19/20 no_bearing rows; 0 unreadable answers (sent to step 2); step 2 needed the 4-label fallback on 24 rows.

## Fine-tuning settings

- Validation for early stopping: brief B6 held out of train.json (57 rows); training on the other 9 briefs (595 rows).
- Label adapter (F, G step 2): rare labels repeated {'no_bearing': 1, 'reusable': 11, 'adaptable': 3, 'conflict': 6, 'unknown': 2} -> 1162 examples, mix {'unknown': 212, 'no_bearing': 373, 'adaptable': 204, 'conflict': 186, 'reusable': 187}.
- Bearing adapter (G step 1): {'no': 373, 'yes': 222}, no oversampling. It collapsed to answering "no" on every row; its validation loss looked fine because it is averaged over the fixed reply-format tokens too.
- Balanced bearing adapter (G2 step 1): {'no': 373, 'yes': 444} ("yes" rows repeated twice).

- label: LoRA rank 8 (scale 20.0), last 16 layers, batch 4, lr 0.0001, 400 iterations, loss on answer only; best checkpoint at iter 150 (val loss 0.1112); train time 48.4 min; peak memory 6.13 GB. Val loss by iter: {'1': 3.7324, '50': 0.1654, '100': 0.1186, '150': 0.1112, '200': 0.1118, '250': 0.1358, '300': 0.1211, '350': 0.152, '400': 0.1423}
- bearing: LoRA rank 8 (scale 20.0), last 16 layers, batch 4, lr 0.0001, 300 iterations, loss on answer only; best checkpoint at iter 150 (val loss 0.0806); train time 18.8 min; peak memory 4.91 GB. Val loss by iter: {'1': 8.0082, '50': 0.085, '100': 0.0842, '150': 0.0806, '200': 0.0947, '250': 0.0813, '300': 0.0887}
- bearing_bal: LoRA rank 8 (scale 20.0), last 16 layers, batch 4, lr 0.0001, 300 iterations, loss on answer only; best checkpoint at iter 200 (val loss 0.0716); train time 18.8 min; peak memory 4.91 GB. Val loss by iter: {'1': 8.0082, '50': 0.0899, '100': 0.1157, '150': 0.1073, '200': 0.0716, '250': 0.0838, '300': 0.0746}

## Confusion tables on dev100 (rows = gold, columns = predicted)

### D rules_v2 + 10 examples + thinking (reference)

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 9 | 5 | 0 | 1 | 5 | 0 |
| reusable | 2 | 17 | 1 | 0 | 0 | 0 |
| adaptable | 4 | 12 | 1 | 3 | 0 | 0 |
| conflict | 2 | 2 | 0 | 16 | 0 | 0 |
| unknown | 6 | 4 | 0 | 4 | 6 | 0 |

### E two-step, prompt only

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 16 | 2 | 2 | 0 | 0 | 0 |
| reusable | 7 | 11 | 2 | 0 | 0 | 0 |
| adaptable | 8 | 4 | 8 | 0 | 0 | 0 |
| conflict | 17 | 3 | 0 | 0 | 0 | 0 |
| unknown | 15 | 1 | 4 | 0 | 0 | 0 |

### F LoRA, single step

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 19 | 0 | 0 | 1 | 0 | 0 |
| reusable | 11 | 5 | 0 | 0 | 4 | 0 |
| adaptable | 20 | 0 | 0 | 0 | 0 | 0 |
| conflict | 5 | 0 | 0 | 15 | 0 | 0 |
| unknown | 16 | 0 | 0 | 2 | 2 | 0 |

### G two-step, LoRA both steps

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 20 | 0 | 0 | 0 | 0 | 0 |
| reusable | 20 | 0 | 0 | 0 | 0 | 0 |
| adaptable | 20 | 0 | 0 | 0 | 0 | 0 |
| conflict | 20 | 0 | 0 | 0 | 0 | 0 |
| unknown | 20 | 0 | 0 | 0 | 0 | 0 |

### G2 = G with balanced yes/no training for step 1

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 19 | 0 | 0 | 0 | 1 | 0 |
| reusable | 10 | 4 | 1 | 0 | 5 | 0 |
| adaptable | 14 | 0 | 1 | 1 | 4 | 0 |
| conflict | 4 | 0 | 0 | 14 | 2 | 0 |
| unknown | 7 | 0 | 0 | 2 | 11 | 0 |

