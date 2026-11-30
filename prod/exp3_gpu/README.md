# Experiment 3: v2 on one university GPU

Question: does v2 (step 1 Qwen3-4B with the step-1 adapter, step 2 Qwen3-30B-A3B) give the same quality on the GPU as on the Mac, and how fast is one assessment?

Setup: one A100-SXM4 80 GB (GPU 7 of gpu-02, 8 GPUs, driver supports CUDA 12.6), vLLM 0.13.0 with torch 2.9.0+cu128 in a Python 3.12 venv. Two vLLM servers share the GPU: step 1 at 20% of its memory (about 16 GB, BF16 base model plus the adapter converted from MLX to PEFT) and step 2 at 45% (about 36 GB, `Qwen/Qwen3-30B-A3B-GPTQ-Int4`). About 56.5 GB was in use in total, leaving the rest for other users. The cluster has no working scheduler, so `run.sh` first checks that the GPU and its ports are free.

## Results (31 October 2026)

| Run | What it showed | File |
|---|---|---|
| 1 | Speed: one 100-row assessment 23 to 25 s with rows sent together and prefix caching, against 313 s one row at a time and 490 s on the Mac. Quality failed on G1/G2 (macro-F1 0.427 against 0.526 on the Mac): the step-1 adapter, trained on the 4-bit Mac model, scores higher on the BF16 GPU model, so too many rows reached step 2 | `results/results_exp3_run1.md`, `.json` |
| 2 | Step-1 cutoff re-picked on the 61 validation rows (0.4073 to 0.50). G1/G2 70 against 71 correct, but 115 rows are too few to measure a 0.02 gap. Batch-invariant mode raises repeat agreement from 66-72 to 83-87 of 100 rows. 5 assessments at once take about 40 s each, 20 at once 230 to 238 s | `results/results_exp3_run2.md`, `.json` |
| 3 | Revised rule, written before the run (`CHECK3_RULE.md`), on 338 rows the GPU had never answered: macro-F1 0.576 against 0.579 on the Mac, 95% interval of the gap -0.050 to +0.044, conflicts 9 against 9 of 12, correct rows 206 against 207. PASS on all four parts | `results/results_check3.md`; GPU answers per row in `results/check3_n.json`, `check3_h.json` |

`results/startup_seconds.txt` and `results/gpu_trace.csv` are from run 3.

## Files

| File | Where it runs | What it does |
|---|---|---|
| `prepare.py` | Mac | Turns every row's prompts into token IDs with the exact code used for the Mac results, converts the adapter, and packs everything into `exp3_pkg.tgz`. No gold labels go into the package |
| `run.sh` | GPU node | Safety checks, starts both servers with a random API key on ports 18431 and 18432, runs the phases, then deletes the adapter and prompts and packs the results |
| `client.py` | GPU node | Sends the rows (`--set`, `--mode seq` or `batch`, `--copies`, `--reps`, `--tag`), retries a request lost to a dropped connection, records times, tokens and vLLM metrics |
| `calibrate.py` | GPU node | Re-picks the step-1 cutoff on the validation rows (lowest cutoff keeping recall of related rows at 0.9 or above) |
| `score.py` | Mac | Scores runs 1 and 2 against the gold labels |
| `check3.py` | Mac | Applies `CHECK3_RULE.md` (four parts, paired bootstrap with 5,000 resamples, seed 0) |

## How to rerun

Private files (the adapter, prompts and labelled rows) are not in this repository; they live in the NLP project folder on the Mac. The scripts expect to sit in `prompt_test/arch_exp1/exp3/` there, because they import `prompt_test/finetune/improve.py` and `fair.py` through relative paths.

1. On the Mac, from the project folder: `.venv/bin/python prompt_test/arch_exp1/exp3/prepare.py`
2. Copy `exp3_pkg.tgz` to the GPU node (the cluster needs `scp -O`) and unpack it in `/data/nawat`.
3. On the GPU node, once: `uv venv --python 3.12 /data/nawat/venv` and `uv pip install --python /data/nawat/venv vllm==0.13.0` (the CUDA 13 builds need a newer driver than the cluster has), and download both models into `/data/nawat/hf`.
4. On the GPU node: `cd /data/nawat && nohup bash exp3/run.sh > exp3.log 2>&1 &`. Set `GPU`, `P1` or `P2` to use another GPU or other ports.
5. Copy `exp3_results.tgz` back to the Mac, unpack it into `exp3/`, then run `score.py` or `check3.py`.
