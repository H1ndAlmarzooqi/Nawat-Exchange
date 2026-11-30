# Fixes 1 and 2 on the training folds (same rows for every setup)

| setup | macro-F1 | per fold | correct | no_bearing F1 | reusable F1 | adaptable F1 | conflict F1 | unknown F1 | step-2 tokens | s/row |
|---|---|---|---|---|---|---|---|---|---|---|
| moe | 0.532 | F1 0.524, F2 0.58, F3 0.496 | 415/734 | 0.702 (256/426 found, 256/303 right) | 0.446 (25/37 found, 25/75 right) | 0.308 (39/88 found, 39/165 right) | 0.784 (38/53 found, 38/44 right) | 0.422 (57/130 found, 57/140 right) | 531.4 | 7.03 |
| moe2 | 0.524 | F1 0.524 | 118/221 | 0.636 (63/116 found, 63/82 right) | 0.473 (13/21 found, 13/34 right) | 0.347 (13/22 found, 13/53 right) | 0.778 (14/19 found, 14/17 right) | 0.385 (15/43 found, 15/35 right) | 513.2 | 7.62 |
| r4 | 0.511 | F1 0.495, F2 0.56, F3 0.474 | 394/734 | 0.669 (236/426 found, 236/280 right) | 0.372 (21/37 found, 21/76 right) | 0.307 (40/88 found, 40/173 right) | 0.788 (39/53 found, 39/46 right) | 0.417 (58/130 found, 58/148 right) | 513.7 | 6.94 |
| r4ex | 0.487 | F1 0.474, F2 0.566, F3 0.421 | 405/734 | 0.675 (240/426 found, 240/285 right) | 0.424 (28/37 found, 28/95 right) | 0.114 (6/88 found, 6/17 right) | 0.78 (39/53 found, 39/47 right) | 0.441 (92/130 found, 92/287 right) | 464.3 | 19.05 |
