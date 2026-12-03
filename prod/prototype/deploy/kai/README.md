# Serving Nawat v2 on gpu-01 (KAI scheduler)

Runs the two vLLM servers of Experiment 3 run 3 (step 1 = Qwen3-4B + step-1 LoRA, also v1, port 18431; step 2 = Qwen3-30B-A3B-GPTQ-Int4, port 18432; batch-invariant, FLASH_ATTN, max-model-len 8192) as KAI-scheduled pods under Hind's own account (queue `hind-almarzooqi`, borrowed GPUs via priorityClass `train`). No root, no hostNetwork/hostPath/privileged, nothing on a GPU outside a KAI pod.

| File | What |
| --- | --- |
| `serve_kai.sh` | Runs inside the pod: CUDA forward-compat for driver 535, starts the server(s); `WHICH=1`, `2`, `both`, `pick` or `tp`. Models from `STEP1_MODEL` / `STEP1_ADAPTER` / `STEP2_MODEL` (defaults: v2), so a new model needs no script change. `PREFIX_CACHE=0` turns prefix caching off (Experiment 11 ablation only). Logs to `/work/serve/logs`. |
| `serve_2gpu.yaml` | **Use this.** One Job holding 2 GPUs; uses only cards with < 2 GB in use (one server per clean card, or both on one card at 0.55/0.35). |
| `serve_tp.yaml` | Step 2 split over 2 cards (tensor parallelism, 0.60 each), step 1 on the first card (0.30); falls back to `pick` unless both cards are clean. Experiment 10. |
| `serve.yaml` | Two Jobs, one GPU each (0.85). |
| `serve_1gpu.yaml` | One Job, both servers on one GPU (0.55/0.35). |
| `start.sh` / `stop.sh` | Run on the Mac: start (key secret, apply, wait, port-forward) / stop (delete Jobs, secret, logs, port-forwards). |

Order: once, the PVC `work` and `files` pod from the fine-tuning setup must hold `/work/venv_vllm` (vLLM 0.13.0), `/work/hf` (both models) and `/work/serve/step1-adapter`. Then `./start.sh` → wait ~5 min → Mac tunnel and `NAWAT_BACKEND=auto` (printed by start.sh) → measure → `./stop.sh`. The API key lives only in `~/.nawat/gpu_key` on the Mac and in the run-time secret `nawat-serve-key`.

Note (9 Nov 2026): one gpu-01 A100 had ~34 GB in use outside the scheduler, so single-GPU Jobs placed there failed at startup; that is why `serve_2gpu.yaml` checks free memory first.

`./start.sh serve_tp.yaml` starts the tensor-parallel setup; `EXTRA_ENV="STEP2_MODEL=... BATCH_INVARIANT=0" ./start.sh <manifest>` adds Job env settings without editing the manifest.
