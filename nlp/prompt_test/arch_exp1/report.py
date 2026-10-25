"""Writes arch_exp1/results.md from the results_*.json files (run from anywhere)."""
import json
from pathlib import Path

HERE = Path(__file__).parent
ORDER = [("v1", "seq", 1), ("v1", "batch", 8), ("v1", "batch", 16), ("v1", "batch", 32),
         ("v2", "seq", 1), ("v2", "batch", 8), ("v2", "batch", 16), ("v2", "batch", 32)]
ORDER.insert(6, ("v2", "batch", "8_p2"))
res = {k: json.loads(p.read_text()) for k in ORDER if (p := HERE / f"results_{k[0]}_{k[1]}_{k[2]}.json").exists()}

md = ["# Architecture experiment 1: time for one assessment, one row at a time vs batched", "",
      "One assessment = brief B13 x every component of its BM25 top-5 profiles P24, P11, P1, P10, P2 = 100 rows. "
      "Timing only, no scoring. Times exclude model load and one warm-up row. "
      "Step 1 = Qwen3-4B + fair-test step-1 adapter (fair/adapters_bearing_bal), threshold 0.4073 (fair/raw_H.json), as in I2. "
      "Step 2 = I2 prompt (rules_v3 + 12 examples, searched quotes, thinking on, greedy, max 1500 tokens); "
      "v1 = Qwen3-4B-4bit, v2 = Qwen3-30B-A3B-4bit.", "",
      "| release | mode | N | total s | total min | step-1 s | step-2 s | rows to step 2 | gen tokens | tokens/s (step 2) | peak GB | load s (step1+step2) | step-1 keep same as seq | label same as seq |",
      "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for (rel, mode, n), r in res.items():
    n = f"{r['batch_size']} (prefill {r.get('prefill_size') or min(r['batch_size'], 8)})" if mode == "batch" else 1
    seq = res.get((rel, "seq", 1))
    if seq and mode == "batch":
        a = {o["row_id"]: o for o in seq["rows"]}
        s1 = sum(a[o["row_id"]]["step1"] == o["step1"] for o in r["rows"])
        lab = sum(a[o["row_id"]]["label"] == o["label"] for o in r["rows"])
        both = [o for o in r["rows"] if o["step1"] == "yes" and a[o["row_id"]]["step1"] == "yes"]
        lab2 = sum(a[o["row_id"]]["label"] == o["label"] for o in both)
        agree1, agree = f"{s1}/100", f"{lab}/100 ({lab2}/{len(both)} of rows both sent to step 2)"
    else:
        agree1 = agree = "-"
    md.append(f"| {rel} | {mode} | {n} | {r['total_seconds']} | {r['total_minutes']} | {r['step1_seconds']} | {r['step2_seconds']} | "
              f"{r['rows_step2']} | {r['generated_tokens']} | {r['tokens_per_second_step2']} | {r['peak_memory_gb']} | "
              f"{r['load_seconds']['step1']}+{r['load_seconds']['step2']} | {agree1} | {agree} |"
              + (" TIMED OUT" if r["timed_out"] else ""))
v = next(iter(res.values()))
md += ["", f"Versions: mlx {v['mlx']}, mlx_lm {v['mlx_lm']}. Machine: Hind's Mac, 36 GB unified memory "
       "(other apps were open; nothing else heavy started by me).", "",
       "## Commands (from the project folder)", "", "```"]
md += [f".venv/bin/python prompt_test/arch_exp1/exp1.py --release {a} --mode {b} --batch-size {r['batch_size']}"
       + (f" --prefill-size {r['prefill_size']}" if str(c).endswith("_p2") else "") for (a, b, c), r in res.items()]
md += ["```", "Run in this order by `prompt_test/arch_exp1/run_all.sh` (under caffeinate).", ""]
(HERE / "results_table.md")  # results.md = this table + notes written by hand.write_text("\n".join(md) + "\n")
print("\n".join(md))
