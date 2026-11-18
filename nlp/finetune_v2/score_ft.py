"""Score the fine-tuning run (on the Mac): unpack ft_results.tgz next to this file, then
  .venv/bin/python prompt_test/finetune/ft2/score_ft.py
For each fold: v2 on the GPU (control) vs the fine-tuned adapter, same rows, same step-1 decisions (rows step 1 dropped
count as no_bearing for both), plus the Mac 'moe' run for reference. Writes ft_results.md."""
import json
import statistics
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FT = HERE.parent
sys.path.insert(0, str(FT))
from improve import OUT, FOLDS, fold_rows, parse  # noqa: E402

LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]


def f1s(pairs):
    out = {}
    for l in LABELS:
        tp = sum(g == l and p == l for g, p in pairs)
        pp = sum(p == l for _, p in pairs)
        gg = sum(g == l for g, _ in pairs)
        pr, rc = (tp / pp if pp else 0), (tp / gg if gg else 0)
        out[l] = round(2 * pr * rc / (pr + rc), 3) if pr + rc else 0.0
    return round(statistics.mean(out.values()), 3), out


def main():
    tgz = HERE / "ft_results.tgz"
    if tgz.exists():
        with tarfile.open(tgz) as t:
            t.extractall(HERE)
    R = HERE / "ft" / "results"
    md = ["# Fine-tuned v2 step 2 vs today's v2, training folds (GPU, same rows and step-1 decisions)", "",
          "| setup | fold | macro-F1 | correct | no_bearing | reusable | adaptable | conflict | unknown | step-2 tokens/row | unreadable |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    pooled = {"ctl": [], "ft": [], "mac": []}
    toks = {"ctl": [], "ft": []}
    for fold in FOLDS:
        rows = fold_rows(fold)
        gold = {r["row_id"]: r["gold_label"] for r in rows}
        mac = {o["row_id"]: (o["parsed"]["label"] if o.get("parsed") else "UNPARSEABLE")
               for o in json.loads((OUT / fold / "raw_moe.json").read_text())["rows"]}
        for tag in ("ctl", "ft"):
            ans = {a["row_id"]: a for a in json.loads((R / f"{tag}_{fold}.json").read_text())["answers"]}
            pred = {}
            for rid in gold:
                if rid in ans:
                    p = parse(ans[rid]["raw"])
                    pred[rid] = p["label"] if p else "UNPARSEABLE"
                    toks[tag].append(ans[rid]["gen_tokens"])
                else:
                    pred[rid] = "no_bearing"
            pairs = [(gold[r], pred[r]) for r in gold]
            pooled[tag] += pairs
            m, per = f1s(pairs)
            md.append(f"| {'v2 (GPU)' if tag == 'ctl' else 'fine-tuned'} | {fold} | {m} | {sum(g == p for g, p in pairs)}/{len(pairs)} | "
                      + " | ".join(str(per[l]) for l in LABELS)
                      + f" | {round(statistics.mean(toks[tag]), 1)} | {sum(p == 'UNPARSEABLE' for _, p in pairs)} |")
        pooled["mac"] += [(gold[r], mac.get(r, "no_bearing")) for r in gold]
    md += ["", "| pooled | macro-F1 | per label |", "|---|---|---|"]
    for tag, name in (("mac", "v2 on the Mac (reference, 0.532 on 734 rows)"), ("ctl", "v2 on the GPU"), ("ft", "fine-tuned")):
        m, per = f1s(pooled[tag])
        md.append(f"| {name} | {m} | {per} |")
    (HERE / "ft_results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
