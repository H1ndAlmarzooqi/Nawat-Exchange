"""Experiment 11 summary tables from results/ (standard library only).

    python3 prod/exp11_feedback/report.py          prints Markdown tables and writes results/summary.json

Ablation (results/ablation/S*/results/<setup>_rep<k>.json):
- seconds per check: mean (min-max) of the 3 repeats.
- GPU-seconds per check, two ways:
  held  = each stage's time x the cards its model sits on (A-C: step 2 only, 1 card; D: step 1 on 1 card +
          step 2 on 1 card; E: step 1 on 1 card + step 2 on 2 cards);
  busy  = per-card utilisation sampled every 0.5 s, summed over the pod's cards (what the cards actually did).
- step-2 rows, step-2 prompt tokens (read) and generated tokens (written), prefix-cache hit share (vLLM counters).
- label agreement vs E: share of the 100 rows with the same final label, averaged over all 3 x 3 pairs of
  repeats (rows that failed in either run left out); E vs E is the same over E's 3 pairs, the noise floor.
App runs (<tag>.json next to this script from tools/load_test.py): p50/p95 per run against 180 s / 90 s.
"""

import itertools
import json
import statistics as st
from pathlib import Path

R = Path(__file__).resolve().parent / "results"
CARDS = {"A": (1, 0), "B": (1, 0), "C": (1, 0), "D": (1, 1), "E": (2, 1)}  # (step-2 cards, step-1 cards)


def load_ablation():
    out = {}
    for f in sorted(R.glob("ablation/S*/results/*_rep*.json")):
        j = json.loads(f.read_text())
        out.setdefault(j["setup"], []).append(j)
    return out


def labels(rep):
    return {r["row_key"]: r["label"] for r in rep["rows"] if r["status"] == "ok"}


def agree(a, b):
    la, lb = labels(a), labels(b)
    keys = la.keys() & lb.keys()
    return sum(la[k] == lb[k] for k in keys) / len(keys) if keys else None, len(keys)


def fmt(xs, nd=1):
    m = st.mean(xs)
    return f"{m:.{nd}f} ({min(xs):.{nd}f}-{max(xs):.{nd}f})" if len(xs) > 1 else f"{m:.{nd}f}"


def ablation_table(ab):
    rows, summ = [], {}
    E = ab.get("E", [])
    for s in "ABCDE":
        reps = ab.get(s)
        if not reps:
            continue
        c2, c1 = CARDS[s]
        held = [r["step2_s"] * c2 + r["step1_s"] * c1 for r in reps]
        busy = [sum(g["busy_gpu_s"] for g in r["gpu"].values()) for r in reps]
        tot = [r["total_s"] for r in reps]
        to2 = [r["to_step2"] for r in reps]
        pin = [r["step2_vllm"]["prompt_tokens"] for r in reps]
        gen = [r["step2_vllm"]["generated_tokens"] for r in reps]
        hit = [r["step2_vllm"]["prefix_cache_hit_share"] or 0 for r in reps]
        fail = sum(r["rows_failed"] for r in reps)
        if s == "E":
            pairs = [agree(a, b) for a, b in itertools.combinations(E, 2)]
        else:
            pairs = [agree(a, b) for a in reps for b in E]
        ag = [p[0] for p in pairs if p[0] is not None]
        summ[s] = {
            "server": reps[0]["server"], "reps": len(reps), "total_s": tot, "step1_s": [r["step1_s"] for r in reps],
            "step2_s": [r["step2_s"] for r in reps], "gpu_s_held": held, "gpu_s_busy": busy, "to_step2": to2,
            "step2_prompt_tokens": pin, "step2_generated_tokens": gen, "prefix_hit": hit, "rows_failed": fail,
            "agreement_vs_E": ag, "agreement_rows": [p[1] for p in pairs],
        }
        rows.append(
            f"| {s} | {fmt(tot)} | {fmt(held)} | {fmt(busy)} | {fmt(to2, 0)} | {st.mean(pin) / 1000:.0f}k / {st.mean(gen) / 1000:.1f}k "
            f"| {st.mean(hit):.0%} | {fail} | {(f'{st.mean(ag):.0%} ({min(ag):.0%}-{max(ag):.0%})' if ag else '-')} |"
        )
    head = (
        "| setup | s per check | GPU-s held | GPU-s busy | step-2 rows | step-2 tokens read / written | prefix hits | rows failed (3 runs) | same label as E |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    )
    return head + "\n" + "\n".join(rows), summ


def pct(xs, q):
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def app_table():
    rows, summ = [], {}
    for f in sorted(R.parent.glob("*.json")):
        j = json.loads(f.read_text())
        runs = j.get("runs") or []
        for i, run in enumerate(runs, 1):
            items = run.get("assessments") or []
            tot = [a["total_s"] for a in items if a.get("total_s") is not None]
            if not tot:
                continue
            target = 90 if len(items) <= 5 else 180  # NFR1 (5 at once) / NFR2 (20 at once)
            servers = {}
            for a in items:
                for k, v in (a.get("endpoints") or {}).items():
                    servers[k] = servers.get(k, 0) + v
            failed = sum(a.get("rows_failed") or 0 for a in items)
            summ[f"{f.stem} run {i}"] = {"n": len(items), "p50": pct(tot, 0.5), "p95": pct(tot, 0.95), "max": max(tot),
                                         "under_target": sum(t <= target for t in tot), "rows_failed": failed, "servers": servers}
            rows.append(
                f"| {f.stem} run {i} | {len(items)} | {pct(tot, 0.5):.0f} | {pct(tot, 0.95):.0f} | {max(tot):.0f} | {target} | "
                f"{sum(t <= target for t in tot)} / {len(tot)} | {failed} | {', '.join(f'{k} {v}' for k, v in sorted(servers.items()))} |"
            )
    head = "| run | checks | p50 s | p95 s | max s | target s | within target | rows failed | rows by server |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    return head + "\n" + "\n".join(rows), summ


if __name__ == "__main__":
    t1, s1 = ablation_table(load_ablation())
    t2, s2 = app_table()
    print("## Ablation\n\n" + t1 + "\n\n## App runs\n\n" + t2)
    (R / "summary.json").write_text(json.dumps({"ablation": s1, "app": s2}, indent=1))
