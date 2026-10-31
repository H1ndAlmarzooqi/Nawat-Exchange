"""Revised release check 3 (CHECK3_RULE.md): GPU v2 vs Mac v2 on the 338 rows the GPU had never answered
(N: 175 rows, H: 163 rows), scored pooled. Run on the Mac after copying exp3_results.tgz back:
  .venv/bin/python prompt_test/arch_exp1/exp3/check3.py"""
import json
import random
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PT = HERE.parent.parent
FT = PT / "finetune"
sys.path.insert(0, str(FT))
from improve import parse, score  # noqa: E402

LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]


def macro_f1(gold, pred):
    fs = []
    for l in LABELS:
        tp = sum(g == l and p == l for g, p in zip(gold, pred))
        fp = sum(g != l and p == l for g, p in zip(gold, pred))
        fn = sum(g == l and p != l for g, p in zip(gold, pred))
        fs.append(0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(fs) / len(LABELS)


def main():
    tgz = HERE / "exp3_results.tgz"
    with tarfile.open(tgz) as t:
        try:
            t.extractall(HERE, filter="data")
        except TypeError:
            t.extractall(HERE)
    mac, gpu, info = [], [], {}
    for s, gold_file in (("n", FT / "test_new_LOCKED.json"), ("h", PT / "test_heldout.json")):
        gold = {r["row_id"]: r for r in json.loads(gold_file.read_text())}
        mrows = json.loads((FT / "improve" / "final" / f"raw_moe_{s.upper()}.json").read_text())["rows"]
        d = json.loads((HERE / "exp3" / "results" / f"check3_{s}.json").read_text())
        info[s] = {"threshold": d["threshold"], "batch_invariant": d["env_batch_invariant"],
                   "resent": d["resent_after_lost_connection"], "seconds": d["reps"][0]["wall_s"]}
        ans = {a["row_id"]: a for a in d["reps"][0]["assessments"][0]["answers"]}
        assert set(ans) == set(gold), f"{s}: GPU rows do not match the set"
        for m in mrows:
            a = ans[m["row_id"]]
            mac.append(dict(m, seconds=m["step1_seconds"] + m["step2_seconds"]))
            p = {"label": "no_bearing", "evidence": None} if a["step1"] == "no" else parse(a.get("raw", ""))
            gpu.append({"row_id": a["row_id"], "gold_label": gold[a["row_id"]]["gold_label"],
                        "gold_evidence": gold[a["row_id"]]["gold_evidence"], "p_yes": a["p_yes"], "step1": a["step1"],
                        "raw": a.get("raw", ""), "parsed": p, "gen_tokens": a.get("gen_tokens", 0),
                        "seconds": a["step1_s"] + a.get("step2_s", 0)})
    sm, sg = score(mac), score(gpu)
    gold = [r["gold_label"] for r in mac]
    lab = lambda r: r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE"  # noqa: E731
    M, G = [lab(r) for r in mac], [lab(r) for r in gpu]
    random.seed(0)
    n, diffs = len(gold), []
    for _ in range(5000):
        idx = [random.randrange(n) for _ in range(n)]
        g = [gold[i] for i in idx]
        diffs.append(macro_f1(g, [G[i] for i in idx]) - macro_f1(g, [M[i] for i in idx]))
    diffs.sort()
    lo, hi = diffs[125], diffs[4874]
    cm = sum(a == b == "conflict" for a, b in zip(gold, M))
    cg = sum(a == b == "conflict" for a, b in zip(gold, G))
    am, ag = sum(a == b for a, b in zip(gold, M)), sum(a == b for a, b in zip(gold, G))
    fm, fg = macro_f1(gold, M), macro_f1(gold, G)
    checks = [("1. macro-F1: GPU >= Mac - 0.04", fg >= fm - 0.04, f"GPU {fg:.4f}, Mac {fm:.4f}, gap {fg - fm:+.4f}"),
              ("2. no clear drop: upper end of 95% interval >= 0", hi >= 0, f"interval {lo:+.3f} to {hi:+.3f}"),
              ("3. conflicts caught: GPU >= Mac - 1", cg >= cm - 1, f"GPU {cg}, Mac {cm} of {gold.count('conflict')}"),
              ("4. correct rows: GPU >= Mac - 10", ag >= am - 10, f"GPU {ag}, Mac {am} of {n}")]
    md = ["# Revised release check 3: result (rule in CHECK3_RULE.md, written before this run)", "",
          f"Rows: {n} (N 175, H 163), never answered by the GPU before. GPU runs: {info}", "",
          "| part | result | numbers |", "|---|---|---|"]
    md += [f"| {c} | {'PASS' if ok else 'FAIL'} | {txt} |" for c, ok, txt in checks]
    md += ["", f"**Overall: {'PASS' if all(ok for _, ok, _ in checks) else 'FAIL'}**", "",
           "| run | macro-F1 | correct | per label |", "|---|---|---|---|"]
    for name, s in (("Mac v2 (final comparison, one row at a time)", sm), ("GPU v2 (shipping configuration)", sg)):
        md.append(f"| {name} | {s['macro_f1']} | {s['accuracy_count']} | "
                  f"{', '.join(f'{k} {v}' for k, v in s['recall_per_label'].items())} |")
    md += ["", f"Same label on GPU and Mac: {sum(a == b for a, b in zip(M, G))}/{n}; "
           f"same step-1 decision: {sum(a['step1'] == b['step1'] for a, b in zip(mac, gpu))}/{n}."]
    (HERE / "results_check3.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
