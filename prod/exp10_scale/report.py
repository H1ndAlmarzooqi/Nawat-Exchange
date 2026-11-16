"""Tables for RESULTS.md from Experiment 10's raw files (results/). Standard library only.

    python3 prod/exp10_scale/report.py [results dir]

1. time per check by setup and load (from tools/load_test.py JSON)
2. where step 2's time goes (vLLM prefill vs decode counters, vllm_metrics.py)
3. do the answers change between setups (labels of B13 run alone, same rows, pairwise)
4. Mac overflow (checks the autoscaler sent to the Mac)

Failed rows are split by reason when results/row_failures.csv exists (assessment_id, failure, rows; exported from
row_result): "transport" = no model server answered (the SSH tunnel / kubectl port-forward dropped the connection),
"model" = anything else (mostly step 2 hitting the 1,500-token limit). A run of more than one check with transport
failures is marked: its rows that failed skipped step 2, so its times are not valid GPU timings.
"""

import csv
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vllm_metrics import diff  # noqa: E402

R = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "results")
SETUP = {
    "A": "1 card, both models",
    "B": "1 model per card",
    "C": "step 2 split over 2 cards (TP=2)",
    "Cnbi": "TP=2, batch-invariant off",
    "D": "TP=2 + speculative decoding",
    "E": "TP=2, NodePort access (rerun)",
    "Dnbi": "TP=2 + spec. dec., batch-invariant off",
}


def failure_kinds():
    """{assessment_id: (transport rows, model rows)} from row_failures.csv, or {} if it is missing."""
    f = R / "row_failures.csv"
    out = {}
    if not f.exists():
        return out
    for r in csv.DictReader(f.open()):
        t, m = out.get(int(r["assessment_id"]), (0, 0))
        if "no model server answered" in r["failure"]:
            t += int(r["rows"])
        else:
            m += int(r["rows"])
        out[int(r["assessment_id"])] = (t, m)
    return out


KINDS = failure_kinds()


def setup_and_workers(tag):
    head = tag.split("_")[0]
    letters = head.rstrip("0123456789")
    workers = head[len(letters) :] or {"A": "4"}.get(letters, "8")
    return SETUP.get(letters, letters), workers


def loads():
    out = []
    for f in sorted(R.glob("*.json")):
        if f.name.startswith("m_"):
            continue
        d = json.loads(f.read_text())
        out.append(d)
    return out


def table_times(data):
    print(
        "| run | setup | max workers | at once | done / failed | p50 s | p95 s | wait p50 s | step 2 p50 s | checks/min "
        "| rows gpu/mac/failed | failed: transport / model | valid GPU timing? |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for d in data:
        setup, w = setup_and_workers(d["tag"])
        for run in d["runs"]:
            s = run["summary"]
            e = s["endpoints"]
            rate = round(s["n"] / s["wall_s"] * 60, 1) if s["wall_s"] else None
            t = sum(KINDS.get(a["assessment_id"], (0, 0))[0] for a in run["assessments"])
            m = sum(KINDS.get(a["assessment_id"], (0, 0))[1] for a in run["assessments"])
            kinds = f"{t} / {m}" if KINDS else "n/a"
            valid = "yes"
            if t and d["n"] > 1:
                valid = "NO: limited by the access path (kubectl port-forward or SSH tunnel), not valid GPU timing"
            elif e.get("mac"):
                valid = "mixed GPU + Mac (auto mode)"
            if "cancelled" in s.get("other", []):
                valid = "partial (stopped, rest cancelled)"
            print(
                f"| {d['tag']} {run['run']} | {setup} | {w} | {d['n']} | {s['draft']} / {s['failed']} | "
                f"{s['total_p50_s']} | {s['total_p95_s']} | {s['wait_p50_s']} | {s['step2_p50_s']} | {rate} | "
                f"{e.get('gpu', 0)} / {e.get('mac', 0)} / {s['rows_failed']} | {kinds} | {valid} |"
            )


def table_vllm(data):
    print("| run | step-2 requests | tokens written per row | prefix-cache hits | prefill s | decode s | decode share | spec. acceptance |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for d in data:
        a, b = R / f"m_{d['tag']}_before.json", R / f"m_{d['tag']}_after.json"
        if not (a.exists() and b.exists()):
            continue
        x = diff(json.loads(a.read_text()), json.loads(b.read_text()))
        print(
            f"| {d['tag']} | {x['requests']:.0f} | {x['generated_per_request']} | {x['prefix_cache_hit_share']} | {x['prefill_s_sum']} | "
            f"{x['decode_s_sum']} | {x['decode_share_of_model_time']} | {x['spec_acceptance']} |"
        )


def labels_of(assessment):
    return {r["row_key"]: r["label"] for r in assessment.get("rows", []) if r["status"] == "ok"}


def table_agreement(data):
    singles = {}
    for d in data:
        if d["tag"].endswith("_single"):
            singles[d["tag"]] = [labels_of(r["assessments"][0]) for r in d["runs"] if r["assessments"][0]["status"] == "draft"]
    print("| compared | pairs | same final label (rows both answered) |")
    print("| --- | --- | --- |")
    tags = sorted(singles)
    for t1, t2 in itertools.combinations_with_replacement(tags, 2):
        pairs = itertools.combinations(singles[t1], 2) if t1 == t2 else itertools.product(singles[t1], singles[t2])
        shares = []
        for x, y in pairs:
            common = set(x) & set(y)
            if common:
                shares.append(sum(x[k] == y[k] for k in common) / len(common))
        if shares:
            print(f"| {t1} vs {t2} | {len(shares)} | {min(shares):.0%} to {max(shares):.0%} (mean {sum(shares) / len(shares):.0%}) |")


def table_overflow(data):
    print("| run | checks | sent to the Mac | their total s | GPU checks' p50 s |")
    print("| --- | --- | --- | --- | --- |")
    for d in data:
        for run in d["runs"]:
            mac = [a for a in run["assessments"] if a.get("backend") == "mac"]
            if not mac:
                continue
            gpu = sorted(a["total_s"] for a in run["assessments"] if a.get("backend") != "mac" and a["total_s"] is not None)
            print(
                f"| {d['tag']} | {len(run['assessments'])} | {len(mac)} | {', '.join(str(round(a['total_s'] or 0)) for a in mac)} | "
                f"{gpu[len(gpu) // 2] if gpu else None:.0f} |"
            )


if __name__ == "__main__":
    data = loads()
    for title, fn in [
        ("Time per check", table_times),
        ("Where step 2's time goes (vLLM counters)", table_vllm),
        ("Same answers between setups? (B13 alone, 3 runs each)", table_agreement),
        ("Mac overflow", table_overflow),
    ]:
        print(f"\n### {title}\n")
        fn(data)
