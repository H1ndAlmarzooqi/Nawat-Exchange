"""Improvement round: brief-level folds on the training briefs, today's setup (I2) as the reference, fixes one at a time.

Usage (from the project folder):
  .venv/bin/python prompt_test/finetune/improve.py prep                 # improve/ folds + step-1 training data for F2, F3
  .venv/bin/python prompt_test/finetune/improve.py train <F2|F3>        # step-1 adapter for that fold (~18 min)
  .venv/bin/python prompt_test/finetune/improve.py step1 <F1|F2|F3>     # P(yes) for every fold row + threshold
  .venv/bin/python prompt_test/finetune/improve.py run <variant> <fold> # improve/<fold>/raw_<variant>.json
  .venv/bin/python prompt_test/finetune/improve.py report               # improve/results.json + results.md

Folds (whole briefs held out; each fold's step-1 adapter never saw its held-out briefs):
  F1 holds out B3, B6, B8   (reuses the fair-test adapter, threshold and I2 answers: same rows, same setup)
  F2 holds out B1, B2, B5
  F3 holds out B10, B11, B12, B13
Rows used as worked examples in I2's prompt are never scored. test_heldout.json (B4, B7, B9) is not read here.

Variants (step 2 runs only on rows step 1 keeps):
  base   I2 exactly: rules_v3 + 12 examples + thinking, greedy, on searched quotes (Qwen3-4B)
  moe    base with Qwen3-30B-A3B-4bit for step 2
  vote3  base, but 3 sampled answers (temp 0.6, top-p 0.95) generated as one batch; majority label wins
  rel    base model asked "does this part bear on the requirement?" (thinking off) after step 1; "no" -> no_bearing
Post-hoc rule, applied in the report to any variant (no extra model call):
  +ev    evidence check: a reusable/adaptable answer whose proof is not one of this part's own quotes
         (or the maturity line) becomes unknown.
"""
import json
import math
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
PT = HERE.parent
FAIR = HERE / "fair"
OUT = HERE / "improve"
sys.path.insert(0, str(PT))
sys.path.insert(0, str(PT.parent))
sys.path.insert(0, str(HERE))
from run_prompts import build_row, score, confusion_md  # noqa: E402
from model_check import LABELS, parse  # noqa: E402
import ft  # noqa: E402
from ft import MODEL, STEP1_RULES, write_jsonl, bears, brief  # noqa: E402
import fair  # noqa: E402
from fair import retrieve, p_yes, pick_threshold  # noqa: E402

MOE = "mlx-community/Qwen3-30B-A3B-4bit"
FOLDS = {"F1": {"B3", "B6", "B8"}, "F2": {"B1", "B2", "B5"}, "F3": {"B10", "B11", "B12", "B13"}}
EXTRA_EXAMPLES = {"B1-R4-P1-C1.3", "B5-R1-P4-C4.2"}
N_VAL = 60
SEED = 0
VOTES = 3

REL_RULES = """You decide whether one part of an existing AI system bears on one requirement of a new project.
Answer "no" when this part could not meet, fail or matter for this requirement: for example a vision model and a WhatsApp channel requirement, a search pipeline and a fraud-scoring requirement, or a measurement figure and a hosting requirement.
Answer "yes" when the part does real work of the kind the requirement asks about, or when the requirement is about the whole system (where it runs, scale, production status, connected systems) and the part does real work.
Answer with one word: yes or no."""


def all_rows():
    return json.loads((PT / "train.json").read_text()) + json.loads((PT / "dev100.json").read_text())


def examples():
    exs = json.loads((PT / "examples10.json").read_text())
    return exs + [r for r in all_rows() if r["row_id"] in EXTRA_EXAMPLES]


def fold_rows(fold):
    ex = {e["row_id"] for e in examples()}
    return [r for r in all_rows() if brief(r) in FOLDS[fold] and r["row_id"] not in ex]


def prep():
    rows = all_rows()
    info = {}
    for fold, held in FOLDS.items():
        d = OUT / fold
        d.mkdir(parents=True, exist_ok=True)
        test = fold_rows(fold)
        info[fold] = {"held_out": sorted(held), "rows": len(test), "mix": dict(Counter(r["gold_label"] for r in test))}
        if fold == "F1":
            continue  # adapter, threshold and I2 answers come from the fair-test round
        pool = [r for r in rows if brief(r) not in held]
        rng = random.Random(SEED)
        by = {l: [r for r in pool if r["gold_label"] == l] for l in LABELS}
        val = []
        for l in LABELS:
            rng.shuffle(by[l])
            val += by[l][:max(3, round(N_VAL * len(by[l]) / len(pool)))]
        vid = {r["row_id"] for r in val}
        tr = [r for r in pool if r["row_id"] not in vid]
        (d / "val.json").write_text(json.dumps(val, indent=1))
        bea = lambda r: {"messages": [{"role": "system", "content": STEP1_RULES}, {"role": "user", "content": build_row(r)},
                                      {"role": "assistant", "content": bears(r)}]}
        n_yes = sum(bears(r) == "yes" for r in tr)
        rep_yes = max(1, round((len(tr) - n_yes) / n_yes * 1.2))  # same balancing as the fair round
        tr_bb = [r for r in tr for _ in range(rep_yes if bears(r) == "yes" else 1)]
        random.Random(SEED).shuffle(tr_bb)
        write_jsonl(d / "data_bearing_bal/train.jsonl", [bea(r) for r in tr_bb])
        write_jsonl(d / "data_bearing_bal/valid.jsonl", [bea(r) for r in val])
        info[fold].update(train_rows=len(tr), val_rows=len(val), train_examples=len(tr_bb))
    (OUT / "folds.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def train(fold):
    ft.HERE = OUT / fold
    ft.TRAIN_CFG = {"bearing_bal": {"iters": 250, "data": "data_bearing_bal"}}
    ft.train("bearing_bal")


def load(model_id=MODEL, adapter=None):
    from mlx_lm import load as _load
    return _load(model_id, adapter_path=str(adapter) if adapter else None)


def step1(fold):
    rows = fold_rows(fold)
    if fold == "F1":
        h = json.loads((FAIR / "raw_H.json").read_text())
        thr = h["meta"]["threshold"]
        model, tok = load(adapter=FAIR / "adapters_bearing_bal")
        meta = dict(h["meta"], source="fair round")
    else:
        model, tok = load(adapter=OUT / fold / "adapters_bearing_bal")
        val = json.loads((OUT / fold / "val.json").read_text())
        vs = [(p_yes(model, tok, r), r["gold_label"] != "no_bearing") for r in val]
        thr = pick_threshold(vs)
        meta = {"threshold": round(thr, 4), "val_related_kept": f"{sum(p >= thr for p, g in vs if g)}/{sum(g for _, g in vs)}",
                "val_no_bearing_caught": f"{sum(p < thr for p, g in vs if not g)}/{sum(not g for _, g in vs)}"}
    out = {}
    for r in rows:
        t0 = time.perf_counter()
        py = p_yes(model, tok, r)
        out[r["row_id"]] = {"p_yes": py, "step1": "yes" if py >= thr else "no", "seconds": time.perf_counter() - t0}
    (OUT / fold / "step1.json").write_text(json.dumps({"meta": meta, "rows": out}, indent=1))
    print(fold, meta, f"kept {sum(o['step1'] == 'yes' for o in out.values())}/{len(out)}", flush=True)


def label_messages(row, rules, exs):
    msgs = [{"role": "system", "content": rules}]
    for ex in exs:
        msgs += [{"role": "user", "content": build_row(retrieve(ex))},
                 {"role": "assistant", "content": json.dumps({"label": ex["gold_label"], "evidence": ex["gold_evidence"]})}]
    msgs.append({"role": "user", "content": build_row(retrieve(row))})
    return msgs


def majority(parsed):
    ok = [p for p in parsed if p]
    if not ok:
        return None
    top = Counter(p["label"] for p in ok).most_common()
    best = top[0][0]  # ties: the first sample's label among the tied ones
    if len(top) > 1 and top[1][1] == top[0][1]:
        tied = {l for l, c in top if c == top[0][1]}
        best = next(p["label"] for p in ok if p["label"] in tied)
    return next(p for p in ok if p["label"] == best)


def run(variant, fold):
    rows = fold_rows(fold)
    d = OUT / fold
    s1 = json.loads((d / "step1.json").read_text())["rows"]
    if variant == "base" and fold == "F1":
        # the fair round already ran I2 on exactly these rows with this step 1: copy its answers, add step-1 time
        old = {o["row_id"]: o for o in json.loads((FAIR / "raw_I2.json").read_text())["rows"]}
        out = []
        for r in rows:
            o = dict(old[r["row_id"]])
            o["step2_seconds"] = o.pop("seconds")
            o["step1_seconds"] = s1[r["row_id"]]["seconds"]
            out.append(o)
        (d / "raw_base.json").write_text(json.dumps({"variant": variant, "fold": fold, "rows": out}, indent=1))
        return
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    model, tok = load(MOE if variant == "moe" else MODEL)
    part = d / f"raw_{variant}.partial.json"
    out = json.loads(part.read_text()) if part.exists() else []
    for i, row in enumerate(rows, 1):
        if i <= len(out):
            continue
        a = s1[row["row_id"]]
        o = {"row_id": row["row_id"], "p_yes": a["p_yes"], "step1": a["step1"], "step1_seconds": a["seconds"], "step2_seconds": 0.0}
        if a["step1"] == "yes" and variant == "rel":
            t0 = time.perf_counter()
            o["rel_p_yes"] = p_rel(model, tok, row)
            o["rel"] = "yes" if o["rel_p_yes"] >= 0.5 else "no"
            o["step1_seconds"] += time.perf_counter() - t0
        if a["step1"] == "no" or o.get("rel") == "no":
            o.update(raw="", parsed={"label": "no_bearing", "evidence": None})
        else:
            prompt = tok.apply_chat_template(label_messages(row, rules, exs), add_generation_prompt=True, tokenize=False, enable_thinking=True)
            t0 = time.perf_counter()
            if variant == "vote3":
                from mlx_lm import batch_generate
                ids = tok.encode(prompt, add_special_tokens=False)
                res = batch_generate(model, tok, [ids] * VOTES, max_tokens=1500,
                                     sampler=make_sampler(temp=0.6, top_p=0.95))
                o["raws"] = res.texts
                o["votes"] = [parse(t) for t in res.texts]
                o["parsed"] = majority(o["votes"])
            else:
                text = "".join(r.text for r in stream_generate(model, tok, prompt, max_tokens=1500, sampler=make_sampler(temp=0.0)))
                o.update(raw=text, parsed=parse(text))
            o["step2_seconds"] = time.perf_counter() - t0
        out.append(o)
        p = o["parsed"]
        print(f"{variant} {fold} {i}/{len(rows)} {row['row_id']} gold={row['gold_label']} step1={o['step1']} "
              f"pred={p['label'] if p else 'UNPARSEABLE'} {o['step1_seconds'] + o['step2_seconds']:.1f}s", flush=True)
        part.write_text(json.dumps(out))
    for o, row in zip(out, rows):
        o.update(gold_label=row["gold_label"], gold_evidence=row["gold_evidence"])
    (d / f"raw_{variant}.json").write_text(json.dumps({"variant": variant, "fold": fold,
                                                        "model": MOE if variant == "moe" else MODEL, "rows": out}, indent=1))
    part.unlink(missing_ok=True)


def p_rel(model, tok, row):
    import mlx.core as mx
    prompt = tok.apply_chat_template([{"role": "system", "content": REL_RULES}, {"role": "user", "content": build_row(row)}],
                                     add_generation_prompt=True, tokenize=False, enable_thinking=False)
    logits = model(mx.array(tok.encode(prompt, add_special_tokens=False))[None])[0, -1]
    y, n = logits[tok.encode("yes", add_special_tokens=False)[0]].item(), logits[tok.encode("no", add_special_tokens=False)[0]].item()
    return 1 / (1 + math.exp(n - y))


# ---------- report ----------

NAMES = {"base": "today's setup (I2)", "moe": "bigger MoE model in step 2", "vote3": "majority of 3 answers",
         "rel": "extra relevance check"}


def ev_check(rows, own):
    out = []
    for o in rows:
        o = dict(o)
        p = o["parsed"]
        if p and p["label"] in ("reusable", "adaptable") and p["evidence"] != "MATURITY" and p["evidence"] not in own[o["row_id"]]:
            o["parsed"] = {"label": "unknown", "evidence": None}
        out.append(o)
    return out


def summarise(rows):
    s = score([dict(r, seconds=r["step1_seconds"] + r["step2_seconds"]) for r in rows])
    secs = sorted(r["step1_seconds"] + r["step2_seconds"] for r in rows)
    s["mean_seconds_per_row"] = round(statistics.mean(secs), 2)
    s["p90_seconds_per_row"] = round(secs[int(0.9 * (len(secs) - 1))], 2)
    return s


def report():
    own = {r["row_id"]: set(r["part_passage_ids"]) for r in all_rows()}
    res = {}
    for v in NAMES:
        per = {f: json.loads((OUT / f / f"raw_{v}.json").read_text())["rows"] for f in FOLDS if (OUT / f / f"raw_{v}.json").exists()}
        if not per:
            continue
        for tag, fx in ((v, lambda rs: rs), (v + "+ev", lambda rs: ev_check(rs, own))):
            pooled = [r for f in per for r in fx(per[f])]
            res[tag] = {"folds": sorted(per), "pooled": summarise(pooled),
                        "per_fold": {f: summarise(fx(per[f]))["macro_f1"] for f in per}}
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    md = ["# Improvement round: brief-level folds on the training briefs", "",
          "Each fold's rows come from briefs its step-1 adapter never saw. Scores pool all fold rows. "
          "Seconds include step 1. '+ev' = evidence check applied after the answer (no extra time).", "",
          "| setup | folds | accuracy | macro-F1 | F1 per fold | no_bearing | reusable | adaptable | conflict | unknown | mean s/row | p90 s/row |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for tag, d in res.items():
        p, r = d["pooled"], d["pooled"]["recall_per_label"]
        name = NAMES[tag.split("+")[0]] + (" + evidence check" if tag.endswith("+ev") else "")
        md.append(f"| {name} | {', '.join(d['folds'])} | {p['accuracy_count']} | {p['macro_f1']} | "
                  f"{', '.join(f'{k} {x}' for k, x in d['per_fold'].items())} | {r['no_bearing']} | {r['reusable']} | {r['adaptable']} | "
                  f"{r['conflict']} | {r['unknown']} | {p['mean_seconds_per_row']} | {p['p90_seconds_per_row']} |")
    md += ["", "## Confusion tables (rows = gold, columns = predicted)", ""]
    for tag, d in res.items():
        md += [f"### {tag}", ""] + confusion_md(d["pooled"]["confusion"]) + [""]
    (OUT / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd in ("prep", "report"):
        {"prep": prep, "report": report}[cmd]()
    elif cmd in ("train", "step1"):
        {"train": train, "step1": step1}[cmd](sys.argv[2])
    else:
        run(sys.argv[2], sys.argv[3])
