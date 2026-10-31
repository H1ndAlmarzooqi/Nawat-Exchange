# Experiment 3: v2 on one A100 80 GB (gpu-02), vLLM 0.32.0

## Time per assessment (brief B13, 100 rows)

| stage | setting | runs | assessments at once | per assessment p50 (s) | p95 (s) | max (s) | step 1 (s) | step 2 (s) | slowest step-2 row (s) | step-2 rows | generated tokens | tokens/s (all rows) | max-token hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | one row at a time, no prefix caching | rep 1 | 1 | 312.88 | 312.88 | 312.88 | 7.4 | 305.4 | 10.1 | 84 | 44201 | 141 | 1 |
| 1 | rows together, no prefix caching | rep 1 | 1 | 74.33 | 74.33 | 74.33 | 4.7 | 69.7 | 69.5 | 86 | 46310 | 623 | 0 |
| 1 | rows together, no prefix caching | rep 2 | 1 | 65.03 | 65.03 | 65.03 | 0.4 | 64.7 | 64.5 | 86 | 45477 | 699 | 0 |
| 1 | rows together, no prefix caching | rep 3 | 1 | 67.23 | 67.23 | 67.23 | 0.4 | 66.8 | 66.7 | 86 | 44399 | 660 | 1 |
| 2 | rows together + prefix caching | rep 1 | 1 | 24.7 | 24.7 | 24.7 | 0.3 | 24.4 | 24.2 | 87 | 49188 | 1991 | 2 |
| 2 | rows together + prefix caching | rep 2 | 1 | 23.4 | 23.4 | 23.4 | 0.4 | 23.0 | 22.8 | 87 | 47939 | 2049 | 1 |
| 2 | rows together + prefix caching | rep 3 | 1 | 24.04 | 24.04 | 24.04 | 0.4 | 23.7 | 23.5 | 86 | 50519 | 2101 | 1 |
| load | 5 assessments at once | rep 1 | 5 | 57.21 | 62.3 | 62.3 | 6.1 | 52.4 | 55.1 | 85 | 231384 | 3714 | 7 |
| load | 20 assessments at once | not run | | | | | | | | | | | |
| C | batch-invariant mode, one row at a time | not run | | | | | | | | | | | |
| C | batch-invariant mode, rows together | not run | | | | | | | | | | | |

Mac reference (Experiment 1, v2 one row at a time): 490 s per assessment.

## Prefix cache and GPU memory

- s2_batch_cache rep 1: step-2 prefix-cache hit rate 95% (273984/288397 tokens); GPU memory 56547 MiB, 81920 MiB
- s2_batch_cache rep 2: step-2 prefix-cache hit rate 100% (287552/288421 tokens); GPU memory 56547 MiB, 81920 MiB
- s2_batch_cache rep 3: step-2 prefix-cache hit rate 100% (284368/285114 tokens); GPU memory 56547 MiB, 81920 MiB
- load5 rep 1: step-2 prefix-cache hit rate 100% (1411056/1415458 tokens); GPU memory 56547 MiB, 81920 MiB
- gate_g rep 1: step-2 prefix-cache hit rate 96% (359776/375182 tokens); GPU memory 56547 MiB, 81920 MiB

Cold start (server launch to ready, seconds): step1_A 95; step2_A 125; step2_B 60

## Same answers?

| comparison | step-1 decisions same | final labels same | mean P(yes) difference | largest |
|---|---|---|---|---|
| B13, GPU one at a time vs Mac one at a time | 65/100 | 59/100 | 0.088 | 0.124 |
| B13, GPU s1_batch_nocache rep 1 vs GPU one at a time | 96/100 | 66/100 | 0.01 | 0.031 |
| B13, GPU s1_batch_nocache rep 2 vs GPU one at a time | 96/100 | 72/100 | 0.01 | 0.031 |
| B13, GPU s1_batch_nocache rep 3 vs GPU one at a time | 96/100 | 70/100 | 0.01 | 0.031 |
| B13, GPU s2_batch_cache rep 1 vs GPU one at a time | 97/100 | 67/100 | 0.01 | 0.031 |
| B13, GPU s2_batch_cache rep 2 vs GPU one at a time | 95/100 | 65/100 | 0.01 | 0.031 |
| B13, GPU s2_batch_cache rep 3 vs GPU one at a time | 96/100 | 66/100 | 0.01 | 0.031 |
| G1/G2, GPU rows together vs Mac one at a time | 86/115 | 64/115 | 0.081 | 0.155 |

## Release-gate check 3 (hardware equivalence) on G1/G2, 115 rows

| run | macro-F1 | accuracy | conflicts caught | recall per label |
|---|---|---|---|---|
| Mac, v2 one at a time (final comparison) | 0.526 | 71/115 | 6/7 | no_bearing 47/65, reusable 6/13, adaptable 2/9, conflict 6/7, unknown 10/21 |
| GPU, v2 rows together | 0.427 | 52/115 | 6/7 | no_bearing 25/65, reusable 6/13, adaptable 1/9, conflict 6/7, unknown 14/21 |

Rule (Section J.3, check 3): macro-F1 no more than 0.02 below the Mac and at most 1 fewer conflict caught. Macro-F1 part: FAIL (0.427 vs 0.526). Conflict part: compare the two conflict cells above.
