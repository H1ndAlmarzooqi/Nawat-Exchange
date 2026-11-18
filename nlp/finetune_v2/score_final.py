"""Score the final test (on the Mac) and apply DECISION_RULE.md. Unpack ft_results.tgz (from the final Job) next to
this file first. Rows step 1 dropped count as no_bearing for both models (same as the folds).
  .venv/bin/python prompt_test/finetune/ft2/score_final.py   -> final_results.md"""
import json
import random
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import final_compare as C  # noqa: E402
from improve import parse  # noqa: E402
from score_ft import LABELS, f1s  # noqa: E402

SETS = {"M": HERE / "test_new2_LOCKED.json", "N": C.SETS["N"], "G": C.SETS["G"], "H": C.SETS["H"]}


def boot(pa, pb, n=5000):
    rng = random.Random(0)
    idx = range(len(pa))
    d = []
    for _ in range(n):
        s = [rng.choice(idx) for _ in idx]
        d.append(f1s([pb[i] for i in s])[0] - f1s([pa[i] for i in s])[0])
    d.sort()
    return round(d[int(0.025 * n)], 3), round(d[int(0.975 * n)], 3), round(sum(x > 0 for x in d) / n, 3)


def main():
    tgz = HERE / "ft_results.tgz"
    if tgz.exists():
        with tarfile.open(tgz) as t:
            t.extractall(HERE)
    R = HERE / "ft" / "results"
    runs = {t: json.loads((R / f"final_{t}.json").read_text()) for t in ("ctl", "ft")}
    ans = {t: {a["row_id"]: a for a in runs[t]["answers"]} for t in runs}
    pairs = {}
    for s, path in SETS.items():
        for r in json.loads(Path(path).read_text()):
            for t in ("ctl", "ft"):
                a = ans[t].get(r["row_id"])
                p = (parse(a["raw"]) or {}).get("label", "UNPARSEABLE") if a else "no_bearing"
                pairs.setdefault((s, t), []).append((r["gold_label"], p))
    groups = {"N4-N6 (fresh)": ["M"], "453-row gate": ["N", "G", "H"]}
    md = ["# Final test, run once: fine-tuned (ALL adapter) vs v2, same GPU server and step-1 rows", "",
          "| set | model | macro-F1 | " + " | ".join(LABELS) + " | conflicts caught | correct |", "|---" * (5 + len(LABELS)) + "|"]
    res = {}
    for g, ss in groups.items():
        for t in ("ctl", "ft"):
            pr = [x for s in ss for x in pairs[(s, t)]]
            m, per = f1s(pr)
            cc = sum(a == b == "conflict" for a, b in pr)
            res[(g, t)] = (m, per, cc, pr)
            md.append(f"| {g} | {'v2' if t == 'ctl' else 'fine-tuned'} | {m} | " + " | ".join(str(per[l]) for l in LABELS)
                      + f" | {cc}/{sum(a == 'conflict' for a, _ in pr)} | {sum(a == b for a, b in pr)}/{len(pr)} |")
        lo, hi, ahead = boot(res[(g, 'ctl')][3], res[(g, 'ft')][3])
        md.append(f"| {g} | difference (ft - v2) | 95% CI [{lo}, {hi}], ahead in {ahead:.0%} of resamples | | | | | | | |")
    tok = {t: sum(a["gen_tokens"] for a in runs[t]["answers"]) for t in runs}
    wall = {t: runs[t]["wall_s"] for t in runs}
    gpu_ratio = wall["ft"] / wall["ctl"]
    md += ["", f"Step-2 generated tokens: v2 {tok['ctl']}, fine-tuned {tok['ft']}. Wall time for all rows at once on one GPU: "
           f"v2 {wall['ctl']} s, fine-tuned {wall['ft']} s (ratio {gpu_ratio:.2f}).", ""]
    G, M = "453-row gate", "N4-N6 (fresh)"
    checks = [
        ("1. macro-F1 higher on N4-N6 and on the gate", res[(M, 'ft')][0] > res[(M, 'ctl')][0] and res[(G, 'ft')][0] > res[(G, 'ctl')][0]),
        ("2. no label F1 more than 0.05 lower on the gate", all(res[(G, 'ft')][1][l] >= res[(G, 'ctl')][1][l] - 0.05 for l in LABELS)),
        ("3. conflicts caught at most 1 fewer on each set", all(res[(g, 'ft')][2] >= res[(g, 'ctl')][2] - 1 for g in groups)),
        ("4. GPU time at most 15% above v2", gpu_ratio <= 1.15),
    ]
    md += ["## Stage 2 rule (Stage 1 fold result is in ft_results.md)", ""] + [f"- {n}: {'PASS' if ok else 'FAIL'}" for n, ok in checks]
    md.append(f"\nStage 2 overall: {'PASS' if all(ok for _, ok in checks) else 'FAIL'}")
    (HERE / "final_results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
