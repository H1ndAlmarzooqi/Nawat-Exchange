# Week-1 model check (check20.json, 20 rows)

| | Qwen3-4B-4bit | Qwen3-30B-A3B-4bit |
|---|---|---|
| Load time (s) | 2.2 | 5.4 |
| Median time to first token (s) | 0.389 | 0.375 |
| Median generation tokens/s | 129.8 | 110.2 |
| Peak memory (GB) | 3.05 | 17.8 |
| Unparseable outputs | 0 | 0 |
| Label accuracy | 10/20 | 9/20 |
| Evidence match (rows with gold evidence) | 5/12 | 3/12 |
| accuracy: no_bearing | 0/4 | 3/4 |
| accuracy: reusable | 4/4 | 3/4 |
| accuracy: adaptable | 3/4 | 0/4 |
| accuracy: conflict | 3/4 | 3/4 |
| accuracy: unknown | 0/4 | 0/4 |

## Per-row predictions

| row | gold | Qwen3-4B-4bit | Qwen3-30B-A3B-4bit |
|---|---|---|---|
| B4-R3-P23-C23.2 | reusable / Q23.7 | reusable / Q23.7 | reusable / Q23.7 |
| B7-R2-P21-C21.2 | reusable / Q21.5 | reusable / Q21.4 | reusable / Q21.1 |
| B7-R5-P21-C21.1 | reusable / Q21.9 | reusable / Q21.2 | reusable / Q21.2 |
| B7-R5-P20-C20.1 | reusable / Q20.7 | reusable / Q20.2 | no_bearing / None |
| B10-R4-P2-C2.1 | adaptable / Q2.3 | adaptable / Q2.3 | no_bearing / None |
| B12-R2-P4-C4.2 | adaptable / Q4.3 | adaptable / Q4.3 | reusable / Q4.2 |
| B2-R3-P9-C9.2 | adaptable / Q9.1 | adaptable / Q9.2 | no_bearing / None |
| B11-R4-P2-C2.4 | adaptable / Q2.5 | reusable / Q2.5 | reusable / Q2.5 |
| B3-R5-P10-C10.1 | conflict / Q10.2 | conflict / MATURITY | conflict / Q10.1 |
| B6-R3-P14-C14.4 | conflict / MATURITY | adaptable / Q14.2 | no_bearing / None |
| B7-R5-P5-C5.1 | conflict / MATURITY | conflict / MATURITY | conflict / MATURITY |
| B12-R3-P4-C4.2 | conflict / Q4.5 | conflict / MATURITY | conflict / Q4.S1 |
| B13-R4-P10-C10.2 | unknown / None | adaptable / Q10.4 | no_bearing / None |
| B8-R5-P3-C3.3 | unknown / None | conflict / MATURITY | no_bearing / None |
| B8-R2-P28-C28.2 | unknown / None | adaptable / Q28.6 | reusable / Q28.6 |
| B9-R3-P30-C30.2 | unknown / None | reusable / Q30.4 | reusable / Q30.4 |
| B10-R2-P9-C9.2 | no_bearing / None | adaptable / Q9.1 | no_bearing / None |
| B9-R3-P30-C30.4 | no_bearing / None | reusable / Q30.3 | no_bearing / None |
| B5-R5-P4-C4.4 | no_bearing / None | unknown / None | no_bearing / None |
| B5-R5-P18-C18.4 | no_bearing / None | adaptable / Q18.1 | reusable / Q18.1 |

## Notes

- Setup: Python 3.12 venv in `.venv`, mlx-lm 0.32.0 / mlx 0.32.3. Greedy decoding, max 200 new tokens, Qwen3 thinking disabled (`enable_thinking=False`). Each model ran in its own process. Peak memory is MLX's peak (Metal) memory, which includes the weights.
- Both models are the requested official builds (`mlx-community/Qwen3-4B-4bit`, `mlx-community/Qwen3-30B-A3B-4bit`). The first `hf download` of the 30B model exited OK but never fetched the 4 weight shards. A second `snapshot_download` completed it (16 GB on disk).
- Neither model ever answered `unknown` correctly (0/4). The 30B model over-uses `no_bearing` (9/20 predictions) and never predicted `adaptable`. The 4B model over-uses `adaptable` and `reusable`.
- vLLM on Apple Silicon: upstream vLLM has no Metal backend of its own. GPU support comes from the official plugin `vllm-metal`, installed as a separate package on top of MLX; it adds vLLM's scheduler, paged KV cache and OpenAI-compatible server. Sources: https://vllm.ai/blog/2026-09-22-vllm-metal-v0-28-0 and https://docs.vllm.ai/en/latest/getting_started/installation/gpu/
