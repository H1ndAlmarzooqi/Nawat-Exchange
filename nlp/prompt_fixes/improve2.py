"""Strengthen v2 on all labels (from 1 Nov 2026): fixes 1 and 2 on the training folds.

Same folds, step-1 answers and model (Qwen3-30B-A3B-4bit, greedy, thinking on) as the 'moe' variant of improve.py.
Only the step-2 prompt changes:
  r4    fix 1: rules_v4.txt (label questions in a new order, aligned with the labelling definitions) + the same 12 examples
  r4ex  fix 1 + fix 2: rules_v4.txt + the 12 examples + 6 more training rows (examples_extra.json)
The 6 extra example rows are dropped from scoring for EVERY variant (moe included), so all variants are compared on the
same rows. No test row (G1/G2, N, H, N4-N6) is read here.

Usage (from the project folder, Mac):
  .venv/bin/python prompt_test/finetune/improve2.py run <r4|r4ex> <F1|F2|F3>
  .venv/bin/python prompt_test/finetune/improve2.py report
"""
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import improve  # noqa: E402
from improve import OUT, FOLDS, MOE, examples, fold_rows, all_rows, label_messages, load  # noqa: E402
from improve import parse  # noqa: E402

FIX = HERE / "fixes"
RULES = {"r4": FIX / "rules_v4.txt", "r4ex": FIX / "rules_v4.txt", "moe2": improve.FAIR / "rules_v3.txt"}  # moe2 = repeat of moe, to measure run-to-run noise
EXTRA = set(json.loads((FIX / "examples_extra.json").read_text()))
LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]


def exs(variant):
    base = examples()
    if variant != "r4ex":
        return base
    by = {r["row_id"]: r for r in all_rows()}
    return base + [by[i] for i in sorted(EXTRA)]


def rows_for(fold):
    return [r for r in fold_rows(fold) if r["row_id"] not in EXTRA]


def run(variant, fold):
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    rows = rows_for(fold)
    d = OUT / fold
    s1 = json.loads((d / "step1.json").read_text())["rows"]
    rules = RULES[variant].read_text().strip()
    ex = exs(variant)
    model, tok = load(MOE)
    part = d / f"raw_{variant}.partial.json"
    out = json.loads(part.read_text()) if part.exists() else []
    for i, row in enumerate(rows, 1):
        if i <= len(out):
            continue
        a = s1[row["row_id"]]
        o = {"row_id": row["row_id"], "p_yes": a["p_yes"], "step1": a["step1"], "step1_seconds": a["seconds"], "step2_seconds": 0.0}
        if a["step1"] == "no":
            o.update(raw="", parsed={"label": "no_bearing", "evidence": None}, gen_tokens=0)
        else:
            prompt = tok.apply_chat_template(label_messages(row, rules, ex), add_generation_prompt=True, tokenize=False,
                                             enable_thinking=True)
            t0 = time.perf_counter()
            n, text = 0, []
            for r in stream_generate(model, tok, prompt, max_tokens=1500, sampler=make_sampler(temp=0.0)):
                text.append(r.text)
                n += 1
            text = "".join(text)
            o.update(raw=text, parsed=parse(text), gen_tokens=n, step2_seconds=time.perf_counter() - t0)
        out.append(o)
        p = o["parsed"]
        print(f"{variant} {fold} {i}/{len(rows)} {row['row_id']} gold={row['gold_label']} step1={o['step1']} "
              f"pred={p['label'] if p else 'UNPARSEABLE'} {o['step1_seconds'] + o['step2_seconds']:.1f}s", flush=True)
        part.write_text(json.dumps(out))
    for o, row in zip(out, rows):
        o.update(gold_label=row["gold_label"], gold_evidence=row["gold_evidence"])
    (d / f"raw_{variant}.json").write_text(json.dumps({"variant": variant, "fold": fold, "model": MOE, "rows": out}, indent=1))
    part.unlink(missing_ok=True)


def lab(o):
    return o["parsed"]["label"] if o.get("parsed") else "UNPARSEABLE"


_TOK = None


def ntok(o):
    """Generated tokens of a step-2 answer; the old 'moe' rows did not store them, so count the raw text."""
    global _TOK
    if o.get("gen_tokens"):
        return o["gen_tokens"]
    if _TOK is None:
        from transformers import AutoTokenizer
        _TOK = AutoTokenizer.from_pretrained(MOE)
    return len(_TOK.encode(o.get("raw", ""), add_special_tokens=False))


def scores(rows):
    f1 = {}
    for l in LABELS:
        tp = sum(lab(o) == l and o["gold_label"] == l for o in rows)
        pp = sum(lab(o) == l for o in rows)
        g = sum(o["gold_label"] == l for o in rows)
        p, r = (tp / pp if pp else 0), (tp / g if g else 0)
        f1[l] = {"f1": round(2 * p * r / (p + r), 3) if p + r else 0.0, "found": f"{tp}/{g}", "right_when_said": f"{tp}/{pp}"}
    return {"macro_f1": round(statistics.mean(v["f1"] for v in f1.values()), 3),
            "correct": f"{sum(lab(o) == o['gold_label'] for o in rows)}/{len(rows)}", "labels": f1,
            "mean_step2_tokens": round(statistics.mean([ntok(o) for o in rows if o["step1"] == "yes"] or [0]), 1),
            "total_step2_tokens": sum(ntok(o) for o in rows if o["step1"] == "yes"),
            "mean_seconds_per_row": round(statistics.mean(o["step1_seconds"] + o["step2_seconds"] for o in rows), 2)}


def report():
    res = {}
    for v in ("moe", "moe2", "r4", "r4ex"):
        per = {}
        for f in FOLDS:
            p = OUT / f / f"raw_{v}.json"
            if p.exists():
                keep = {r["row_id"] for r in rows_for(f)}
                per[f] = [o for o in json.loads(p.read_text())["rows"] if o["row_id"] in keep]
                if v == "moe":
                    gold = {r["row_id"]: r["gold_label"] for r in rows_for(f)}
                    for o in per[f]:
                        o.setdefault("gold_label", gold[o["row_id"]])
        if per:
            res[v] = {"pooled": scores([o for f in per for o in per[f]]), "per_fold": {f: scores(per[f])["macro_f1"] for f in per}}
    (OUT / "results_fixes.json").write_text(json.dumps(res, indent=1))
    md = ["# Fixes 1 and 2 on the training folds (same rows for every setup)", "",
          "| setup | macro-F1 | per fold | correct | no_bearing F1 | reusable F1 | adaptable F1 | conflict F1 | unknown F1 | step-2 tokens | s/row |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for v, d in res.items():
        p = d["pooled"]
        md.append(f"| {v} | {p['macro_f1']} | {', '.join(f'{k} {x}' for k, x in d['per_fold'].items())} | {p['correct']} | "
                  + " | ".join(f"{p['labels'][l]['f1']} ({p['labels'][l]['found']} found, {p['labels'][l]['right_when_said']} right)" for l in LABELS)
                  + f" | {p['mean_step2_tokens']} | {p['mean_seconds_per_row']} |")
    (OUT / "results_fixes.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report()
    else:
        run(sys.argv[2], sys.argv[3])
