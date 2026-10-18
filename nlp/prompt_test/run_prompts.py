"""Prompt experiment: Qwen3-4B on dev100 under four prompt setups, then the best on test_heldout.

Usage:
  .venv/bin/python prompt_test/run_prompts.py run <A|B|C|D> <dev100|test_heldout>   # writes raw_<setup>_<split>.json
  .venv/bin/python prompt_test/run_prompts.py report                                # writes results.json + results.md

Setups (all greedy):
  A  original zero-shot prompt from model_check.py, thinking off
  B  rules_v2.txt as system prompt, thinking off
  C  B + the 10 worked examples as prior user/assistant turns, thinking off
  D  C with thinking on (up to 1500 new tokens)
"""
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from model_check import LABELS, build_prompt as build_prompt_original, parse  # noqa: E402

MODEL = "mlx-community/Qwen3-4B-4bit"
SETUPS = ["A", "B", "C", "D"]
RULES = (HERE / "rules_v2.txt").read_text().strip()
EXAMPLES = json.loads((HERE / "examples10.json").read_text())


def is_synthetic(pid, text):
    return ".S" in pid or "[synthetic]" in text.lower()


def build_row(row):
    """Same row layout as model_check.py, without the rubric; synthetic quotes are marked."""
    own = row["part_passage_ids"]
    order = own + [pid for pid in row["passages"] if pid not in own]
    lines = [
        f"Client brief: {row['brief_description']}",
        f"Requirement: {row['requirement']}",
        f"Priority: {'must-have' if row['mandatory'] else 'nice-to-have'}",
        f"System: {row['system']}",
        f"Maturity: {row['maturity']}",
        f"Part ({row['part_kind']}): {row['part_description']}",
        "",
        "Quotes (this part's own quotes first):",
    ]
    for pid in order:
        text = row["passages"][pid]
        tags = (" [this part]" if pid in own else "") + (" [synthetic]" if is_synthetic(pid, text) and "[synthetic]" not in text.lower() else "")
        lines.append(f"[{pid}]{tags} {text}")
    return "\n".join(lines)


def messages(setup, row):
    if setup == "A":
        return [{"role": "user", "content": build_prompt_original(row)}]
    msgs = [{"role": "system", "content": RULES}]
    if setup in ("C", "D"):
        for ex in EXAMPLES:
            msgs.append({"role": "user", "content": build_row(ex)})
            msgs.append({"role": "assistant", "content": json.dumps({"label": ex["gold_label"], "evidence": ex["gold_evidence"]})})
    msgs.append({"role": "user", "content": build_row(row)})
    return msgs


def run(setup, split):
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler

    rows = json.loads((HERE / f"{split}.json").read_text())
    model, tok = load(MODEL)
    sampler = make_sampler(temp=0.0)
    thinking = setup == "D"
    max_tokens = 1500 if thinking else 200

    out = []
    for row in rows:
        prompt = tok.apply_chat_template(messages(setup, row), add_generation_prompt=True,
                                         tokenize=False, enable_thinking=thinking)
        text, last = "", None
        start = time.perf_counter()
        for r in stream_generate(model, tok, prompt, max_tokens=max_tokens, sampler=sampler):
            text += r.text
            last = r
        secs = time.perf_counter() - start
        out.append({
            "row_id": row["row_id"],
            "raw": text,
            "parsed": parse(text),
            "seconds": secs,
            "prompt_tokens": last.prompt_tokens,
            "gen_tokens": last.generation_tokens,
            "gold_label": row["gold_label"],
            "gold_evidence": row["gold_evidence"],
        })
        p = out[-1]["parsed"]
        print(f"{setup} {split} {len(out)}/{len(rows)} {row['row_id']} gold={row['gold_label']} "
              f"pred={p['label'] if p else 'UNPARSEABLE'} {secs:.1f}s", flush=True)

    (HERE / f"raw_{setup}_{split}.json").write_text(json.dumps({"setup": setup, "split": split, "model": MODEL, "rows": out}, indent=1))


def score(rows):
    pred = [r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE" for r in rows]
    gold = [r["gold_label"] for r in rows]
    f1s, recall = {}, {}
    for lab in LABELS:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        ng, npred = gold.count(lab), pred.count(lab)
        rec = tp / ng if ng else 0.0
        prec = tp / npred if npred else 0.0
        f1s[lab] = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        recall[lab] = f"{tp}/{ng}"
    ev_rows = [r for r in rows if r["gold_evidence"]]
    ev_hit = sum(1 for r in ev_rows if r["parsed"] and r["parsed"]["evidence"] == r["gold_evidence"])
    confusion = {g: dict(Counter(p for gg, p in zip(gold, pred) if gg == g)) for g in LABELS}
    correct = sum(g == p for g, p in zip(gold, pred))
    return {
        "rows": len(rows),
        "accuracy": round(correct / len(rows), 3),
        "accuracy_count": f"{correct}/{len(rows)}",
        "macro_f1": round(sum(f1s.values()) / len(LABELS), 3),
        "f1_per_label": {k: round(v, 3) for k, v in f1s.items()},
        "recall_per_label": recall,
        "evidence_match": f"{ev_hit}/{len(ev_rows)}",
        "unparseable": pred.count("UNPARSEABLE"),
        "median_seconds_per_row": round(statistics.median(r["seconds"] for r in rows), 2),
        "predicted": dict(Counter(pred)),
        "confusion": confusion,
    }


def confusion_md(c):
    cols = LABELS + ["UNPARSEABLE"]
    md = ["| gold \\ predicted | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for g in LABELS:
        md.append(f"| {g} | " + " | ".join(str(c[g].get(p, 0)) for p in cols) + " |")
    return md


def report():
    dev = {s: score(json.loads((HERE / f"raw_{s}_dev100.json").read_text())["rows"]) for s in SETUPS}
    best = sorted(SETUPS, key=lambda s: (-dev[s]["macro_f1"], dev[s]["median_seconds_per_row"]))[0]
    held = {}
    for s in SETUPS:
        p = HERE / f"raw_{s}_test_heldout.json"
        if p.exists():
            held[s] = score(json.loads(p.read_text())["rows"])
    (HERE / "results.json").write_text(json.dumps({"model": MODEL, "best_on_dev": best, "dev100": dev, "test_heldout": held}, indent=1))

    names = {"A": "A original zero-shot", "B": "B rules_v2", "C": "C rules_v2 + 10 examples", "D": "C + thinking"}
    md = ["# Prompt experiment: Qwen3-4B-4bit", "",
          "Greedy decoding. Macro-F1 averages the F1 of the 5 labels. Evidence match counts rows with a gold quote id.", "",
          "## dev100 (100 rows, 20 per label)", "",
          "| setup | accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in SETUPS:
        d = dev[s]
        r = d["recall_per_label"]
        md.append(f"| {names[s]} | {d['accuracy_count']} | {d['macro_f1']} | {r['no_bearing']} | {r['reusable']} | {r['adaptable']} | "
                  f"{r['conflict']} | {r['unknown']} | {d['evidence_match']} | {d['unparseable']} | {d['median_seconds_per_row']} |")
    md += ["", f"Best on dev by macro-F1 (ties: faster): **{names[best]}**", ""]
    for s, d in held.items():
        r = d["recall_per_label"]
        md += [f"## test_heldout ({d['rows']} rows, 3 held-out briefs) — {names[s]}", "",
               "Only 6 conflict rows: conflict recall here is not reliable.", "",
               "| accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row |",
               "|---|---|---|---|---|---|---|---|---|---|",
               f"| {d['accuracy_count']} | {d['macro_f1']} | {r['no_bearing']} | {r['reusable']} | {r['adaptable']} | {r['conflict']} | "
               f"{r['unknown']} | {d['evidence_match']} | {d['unparseable']} | {d['median_seconds_per_row']} |", "",
               "Confusion (rows = gold):", ""] + confusion_md(d["confusion"]) + [""]
    md += ["## Confusion tables on dev100 (rows = gold, columns = predicted)", ""]
    for s in SETUPS:
        md += [f"### {names[s]}", ""] + confusion_md(dev[s]["confusion"]) + [""]
    (HERE / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print("BEST", best)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3])
    else:
        report()
