"""Paired bootstrap on the same 163 held-out rows: each non-LLM matcher against the two
prompted releases (v1 = Qwen3-4B two-step, v2 = MoE step 2).
Usage: python compare.py <labelling/data dir> <nonllm out dir> v1=<raw json> v2=<raw json>"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from nonllm import score  # noqa: E402


def load_qwen(path, gold):
    d = json.loads(Path(path).read_text())
    rows = d["rows"] if isinstance(d, dict) else d
    out = {}
    for o in rows:
        g = gold[o["row_id"]]
        out[o["row_id"]] = {"row_id": o["row_id"], "gold_label": g["gold_label"], "gold_evidence": g.get("gold_evidence"),
                            "parsed": o.get("parsed")}
    assert len(out) == len(gold), f"{path}: {len(out)} rows, test has {len(gold)}"
    return out


def paired(a, b, n=10000, seed=0):
    ids = sorted(a)
    rng = random.Random(seed)
    gaps = []
    for _ in range(n):
        s = [rng.choice(ids) for _ in ids]
        gaps.append(score([a[i] for i in s])["macro_f1"] - score([b[i] for i in s])["macro_f1"])
    gaps.sort()
    return {"gap": round(score(list(a.values()))["macro_f1"] - score(list(b.values()))["macro_f1"], 3),
            "ci95": [round(gaps[int(0.025 * n)], 3), round(gaps[int(0.975 * n) - 1], 3)],
            "share_a_ahead": round(sum(g > 0 for g in gaps) / n, 3)}


def main():
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    gold = {r["row_id"]: r for r in json.loads((data / "test_heldout.json").read_text())}
    rel = dict(x.split("=", 1) for x in sys.argv[3:])
    qwen = {k: load_qwen(v, gold) for k, v in rel.items()}
    res = {k: {"macro_f1": score(list(v.values()))["macro_f1"]} for k, v in qwen.items()}
    for f in sorted(out.glob("rows_*.json")):
        name = f.stem[5:]
        rows = {r["row_id"]: r for r in json.loads(f.read_text())}
        res[name] = {"macro_f1": score(list(rows.values()))["macro_f1"]}
        for k, v in qwen.items():
            res[name][f"minus_{k}"] = paired(rows, v)
        print(name, json.dumps(res[name]), flush=True)
    (out / "compare.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
