"""Final comparison, run once: today's setup (I2) vs the challenger (MoE step 2) on the locked new test set and on G1/G2.

Usage (from the project folder):
  .venv/bin/python prompt_test/finetune/final_compare.py step1 <N|G>
  .venv/bin/python prompt_test/finetune/final_compare.py run <base|moe> <N|G>
  .venv/bin/python prompt_test/finetune/final_compare.py report

Sets: N = test_new_LOCKED.json (briefs N1-N3, 175 rows, AI labels, locked 2026-10-22);
      G = gate_G1G2.json (Production release-check briefs G1, G2, 115 rows);
      H = test_heldout.json (NLP held-out briefs B4, B7, B9, 163 rows): only the challenger runs here, once, because
          today's setup already ran once on it (fair/raw_I2_test.json, 0.472); the report reuses that run.
Both setups share step 1: the fair-round step-1 adapter and threshold, exactly as in the I2 final test.
Nothing here is tuned: each setup runs once per set.
"""
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import improve as I  # noqa: E402
from improve import FAIR, MODEL, MOE, examples, label_messages, load, score, confusion_md, parse, ev_check  # noqa: E402
from fair import p_yes  # noqa: E402

OUT = HERE / "improve" / "final"
SETS = {"N": HERE / "test_new_LOCKED.json", "G": HERE / "gate_G1G2.json", "H": HERE.parent / "test_heldout.json"}
NAMES = {"base": "today's setup (I2, Qwen3-4B step 2)", "moe": "challenger (Qwen3-30B-A3B step 2)"}


def rows_of(s):
    return json.loads(SETS[s].read_text())


def step1(s):
    OUT.mkdir(parents=True, exist_ok=True)
    thr = json.loads((FAIR / "raw_H.json").read_text())["meta"]["threshold"]
    model, tok = load(adapter=FAIR / "adapters_bearing_bal")
    out = {}
    for r in rows_of(s):
        t0 = time.perf_counter()
        py = p_yes(model, tok, r)
        out[r["row_id"]] = {"p_yes": py, "step1": "yes" if py >= thr else "no", "seconds": time.perf_counter() - t0}
    (OUT / f"step1_{s}.json").write_text(json.dumps({"threshold": thr, "rows": out}, indent=1))
    print(s, f"kept {sum(o['step1'] == 'yes' for o in out.values())}/{len(out)}", flush=True)


def run(variant, s):
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    rows = rows_of(s)
    s1 = json.loads((OUT / f"step1_{s}.json").read_text())["rows"]
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    mid = MOE if variant == "moe" else MODEL
    model, tok = load(mid)
    out = []
    for i, row in enumerate(rows, 1):
        a = s1[row["row_id"]]
        o = {"row_id": row["row_id"], "p_yes": a["p_yes"], "step1": a["step1"], "step1_seconds": a["seconds"], "step2_seconds": 0.0,
             "gold_label": row["gold_label"], "gold_evidence": row["gold_evidence"]}
        if a["step1"] == "no":
            o.update(raw="", parsed={"label": "no_bearing", "evidence": None}, gen_tokens=0)
        else:
            prompt = tok.apply_chat_template(label_messages(row, rules, exs), add_generation_prompt=True, tokenize=False, enable_thinking=True)
            t0 = time.perf_counter()
            text, last = "", None
            for r in stream_generate(model, tok, prompt, max_tokens=1500, sampler=make_sampler(temp=0.0)):
                text += r.text
                last = r
            o.update(raw=text, parsed=parse(text), gen_tokens=last.generation_tokens, step2_seconds=time.perf_counter() - t0)
        out.append(o)
        p = o["parsed"]
        print(f"{variant} {s} {i}/{len(rows)} {row['row_id']} gold={row['gold_label']} pred={p['label'] if p else 'UNPARSEABLE'} "
              f"{o['step1_seconds'] + o['step2_seconds']:.1f}s", flush=True)
    (OUT / f"raw_{variant}_{s}.json").write_text(json.dumps({"variant": variant, "set": s, "model": mid, "rows": out}, indent=1))


def summ(rows):
    d = score([dict(r, seconds=r["step1_seconds"] + r["step2_seconds"]) for r in rows])
    by = {}
    for r in rows:
        by.setdefault(r["row_id"].split("-")[0], []).append(r["step1_seconds"] + r["step2_seconds"])
    d["seconds_per_brief"] = {b: round(sum(v)) for b, v in by.items()}
    s2 = [r for r in rows if r["step1"] == "yes"]
    d["mean_gen_tokens_step2"] = round(statistics.mean(r["gen_tokens"] for r in s2)) if s2 else 0
    return d


def report():
    res = {}
    for s in SETS:
        for v in NAMES:
            # today's setup already ran once on H (22 Oct); reuse that run instead of repeating it
            p = FAIR / "raw_I2_test.json" if (v, s) == ("base", "H") else OUT / f"raw_{v}_{s}.json"
            if not p.exists():
                continue
            rows = json.loads(p.read_text())["rows"]
            for r in rows:
                r.setdefault("step1_seconds", 0.0)
                r.setdefault("step2_seconds", r.get("seconds", 0.0))
                r.setdefault("gen_tokens", 0)
            res[f"{v}_{s}"] = summ(rows)
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    md = ["# Final comparison (run once): today's setup vs challenger", "",
          "N = locked new test set (N1-N3, 175 rows, AI labels). G = Production release-check set (G1, G2, 115 rows). H = NLP held-out briefs B4, B7, B9 (163 rows; base = the 22 Oct run, tokens not recorded). "
          "Same step-1 filter for both. Seconds include step 1, rows run one at a time on the Mac.", "",
          "| set | setup | accuracy | macro-F1 | no_bearing | reusable | adaptable | conflict | unknown | evidence match | mean tokens (step 2) | seconds per brief |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, d in res.items():
        v, s = k.rsplit("_", 1)
        r = d["recall_per_label"]
        md.append(f"| {s} | {NAMES[v]} | {d['accuracy_count']} | {d['macro_f1']} | {r['no_bearing']} | {r['reusable']} | {r['adaptable']} | "
                  f"{r['conflict']} | {r['unknown']} | {d['evidence_match']} | {d['mean_gen_tokens_step2']} | "
                  f"{', '.join(f'{b} {x}' for b, x in d['seconds_per_brief'].items())} |")
    md += ["", "## Confusion tables (rows = gold, columns = predicted)", ""]
    for k, d in res.items():
        md += [f"### {k}", ""] + confusion_md(d["confusion"]) + [""]
    (OUT / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "report":
        report()
    elif cmd == "step1":
        step1(sys.argv[2])
    else:
        run(sys.argv[2], sys.argv[3])
