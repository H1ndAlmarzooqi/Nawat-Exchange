# Experiment 3: v2 on one A100 80 GB (gpu-02), vLLM 0.13.0

## Time per assessment (brief B13, 100 rows)

| stage | setting | runs | assessments at once | per assessment p50 (s) | p95 (s) | max (s) | step 1 (s) | step 2 (s) | slowest step-2 row (s) | step-2 rows | generated tokens | tokens/s (all rows) | max-token hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | one row at a time, no prefix caching | not run | | | | | | | | | | | |
| 1 | rows together, no prefix caching | not run | | | | | | | | | | | |
| 2 | rows together + prefix caching | not run | | | | | | | | | | | |
| load | 5 assessments at once | rep 1 | 5 | 39.08 | 39.96 | 39.96 | 6.8 | 31.4 | 34.4 | 52 | 131872 | 3300 | 3 |
| load | 20 assessments at once | rep 1 | 20 | 230.435 | 238.09 | 239.26 | 140.2 | 78.8 | 92.5 | 48 | 541076 | 2261 | 12 |
| C | batch-invariant mode, one row at a time | rep 1 | 1 | 195.26 | 195.26 | 195.26 | 5.5 | 189.8 | 9.5 | 50 | 27122 | 139 | 0 |
| C | batch-invariant mode, rows together | rep 1 | 1 | 23.29 | 23.29 | 23.29 | 2.4 | 20.9 | 20.9 | 50 | 29111 | 1250 | 1 |
| C | batch-invariant mode, rows together | rep 2 | 1 | 14.49 | 14.49 | 14.49 | 0.4 | 14.1 | 14.1 | 50 | 25145 | 1735 | 0 |

Mac reference (Experiment 1, v2 one row at a time): 490 s per assessment.

## Prefix cache and GPU memory

- load5 rep 1: step-2 prefix-cache hit rate 100% (830656/833756 tokens); GPU memory 56543 MiB, 81920 MiB
- load20 rep 1: step-2 prefix-cache hit rate 100% (3236656/3245493 tokens); GPU memory 56543 MiB, 81920 MiB
- gate_g rep 1: step-2 prefix-cache hit rate 94% (225840/239354 tokens); GPU memory 56543 MiB, 81920 MiB

Cold start (server launch to ready, seconds): step1_B 55; step2_B 60; step1_C 65; step2_C 106

## Step-1 cutoff re-picked on the GPU (61 validation rows, same rule as the Mac: keep at least 90% of related rows)

- GPU cutoff 0.5 (Mac cutoff 0.4073).
- With the GPU cutoff: related rows kept 23/25, no-bearing rows caught 15/36.
- With the Mac cutoff on GPU scores: related kept 25/25, no-bearing caught 2/36.
- Mac, for reference (fair round): related kept 24/25, no-bearing caught 13/36.

## Same answers?

| comparison | step-1 decisions same | final labels same | mean P(yes) difference | largest |
|---|---|---|---|---|
| B13, batch-invariant: together rep 1 vs one at a time | 100/100 | 83/100 | 0.001 | 0.031 |
| B13, batch-invariant: together rep 2 vs one at a time | 98/100 | 87/100 | 0.002 | 0.031 |
| G1/G2, GPU rows together vs Mac one at a time | 97/115 | 77/115 | 0.08 | 0.124 |

## Release-gate check 3 (hardware equivalence) on G1/G2, 115 rows

| run | macro-F1 | accuracy | conflicts caught | recall per label |
|---|---|---|---|---|
| Mac, v2 one at a time (final comparison) | 0.526 | 71/115 | 6/7 | no_bearing 47/65, reusable 6/13, adaptable 2/9, conflict 6/7, unknown 10/21 |
| GPU, v2 rows together | 0.487 | 70/115 | 6/7 | no_bearing 45/65, reusable 2/13, adaptable 2/9, conflict 6/7, unknown 15/21 |

Conflict part: PASS (6 vs 6 caught).

Rule (Section J.3, check 3): macro-F1 no more than 0.02 below the Mac and at most 1 fewer conflict caught. Macro-F1 part: FAIL (0.487 vs 0.526). Conflict part: compare the two conflict cells above.
