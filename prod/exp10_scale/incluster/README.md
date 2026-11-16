# Phase I: the TP=2 load test inside the cluster

Every concurrent run from the Mac lost rows on the way to the pod (the kubectl port-forward in phase C, the Mac's SSH
tunnel to a NodePort in phase E). Here the load test runs in the serve pod itself, next to vLLM.

- `replay_load.py`: N checks of B13 (`b13_rows.json`: the same 100 rows and 5 systems the app builds, made with
  `nawat.snapshot`) queued at once, run by W worker processes. Each worker runs a check like the app's worker
  (`run_job`): step 1 for all rows (pool of 128), then step 2 for the kept rows, with the app's own
  `backends.run_step1/run_step2/check`, prompts and tokenizers. Left out: API, PostgreSQL saves, leases. The
  `4x20` run is a check against the app's valid phase C run (4 workers, 20 at once, p95 230 s).
- `run_incluster.sh` (on the Mac, VPN on): starts `serve_tp.yaml` (TP_UTIL 0.55), copies the bundle, and starts a
  driver on the login node that runs `1x1 4x20 8x20 8x40`, copies the results to `~/inc/results` and returns
  the GPUs itself. Results land in `results/incluster/`.
