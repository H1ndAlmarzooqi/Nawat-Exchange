# Final test: locked setup I2 on test_heldout (163 rows, briefs B4, B7, B9), run once on 2026-10-22

Setup: trained step-1 filter (threshold from fair rows) -> rules_v3 + 12 examples + thinking on searched quotes. Nothing tuned on these rows.

| setup | accuracy | macro-F1 | no_bearing | reusable | adaptable | conflict | unknown | evidence match | median s/row |
|---|---|---|---|---|---|---|---|---|---|
| I2 (final) | 77/163 | 0.472 | 35/78 | 25/29 | 7/16 | 6/6 | 4/34 | 28/51 | 7.06 |
| D old prompt (run on these rows in an earlier round) | 71/163 | 0.413 | 31/78 | 26/29 | 3/16 | 5/6 | 6/34 | 23/51 | 8.96 |

Step 1: 83/85 related kept, 23/78 no_bearing caught. Only 6 conflict rows, so conflict recall is unreliable.

Confusion (rows = gold):

| gold \ predicted | no_bearing | reusable | adaptable | conflict | unknown | UNPARSEABLE |
|---|---|---|---|---|---|---|
| no_bearing | 35 | 18 | 19 | 0 | 6 | 0 |
| reusable | 1 | 25 | 2 | 1 | 0 | 0 |
| adaptable | 2 | 6 | 7 | 1 | 0 | 0 |
| conflict | 0 | 0 | 0 | 6 | 0 | 0 |
| unknown | 4 | 18 | 7 | 1 | 4 | 0 |
