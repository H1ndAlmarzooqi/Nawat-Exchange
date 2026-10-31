"""Experiment 3, step C (on the Mac): reads exp3_results.tgz copied back from the cluster and writes
results_exp3.md and results_exp3.json next to this file. Labels are parsed and scored with the same functions as the
Mac results (improve.parse, improve.score), and compared row by row with the Mac runs:
  B13: Experiment 1, v2 one row at a time (arch_exp1/results_v2_seq_1.json)
  G1/G2: the final comparison, v2 on the Mac (finetune/improve/final/raw_moe_G.json, macro-F1 0.526)

  .venv/bin/python prompt_test/arch_exp1/exp3/score.py
"""
import json
import statistics
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP1 = HERE.parent
FT = EXP1.parent / "finetune"
sys.path.insert(0, str(FT))
from improve import parse, score  # noqa: E402

R = HERE / "exp3" / "results"


def load(tag):
    p = R / f"{tag}.json"
    return json.loads(p.read_text()) if p.exists() else None


def labels(answers):
    out = {}
    for a in answers:
        if a["step1"] == "no":
            out[a["row_id"]] = "no_bearing"
        else:
            p = parse(a.get("raw", ""))
            out[a["row_id"]] = p["label"] if p else "UNPARSEABLE"
    return out


def agree(x, y):
    common = [k for k in x if k in y]
    return f"{sum(x[k] == y[k] for k in common)}/{len(common)}"


def main():
    tgz = HERE / "exp3_results.tgz"
    if tgz.exists():
        with tarfile.open(tgz) as t:
            try:
                t.extractall(HERE, filter="data")
            except TypeError:  # Python older than 3.11.4
                t.extractall(HERE)
    md = ["# Experiment 3: v2 on one A100 80 GB (gpu-02), vLLM 0.13.0", ""]
    js = {}

    # --- speed ---
    md += ["## Time per assessment (brief B13, 100 rows)", "",
           "| stage | setting | runs | assessments at once | per assessment p50 (s) | p95 (s) | max (s) | step 1 (s) | step 2 (s) | slowest step-2 row (s) | step-2 rows | generated tokens | tokens/s (all rows) | max-token hits |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    stages = [("s0_seq_nocache", "0", "one row at a time, no prefix caching"),
              ("s1_batch_nocache", "1", "rows together, no prefix caching"),
              ("s2_batch_cache", "2", "rows together + prefix caching"),
              ("load5", "load", "5 assessments at once"),
              ("load20", "load", "20 assessments at once"),
              ("inv_seq", "C", "batch-invariant mode, one row at a time"),
              ("inv_batch", "C", "batch-invariant mode, rows together")]
    for tag, st, name in stages:
        d = load(tag)
        if not d:
            md.append(f"| {st} | {name} | not run | | | | | | | | | | | |")
            continue
        for rep in d["reps"]:
            a = rep["assessments"]
            gen = sum(x["generated_tokens"] for x in a)
            md.append(f"| {st} | {name} | rep {rep['rep']} | {len(a)} | {rep['assessment_s_p50']} | {rep['assessment_s_p95']} | "
                      f"{rep['assessment_s_max']} | {round(statistics.mean(x['step1_s'] for x in a), 1)} | "
                      f"{round(statistics.mean(x['step2_s'] for x in a), 1)} | {round(max(x['slowest_step2_row_s'] for x in a), 1)} | "
                      f"{a[0]['rows_step2']} | {gen} | {round(gen / rep['wall_s'])} | {sum(x['hit_max_tokens'] for x in a)} |")
        js[tag] = [{k: v for k, v in rep.items() if k != "assessments"} for rep in d["reps"]]
    md.append("")
    md.append("Mac reference (Experiment 1, v2 one row at a time): 490 s per assessment.")
    md.append("")

    # --- prefix cache and memory ---
    md += ["## Prefix cache and GPU memory", ""]
    for tag in ("s2_batch_cache", "load5", "load20", "gate_g"):
        d = load(tag)
        if not d:
            continue
        for rep in d["reps"]:
            m = rep["metrics_delta"]
            hits = sum(v for k, v in m.items() if k.startswith("step2:") and "prefix_cache_hits" in k)
            qs = sum(v for k, v in m.items() if k.startswith("step2:") and "prefix_cache_queries" in k)
            md.append(f"- {tag} rep {rep['rep']}: step-2 prefix-cache hit rate {hits / qs:.0%} ({int(hits)}/{int(qs)} tokens); "
                      f"GPU memory {rep['gpu_memory']}" if qs else f"- {tag} rep {rep['rep']}: no prefix-cache counters; GPU memory {rep['gpu_memory']}")
    st = HERE / "exp3" / "results" / "startup_seconds.txt"
    if st.exists():
        md += ["", "Cold start (server launch to ready, seconds): " + "; ".join(st.read_text().split("\n")).strip("; ")]
    md.append("")

    # --- run 2: step-1 cutoff re-picked on the GPU ---
    cal = R / "calibration.json"
    if cal.exists():
        c = json.loads(cal.read_text())
        md += ["## Step-1 cutoff re-picked on the GPU (61 validation rows, same rule as the Mac: keep at least 90% of related rows)", "",
               f"- GPU cutoff {c['gpu_threshold']} (Mac cutoff {c['mac_threshold']}).",
               f"- With the GPU cutoff: related rows kept {c['val_related_kept']}, no-bearing rows caught {c['val_no_bearing_caught']}.",
               f"- With the Mac cutoff on GPU scores: related kept {c['val_related_kept_at_mac_threshold']}, no-bearing caught {c['val_no_bearing_caught_at_mac_threshold']}.",
               "- Mac, for reference (fair round): related kept 24/25, no-bearing caught 13/36.", ""]
        js["calibration"] = {k: v for k, v in c.items() if k != "rows"}

    # --- agreement with the Mac and between modes ---
    mac_b13 = {o["row_id"]: o for o in json.loads((EXP1 / "results_v2_seq_1.json").read_text())["rows"]}
    mac_b13_lab = {k: o["label"] for k, o in mac_b13.items()}
    md += ["## Same answers?", "", "| comparison | step-1 decisions same | final labels same | mean P(yes) difference | largest |", "|---|---|---|---|---|"]

    def cmp(name, gpu_ans, ref_lab, ref_p=None, ref_s1=None):
        g_lab = labels(gpu_ans)
        g_p = {a["row_id"]: a["p_yes"] for a in gpu_ans}
        g_s1 = {a["row_id"]: a["step1"] for a in gpu_ans}
        diffs = [abs(g_p[k] - ref_p[k]) for k in g_p if ref_p and k in ref_p and g_p[k] is not None and ref_p[k] is not None]
        md.append(f"| {name} | {agree(g_s1, ref_s1) if ref_s1 else ''} | {agree(g_lab, ref_lab)} | "
                  f"{round(statistics.mean(diffs), 3) if diffs else ''} | {round(max(diffs), 3) if diffs else ''} |")
        return g_lab

    s0 = load("s0_seq_nocache")
    if s0:
        a0 = s0["reps"][0]["assessments"][0]["answers"]
        lab0 = cmp("B13, GPU one at a time vs Mac one at a time", a0, mac_b13_lab,
                   {k: o["p_yes"] for k, o in mac_b13.items()}, {k: o["step1"] for k, o in mac_b13.items()})
        for tag in ("s1_batch_nocache", "s2_batch_cache"):
            d = load(tag)
            if d:
                for rep in d["reps"]:
                    cmp(f"B13, GPU {tag} rep {rep['rep']} vs GPU one at a time", rep["assessments"][0]["answers"], lab0,
                        {a["row_id"]: a["p_yes"] for a in a0}, {a["row_id"]: a["step1"] for a in a0})
    else:  # run 2 has no one-at-a-time stage: compare each prefix-caching run with the Mac and with its own first run
        d = load("s2_batch_cache")
        if d:
            a1 = d["reps"][0]["assessments"][0]["answers"]
            lab1 = labels(a1)
            for rep in d["reps"]:
                ans = rep["assessments"][0]["answers"]
                cmp(f"B13, GPU rows together rep {rep['rep']} vs Mac one at a time", ans, mac_b13_lab,
                    {k: o["p_yes"] for k, o in mac_b13.items()}, {k: o["step1"] for k, o in mac_b13.items()})
                if rep["rep"] > 1:
                    cmp(f"B13, GPU rows together rep {rep['rep']} vs rep 1", ans, lab1,
                        {a["row_id"]: a["p_yes"] for a in a1}, {a["row_id"]: a["step1"] for a in a1})
    iv = load("inv_seq")
    if iv:
        ai = iv["reps"][0]["assessments"][0]["answers"]
        labi = labels(ai)
        d = load("inv_batch")
        if d:
            for rep in d["reps"]:
                cmp(f"B13, batch-invariant: together rep {rep['rep']} vs one at a time", rep["assessments"][0]["answers"], labi,
                    {a["row_id"]: a["p_yes"] for a in ai}, {a["row_id"]: a["step1"] for a in ai})

    # --- release-gate quality ---
    g = load("gate_g")
    if g:
        gold = {r["row_id"]: r for r in json.loads((FT / "gate_G1G2.json").read_text())}
        mac = json.loads((FT / "improve" / "final" / "raw_moe_G.json").read_text())["rows"]
        ans = g["reps"][0]["assessments"][0]["answers"]
        rows = []
        for a in ans:
            p = {"label": "no_bearing", "evidence": None} if a["step1"] == "no" else parse(a.get("raw", ""))
            rows.append({"row_id": a["row_id"], "gold_label": gold[a["row_id"]]["gold_label"],
                         "gold_evidence": gold[a["row_id"]]["gold_evidence"], "p_yes": a["p_yes"], "step1": a["step1"],
                         "raw": a.get("raw", ""), "parsed": p, "gen_tokens": a.get("gen_tokens", 0),
                         "seconds": a["step1_s"] + a.get("step2_s", 0)})
        sg = score(rows)
        sm = score([dict(r, seconds=r.get("step1_seconds", 0) + r.get("step2_seconds", 0)) for r in mac])
        mac_lab = {r["row_id"]: (r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE") for r in mac}
        cmp("G1/G2, GPU rows together vs Mac one at a time", ans, mac_lab, {r["row_id"]: r["p_yes"] for r in mac},
            {r["row_id"]: r["step1"] for r in mac})
        md += ["", "## Release-gate check 3 (hardware equivalence) on G1/G2, 115 rows", "",
               "| run | macro-F1 | accuracy | conflicts caught | recall per label |", "|---|---|---|---|---|"]
        for name, s in (("Mac, v2 one at a time (final comparison)", sm), ("GPU, v2 rows together", sg)):
            md.append(f"| {name} | {s['macro_f1']} | {s['accuracy_count']} | {s['recall_per_label']['conflict']} | "
                      f"{', '.join(f'{k} {v}' for k, v in s['recall_per_label'].items())} |")
        rule = (sg["macro_f1"] >= sm["macro_f1"] - 0.02)
        cg, cm = (int(str(x["recall_per_label"]["conflict"]).split("/")[0]) for x in (sg, sm))
        md += ["", f"Conflict part: {'PASS' if cg >= cm - 1 else 'FAIL'} ({cg} vs {cm} caught)."]
        md += ["", f"Rule (Section J.3, check 3): macro-F1 no more than 0.02 below the Mac and at most 1 fewer conflict caught. "
               f"Macro-F1 part: {'PASS' if rule else 'FAIL'} ({sg['macro_f1']} vs {sm['macro_f1']}). Conflict part: compare the two conflict cells above."]
        js["gate"] = {"gpu": {k: v for k, v in sg.items() if k != "confusion"}, "mac": {k: v for k, v in sm.items() if k != "confusion"}}
    (HERE / "results_exp3.md").write_text("\n".join(md) + "\n")
    (HERE / "results_exp3.json").write_text(json.dumps(js, indent=1, default=str))
    print("\n".join(md))


if __name__ == "__main__":
    main()
