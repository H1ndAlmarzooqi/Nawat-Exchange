"""Agreement between the two annotation passes on the 915 pairs of briefs B1 to B13.

Pass 1: original/prelabels_B*.json (rows with include = false count as no_bearing, no evidence).
Pass 2: original/pass2_B*.json.
Prints the label agreement, Cohen's kappa, and the number of pairs where the label or the
evidence quote differs (these pairs went to adjudication: original/adj_in_*.json -> adj_out_*.json).

Run from the repository root:  python3 data/labelling/agreement.py
Expected: 779 / 915 labels agree (85.1%), kappa 0.757, 166 pairs differ in label or evidence.
"""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent / "original"
NO_EVIDENCE = ("no_bearing", "unknown")


def load():
    a, b = {}, {}
    for i in range(1, 14):
        for r in json.loads((HERE / f"prelabels_B{i}.json").read_text()):
            included = r.get("include", True) is not False
            a[r["row_id"]] = (r["label"], r["evidence"]) if included else ("no_bearing", None)
        for r in json.loads((HERE / f"pass2_B{i}.json").read_text()):
            b[r["row_id"]] = (r["label"], r["evidence"])
    return a, b


def main():
    a, b = load()
    ids = sorted(set(a) & set(b))
    n = len(ids)
    agree = sum(a[k][0] == b[k][0] for k in ids)
    same = sum(a[k][0] == b[k][0] and (a[k][1] == b[k][1] or a[k][0] in NO_EVIDENCE) for k in ids)
    ca, cb = Counter(a[k][0] for k in ids), Counter(b[k][0] for k in ids)
    pe = sum(ca[label] * cb[label] for label in ca) / n / n
    po = agree / n
    print(f"pairs: {n}")
    print(f"labels agree: {agree} / {n} ({po:.1%})")
    print(f"Cohen's kappa: {(po - pe) / (1 - pe):.3f}")
    print(f"label or evidence differs (sent to adjudication): {n - same}")


if __name__ == "__main__":
    main()
