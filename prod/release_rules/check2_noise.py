"""Noise check behind CHECK2_RULE.md: paired bootstrap (5,000 resamples, seed 0) of v2-minus-v1 macro-F1 on
G1/G2, N, H and pooled, from the saved Mac answers. Run from the NLP project's prompt_test/finetune folder on the Mac:
  python3 path/to/check2_noise.py"""
import json
import random

L = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]
SETS = {"G": ("improve/final/raw_base_G.json", "improve/final/raw_moe_G.json"),
        "N": ("improve/final/raw_base_N.json", "improve/final/raw_moe_N.json"),
        "H": ("fair/raw_I2_test.json", "improve/final/raw_moe_H.json")}


def rows(f):
    d = json.load(open(f))
    return d["rows"] if isinstance(d, dict) else d


def lab(r):
    p = r.get("parsed")
    return p["label"] if p else "UNPARSEABLE"


def f1(g, p):
    s = 0
    for l in L:
        tp = sum(a == l and b == l for a, b in zip(g, p))
        fp = sum(a != l and b == l for a, b in zip(g, p))
        fn = sum(a == l and b != l for a, b in zip(g, p))
        s += 0 if tp == 0 else 2 * tp / (2 * tp + fp + fn)
    return s / len(L)


def report(name, D):
    g, p1, p2 = ([x[i] for x in D] for i in range(3))
    random.seed(0)
    n, ds = len(D), []
    for _ in range(5000):
        i = [random.randrange(n) for _ in range(n)]
        G = [g[k] for k in i]
        ds.append(f1(G, [p2[k] for k in i]) - f1(G, [p1[k] for k in i]))
    ds.sort()
    c1, c2 = sum(a == b for a, b in zip(g, p1)), sum(a == b for a, b in zip(g, p2))
    k1 = sum(a == b == "conflict" for a, b in zip(g, p1))
    k2 = sum(a == b == "conflict" for a, b in zip(g, p2))
    print(f"{name}: n={n} v1 {f1(g, p1):.3f} v2 {f1(g, p2):.3f} diff {f1(g, p2) - f1(g, p1):+.3f} "
          f"95% [{ds[125]:+.3f},{ds[4874]:+.3f}] correct {c1} vs {c2} conflicts {k1} vs {k2} of {g.count('conflict')}")


data = {}
for s, (a, b) in SETS.items():
    A = {r["row_id"]: r for r in rows(a)}
    data[s] = [(r["gold_label"], lab(A[r["row_id"]]), lab(r)) for r in rows(b)]
for s in "GNH":
    report(s, data[s])
report("G+N+H", data["G"] + data["N"] + data["H"])
