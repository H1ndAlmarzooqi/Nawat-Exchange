# Experiment 10 raw results (gpu-01, 2026-11-15/16)

`python3 prod/exp10_scale/report.py` reads only the files in this folder (not the subfolders); its output is in
`report_output.md`. `row_failures.csv` (failed rows per assessment and reason, from row_result) lets it split
transport failures (no model server answered: SSH tunnel / kubectl port-forward) from model failures (1,500-token limit).

| phase | when (UTC) | backend | what actually ran (serverinfo_*.txt) | log |
| --- | --- | --- | --- | --- |
| A | 11-15 22:27-22:50 | auto (GPU + Mac fallback) | clean GPUs 0 1, both models on one card (ONE_CARD=1); step 2 KV 49,008 tokens, step 1 34,336 | run_AB.log |
| B | 11-15 22:50-23:25 | auto | clean GPUs 0 1, one model per card; KV 177,776 and 178,096 tokens. B_load40 stopped early (35/40 cancelled) | run_AB.log |
| C | 11-16 16:17-16:41 | gpu only | clean GPUs 0 1, step 2 tensor-parallel over both (TP_UTIL=0.55, not the manifest's 0.60, see c_tp_oom_20261116), step 1 on card 0 (0.30); step 2 KV 269,216 tokens, step 1 20,000; batch-invariant on. C12 not run | run_C.log |
| D | 11-16 16:41-16:51 | gpu only | as C + n-gram speculative decoding (4 tokens); step 2 KV 262,880, step 1 20,000. Alone x3 only (D_load20 skipped) | run_D.log |
| E | 11-16 18:15-18:25 | gpu only, ACCESS=nodeport, SSH tunnel with ServerAlive + restart (00331a2) | clean GPUs 0 1, TP=2 (TP_UTIL 0.55); step 2 KV 269,216 tokens, step 1 20,000. INVALID: the Mac's SSH tunnel still dropped under load; restarted twice (18:22:56, 18:23:29); E8_load20 1,599/2,000 rows and E8_load40 2,692/4,000 rows failed, nearly all ConnectError | run_E.log |

Auto-mode evidence (A, B): `worker_auto_AB.txt` ("gpu down, trying again" and "overflow:" lines), `assessments_auto.csv`
(backend and servers per check; 31, 54, 61 are auto checks that ran fully on the Mac after a failed GPU health check,
56 went to the Mac through the overflow worker).

Concurrent C runs with transport failures (C4_load40, C8_load5/10/20) are marked in the report as limited by the
kubectl port-forward: it dies on one broken connection ("write: broken pipe", "lost connection to pod"); run.sh restarts
it every 5 s, but rows sent in the gap fail and skip step 2, so those times are not valid GPU timings.

Subfolders (not read by report.py):
- `cd_vpn_drop_20261116/`: first C/D try, 11-15 23:26 to 11-16 04:12; the VPN dropped, nothing measured.
- `c_tp_oom_20261116/`: C tries 1-2 (11-16 15:03-15:58); vLLM out of memory on card 0 with TP_UTIL 0.60 (`oom.txt`).
- `e_tunnel_drop_20261116/`: E try 2 (11-16 18:00-18:09, ACCESS=nodeport): servers up (step 2 KV 269,216, step 1 20,000), but the Mac's SSH tunnel died early in E8_load20 (1,631/2,000 rows failed) and was gone for E8_load40 (4,000/4,000); NodePort answered from the login node. Invalid.
- `e_early_check_20261116/`: E try 1 (17:55-17:57); start.sh's early NodePort check failed before vLLM listened, no load ran.
- `c_try3_pf_died_20261116/`: C try 3 (15:59-16:16); port-forward died at 16:13, later loads invalid (`README.txt`).
