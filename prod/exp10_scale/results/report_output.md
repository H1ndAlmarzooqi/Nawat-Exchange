
### Time per check

| run | setup | max workers | at once | done / failed | p50 s | p95 s | wait p50 s | step 2 p50 s | checks/min | rows gpu/mac/failed | failed: transport / model | valid GPU timing? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A_load10 0 | 1 card, both models | 4 | 10 | 10 / 0 | 101.0 | 140.9 | 56.0 | 35.4 | 4.1 | 991 / 9 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| A_load20 0 | 1 card, both models | 4 | 20 | 20 / 0 | 132.1 | 245.7 | 86.0 | 39.5 | 2.0 | 1891 / 109 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| A_load5 0 | 1 card, both models | 4 | 5 | 5 / 0 | 52.8 | 70.3 | 1.6 | 42.2 | 4.1 | 497 / 3 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| A_single 0 | 1 card, both models | 4 | 1 | 1 / 0 | 58.0 | 58.0 | 0.2 | 47.1 | 1.0 | 98 / 2 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| A_single 1 | 1 card, both models | 4 | 1 | 1 / 0 | 29.6 | 29.6 | 0.5 | 28.5 | 2.0 | 99 / 1 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| A_single 2 | 1 card, both models | 4 | 1 | 1 / 0 | 28.3 | 28.3 | 0.2 | 27.5 | 2.0 | 99 / 1 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| B_load20 0 | 1 model per card | 8 | 20 | 20 / 0 | 95.5 | 1530.0 | 51.1 | 49.3 | 0.8 | 1681 / 319 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| B_load40 0 | 1 model per card | 8 | 40 | 5 / 0 | 65.7 | 84.5 | 1.2 | 38.1 | 26.1 | 498 / 2 / 0 | 0 / 0 | partial (stopped, rest cancelled) |
| B_single 0 | 1 model per card | 8 | 1 | 1 / 0 | 43.1 | 43.1 | 0.0 | 30.0 | 1.3 | 99 / 1 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| B_single 1 | 1 model per card | 8 | 1 | 1 / 0 | 28.5 | 28.5 | 0.2 | 27.8 | 2.0 | 99 / 1 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| B_single 2 | 1 model per card | 8 | 1 | 1 / 0 | 28.4 | 28.4 | 0.2 | 27.5 | 2.0 | 99 / 1 / 0 | 0 / 0 | mixed GPU + Mac (auto mode) |
| C4_load20 0 | step 2 split over 2 cards (TP=2) | 4 | 20 | 20 / 0 | 144.7 | 230.3 | 99.6 | 39.6 | 5.2 | 1986 / 0 / 14 | 0 / 14 | yes |
| C4_load40 0 | step 2 split over 2 cards (TP=2) | 4 | 40 | 40 / 0 | 163.9 | 376.5 | 116.3 | 38.5 | 6.3 | 3131 / 0 / 869 | 846 / 23 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |
| C8_load10 0 | step 2 split over 2 cards (TP=2) | 8 | 10 | 10 / 0 | 66.4 | 83.0 | 1.0 | 56.6 | 7.1 | 836 / 0 / 164 | 160 / 4 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |
| C8_load20 0 | step 2 split over 2 cards (TP=2) | 8 | 20 | 20 / 0 | 105.6 | 152.3 | 40.7 | 56.8 | 7.7 | 1834 / 0 / 166 | 152 / 14 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |
| C8_load5 0 | step 2 split over 2 cards (TP=2) | 8 | 5 | 5 / 0 | 13.5 | 13.5 | 2.1 | 3.5 | 21.1 | 243 / 0 / 257 | 257 / 0 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |
| C8_single 0 | step 2 split over 2 cards (TP=2) | 8 | 1 | 1 / 0 | 23.3 | 23.3 | 0.1 | 21.3 | 2.5 | 100 / 0 / 0 | 0 / 0 | yes |
| C8_single 1 | step 2 split over 2 cards (TP=2) | 8 | 1 | 1 / 0 | 21.9 | 21.9 | 0.1 | 20.6 | 2.7 | 100 / 0 / 0 | 0 / 0 | yes |
| C8_single 2 | step 2 split over 2 cards (TP=2) | 8 | 1 | 1 / 0 | 24.7 | 24.7 | 0.2 | 23.2 | 2.3 | 99 / 0 / 1 | 0 / 1 | yes |
| D_single 0 | TP=2 + speculative decoding | 8 | 1 | 1 / 0 | 39.2 | 39.2 | 0.4 | 28.6 | 1.5 | 100 / 0 / 0 | 0 / 0 | yes |
| D_single 1 | TP=2 + speculative decoding | 8 | 1 | 1 / 0 | 28.2 | 28.2 | 0.2 | 26.7 | 2.1 | 100 / 0 / 0 | 0 / 0 | yes |
| D_single 2 | TP=2 + speculative decoding | 8 | 1 | 1 / 0 | 30.3 | 30.3 | 0.4 | 22.6 | 2.0 | 100 / 0 / 0 | 0 / 0 | yes |
| E8_load20 0 | TP=2, NodePort access (rerun) | 8 | 20 | 20 / 0 | 28.6 | 31.7 | 22.6 | 0.0 | 36.4 | 401 / 0 / 1599 | 1599 / 0 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |
| E8_load40 0 | TP=2, NodePort access (rerun) | 8 | 40 | 40 / 0 | 29.9 | 126.7 | 22.8 | 2.4 | 18.1 | 1308 / 0 / 2692 | 2685 / 7 | NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing |

### Where step 2's time goes (vLLM counters)

| run | step-2 requests | tokens written per row | prefix-cache hits | prefill s | decode s | decode share | spec. acceptance |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A_load10 | 484 | 538.0 | 0.996 | 37.1 | 9299.4 | 0.996 | None |
| A_load20 | 922 | 534.6 | 0.995 | 62.1 | 15109.1 | 0.996 | None |
| A_load5 | 244 | 560.5 | 0.994 | 15.8 | 4996.6 | 0.997 | None |
| A_single | 146 | 551.0 | 0.978 | 15.5 | 1586.7 | 0.99 | None |
| B_load20 | 778 | 534.7 | 0.997 | 70.2 | 14239.2 | 0.995 | None |
| B_single | 137 | 565.9 | 0.977 | 14.2 | 1450.0 | 0.99 | None |
| C4_load20 | 992 | 557.0 | 0.994 | 92.5 | 20977.9 | 0.996 | None |
| C4_load40 | 1492 | 566.9 | 0.997 | 97.3 | 30184.8 | 0.997 | None |
| C8_single | 145 | 550.4 | 0.997 | 7.1 | 1584.3 | 0.996 | None |
| D_single | 149 | 548.8 | 0.977 | 25.7 | 2085.1 | 0.988 | 0.288 |

### Same answers between setups? (B13 alone, 3 runs each)

| compared | pairs | same final label (rows both answered) |
| --- | --- | --- |
| A_single vs A_single | 3 | 82% to 86% (mean 84%) |
| A_single vs B_single | 9 | 75% to 80% (mean 79%) |
| A_single vs C8_single | 9 | 77% to 82% (mean 79%) |
| A_single vs D_single | 9 | 73% to 82% (mean 78%) |
| B_single vs B_single | 3 | 84% to 86% (mean 85%) |
| B_single vs C8_single | 9 | 75% to 84% (mean 79%) |
| B_single vs D_single | 9 | 74% to 86% (mean 79%) |
| C8_single vs C8_single | 3 | 77% to 81% (mean 79%) |
| C8_single vs D_single | 9 | 74% to 84% (mean 78%) |
| D_single vs D_single | 3 | 77% to 85% (mean 80%) |

### Mac overflow

| run | checks | sent to the Mac | their total s | GPU checks' p50 s |
| --- | --- | --- | --- | --- |
| B_load20 | 20 | 1 | 1175 | 90 |
