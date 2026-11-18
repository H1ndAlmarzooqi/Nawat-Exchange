"""Snapshot of a vLLM server's Prometheus counters, and the difference between two snapshots (Experiment 10).

    python vllm_metrics.py snap http://localhost:18432 out/step2_before.json
    python vllm_metrics.py diff out/step2_before.json out/step2_after.json     # prints the split, JSON

The split answers "where does step 2's time go": reading the prompt (prefill) or writing the answer
(decode), summed over every request between the two snapshots, plus prompt and generated tokens, the
prefix-cache hit share and, when speculative decoding is on, the share of draft tokens accepted.
Standard library only; the API key is read from NAWAT_GPU_KEY (sent, never printed).
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

LINE = re.compile(r"^(vllm:[a-z_:]+?)(?:\{[^}]*\})?\s+([0-9.eE+-]+|NaN)$")


def snap(base):
    req = urllib.request.Request(base.rstrip("/") + "/metrics")
    if os.environ.get("NAWAT_GPU_KEY"):
        req.add_header("Authorization", "Bearer " + os.environ["NAWAT_GPU_KEY"])
    with urllib.request.urlopen(req, timeout=10) as r:
        text = r.read().decode()
    out = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m and (m[1].endswith(("_sum", "_count", "_total")) or m[1].startswith("vllm:spec_decode")):
            out[m[1]] = out.get(m[1], 0.0) + float(m[2])  # summed over label sets (model, engine)
    return out


def diff(a, b):
    d = {k: b.get(k, 0.0) - a.get(k, 0.0) for k in b}
    g = lambda k: d.get(k, 0.0)  # noqa: E731
    prefill, decode = g("vllm:request_prefill_time_seconds_sum"), g("vllm:request_decode_time_seconds_sum")
    n = g("vllm:request_success_total") or g("vllm:e2e_request_latency_seconds_count")
    q, h = g("vllm:prefix_cache_queries_total"), g("vllm:prefix_cache_hits_total")
    drafted, accepted = g("vllm:spec_decode_num_draft_tokens_total"), g("vllm:spec_decode_num_accepted_tokens_total")
    return {
        "requests": n,
        "prompt_tokens": g("vllm:prompt_tokens_total"),
        "generated_tokens": g("vllm:generation_tokens_total"),
        "generated_per_request": round(g("vllm:generation_tokens_total") / n, 1) if n else None,
        "prefix_cache_hit_share": round(h / q, 3) if q else None,
        "prefill_s_sum": round(prefill, 1),
        "decode_s_sum": round(decode, 1),
        "queue_s_sum": round(g("vllm:request_queue_time_seconds_sum"), 1),
        "decode_share_of_model_time": round(decode / (prefill + decode), 3) if prefill + decode else None,
        "ttft_mean_s": round(g("vllm:time_to_first_token_seconds_sum") / g("vllm:time_to_first_token_seconds_count"), 2)
        if g("vllm:time_to_first_token_seconds_count")
        else None,
        "spec_draft_tokens": drafted or None,
        "spec_acceptance": round(accepted / drafted, 3) if drafted else None,
    }


if __name__ == "__main__":
    if sys.argv[1] == "snap":
        Path(sys.argv[3]).write_text(json.dumps(snap(sys.argv[2]), indent=1))
    else:
        before, after = (json.loads(Path(f).read_text()) for f in sys.argv[2:4])
        print(json.dumps(diff(before, after), indent=1))
