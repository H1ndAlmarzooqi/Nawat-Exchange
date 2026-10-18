"""Week-1 model check: compare two local MLX models on check20.json.

Usage:
  .venv/bin/python model_check.py run <hf_model_id>   # writes raw_<name>.json
  .venv/bin/python model_check.py report              # writes results.json + results.md

Each model runs in its own process so peak-memory numbers don't mix.
"""
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "check20.json"
MODELS = ["mlx-community/Qwen3-4B-4bit", "mlx-community/Qwen3-30B-A3B-4bit"]
LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]

RUBRIC = """You judge whether one part of an existing system can serve one requirement of a new client brief.

Labels:
- no_bearing: the part has nothing to do with the requirement.
- reusable: the part meets the requirement as implemented, and a passage shows it.
- adaptable: the part can meet the requirement by changing configuration, data or integration, without changing the core model or architecture.
- conflict: the part contradicts a mandatory requirement, shown by a passage or by the system's maturity.
- unknown: a fact needed to decide is not stated.

Evidence: the id of the single best passage; "MATURITY" if the label rests on the system's maturity; null for unknown or no_bearing.

Answer with JSON only, no other text: {"label": "<one label>", "evidence": "<passage id>" | "MATURITY" | null}"""


def build_prompt(row):
    own = row["part_passage_ids"]
    order = own + [pid for pid in row["passages"] if pid not in own]
    lines = [
        f"Client brief: {row['brief_description']}",
        f"Requirement: {row['requirement']}",
        f"Mandatory: {'yes' if row['mandatory'] else 'no'}",
        f"System: {row['system']}",
        f"Maturity: {row['maturity']}",
        f"Part ({row['part_kind']}): {row['part_description']}",
        "",
        "Passages (this part's own passages first):",
    ]
    for pid in order:
        tag = " [this part]" if pid in own else ""
        lines.append(f"[{pid}]{tag} {row['passages'][pid]}")
    return RUBRIC + "\n\n" + "\n".join(lines)


def parse(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"\{.*?\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    label = str(obj.get("label", "")).strip().lower().replace(" ", "_").replace("-", "_")
    if label not in LABELS:
        return None
    ev = obj.get("evidence")
    if isinstance(ev, str) and ev.strip().lower() in ("", "null", "none"):
        ev = None
    return {"label": label, "evidence": ev}


def run(model_id):
    import mlx.core as mx
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler

    rows = json.loads(DATA.read_text())
    mx.reset_peak_memory()
    t0 = time.perf_counter()
    model, tok = load(model_id)
    load_s = time.perf_counter() - t0
    sampler = make_sampler(temp=0.0)  # greedy

    out = []
    for row in rows:
        msgs = [{"role": "user", "content": build_prompt(row)}]
        prompt = tok.apply_chat_template(
            msgs, add_generation_prompt=True, tokenize=False, enable_thinking=False
        )
        text, first, last = "", None, None
        start = time.perf_counter()
        for r in stream_generate(model, tok, prompt, max_tokens=200, sampler=sampler):
            if first is None:
                first = time.perf_counter() - start
            text += r.text
            last = r
        out.append({
            "row_id": row["row_id"],
            "raw": text,
            "parsed": parse(text),
            "ttft_s": first,
            "gen_tps": last.generation_tps,
            "gen_tokens": last.generation_tokens,
            "prompt_tokens": last.prompt_tokens,
            "gold_label": row["gold_label"],
            "gold_evidence": row["gold_evidence"],
        })
        print(row["row_id"], repr(text[:80]), flush=True)

    res = {"model": model_id, "load_s": load_s, "peak_mem_gb": mx.get_peak_memory() / 1e9, "rows": out}
    name = model_id.split("/")[-1]
    (HERE / f"raw_{name}.json").write_text(json.dumps(res, indent=1))


def summarise(res):
    rows = res["rows"]
    ok = [r for r in rows if r["parsed"]]
    correct = [r for r in ok if r["parsed"]["label"] == r["gold_label"]]
    per_label = {}
    for lab in LABELS:
        g = [r for r in rows if r["gold_label"] == lab]
        per_label[lab] = f"{sum(1 for r in g if r['parsed'] and r['parsed']['label'] == lab)}/{len(g)}"
    ev_rows = [r for r in rows if r["gold_evidence"]]
    ev_hit = sum(1 for r in ev_rows if r["parsed"] and r["parsed"]["evidence"] == r["gold_evidence"])
    return {
        "model": res["model"],
        "load_s": round(res["load_s"], 1),
        "median_ttft_s": round(statistics.median(r["ttft_s"] for r in rows), 3),
        "median_gen_tps": round(statistics.median(r["gen_tps"] for r in rows), 1),
        "peak_mem_gb": round(res["peak_mem_gb"], 2),
        "unparseable": len(rows) - len(ok),
        "accuracy": f"{len(correct)}/{len(rows)}",
        "accuracy_pct": round(100 * len(correct) / len(rows)),
        "per_label": per_label,
        "evidence_match": f"{ev_hit}/{len(ev_rows)}",
        "predicted": dict(Counter(r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE" for r in rows)),
    }


def report():
    raws = [json.loads((HERE / f"raw_{m.split('/')[-1]}.json").read_text()) for m in MODELS]
    summ = [summarise(r) for r in raws]
    (HERE / "results.json").write_text(json.dumps({"summary": summ, "runs": raws}, indent=1))
    md = ["# Week-1 model check (check20.json, 20 rows)", "",
          "| | " + " | ".join(s["model"].split("/")[-1] for s in summ) + " |",
          "|---|" + "---|" * len(summ)]
    for key, lab in [("load_s", "Load time (s)"), ("median_ttft_s", "Median time to first token (s)"),
                     ("median_gen_tps", "Median generation tokens/s"), ("peak_mem_gb", "Peak memory (GB)"),
                     ("unparseable", "Unparseable outputs"), ("accuracy", "Label accuracy"),
                     ("evidence_match", "Evidence match (rows with gold evidence)")]:
        md.append(f"| {lab} | " + " | ".join(str(s[key]) for s in summ) + " |")
    for lab in LABELS:
        md.append(f"| accuracy: {lab} | " + " | ".join(s["per_label"][lab] for s in summ) + " |")
    md += ["", "## Per-row predictions", "",
           "| row | gold | " + " | ".join(s["model"].split("/")[-1] for s in summ) + " |",
           "|---|---|" + "---|" * len(summ)]
    for i, r in enumerate(raws[0]["rows"]):
        cells = []
        for raw in raws:
            p = raw["rows"][i]["parsed"]
            cells.append(f"{p['label']} / {p['evidence']}" if p else "UNPARSEABLE")
        md.append(f"| {r['row_id']} | {r['gold_label']} / {r['gold_evidence']} | " + " | ".join(cells) + " |")
    (HERE / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        report()
