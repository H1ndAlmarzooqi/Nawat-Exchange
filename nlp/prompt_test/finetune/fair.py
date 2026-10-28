"""Fair-test round: same setups as ft.py, but scored on briefs the model never trained on.

Usage (from the project folder):
  .venv/bin/python prompt_test/finetune/fair.py prep                       # fair/ split + training data
  .venv/bin/python prompt_test/finetune/fair.py train <label|label_rag|bearing_bal>
  .venv/bin/python prompt_test/finetune/fair.py run <D|F|G2|H0|H>          # fair/raw_<setup>.json
  .venv/bin/python prompt_test/finetune/fair.py report                     # fair/results.json + results.md

Split: briefs B3, B6, B8 (all their rows from train.json and dev100.json) form fair_dev; the other 7 briefs
form fair_train. Rows used as worked examples in examples10.json are dropped from fair_dev, so D's
examples never come from a scored row. test_heldout.json (B4, B7, B9) stays untouched.
A stratified 60-row slice of fair_train is kept out of training: it picks the checkpoint and the step-1 threshold.

Setups (greedy, thinking off except D):
  D   rules_v2 + 10 examples + thinking, no training (last round's best prompt).
  F   LoRA label adapter, single step.
  G2  two-step: balanced yes/no adapter answers greedily; "no" -> no_bearing; else label adapter.
  H0  G2 with a lenient step 1: "no" only when P(yes) is below a threshold picked on the 60 validation rows
      (the largest threshold that still keeps >= 90% of related rows).
  H   H0 + quote search: step 2 sees only the part's own quotes plus the 2 other quotes that best match
      the requirement (BM25), using a label adapter trained on inputs trimmed the same way.
"""
import json
import math
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
PT = HERE.parent
OUT = HERE / "fair"
sys.path.insert(0, str(PT))
sys.path.insert(0, str(PT.parent))
sys.path.insert(0, str(HERE))
from run_prompts import RULES, build_row, score, confusion_md, messages as prompt_messages  # noqa: E402
from model_check import LABELS, parse  # noqa: E402
import ft  # noqa: E402
from ft import MODEL, FOUR, STEP1_RULES, COMMON_CFG, oversample, write_jsonl, label_target, bears, brief, gen, constrained_label  # noqa: E402

DEV_BRIEFS = {"B3", "B6", "B8"}
N_VAL = 60
TOP_OTHER = 2
MIN_RECALL = 0.9
SEED = 0
TRAIN_CFG = {
    "label": {"iters": 250, "data": "data_label"},
    "label_rag": {"iters": 250, "data": "data_label_rag"},
    "bearing_bal": {"iters": 250, "data": "data_bearing_bal"},
}


# ---------- quote search ----------

def _tok(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2]


def bm25(query, docs, k1=1.2, b=0.75):
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter(w for d in docs for w in set(d))
    out = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for w in set(query):
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
        out.append(s)
    return out


def retrieve(row):
    """Copy of row keeping the part's own quotes plus the TOP_OTHER best-matching other quotes."""
    own = row["part_passage_ids"]
    others = [p for p in row["passages"] if p not in own]
    sc = bm25(_tok(row["requirement"] + " " + row["part_description"]), [_tok(row["passages"][p]) for p in others])
    keep = set(own) | {p for _, p in sorted(zip(sc, others), key=lambda x: -x[0])[:TOP_OTHER]}
    r = dict(row)
    r["passages"] = {p: t for p, t in row["passages"].items() if p in keep}
    return r


# ---------- split + data ----------

def load_split(name):
    return json.loads((OUT / f"{name}.json").read_text())


def prep():
    rows = json.loads((PT / "train.json").read_text()) + json.loads((PT / "dev100.json").read_text())
    ex_ids = {e["row_id"] for e in json.loads((PT / "examples10.json").read_text())}
    dev = [r for r in rows if brief(r) in DEV_BRIEFS and r["row_id"] not in ex_ids]
    pool = [r for r in rows if brief(r) not in DEV_BRIEFS]
    # stratified validation slice
    rng = random.Random(SEED)
    by = {l: [r for r in pool if r["gold_label"] == l] for l in LABELS}
    val = []
    for l in LABELS:
        rng.shuffle(by[l])
        val += by[l][:max(3, round(N_VAL * len(by[l]) / len(pool)))]
    val_ids = {r["row_id"] for r in val}
    tr = [r for r in pool if r["row_id"] not in val_ids]
    OUT.mkdir(exist_ok=True)
    for name, part in (("fair_dev", dev), ("fair_train", tr), ("fair_val", val)):
        (OUT / f"{name}.json").write_text(json.dumps(part, indent=1))

    def lab(r, rag=False):
        x = retrieve(r) if rag else r
        return {"messages": [{"role": "system", "content": RULES}, {"role": "user", "content": build_row(x)},
                             {"role": "assistant", "content": label_target(r)}]}

    def bea(r):
        return {"messages": [{"role": "system", "content": STEP1_RULES}, {"role": "user", "content": build_row(r)},
                             {"role": "assistant", "content": bears(r)}]}

    tr_label, reps = oversample(tr)
    write_jsonl(OUT / "data_label/train.jsonl", [lab(r) for r in tr_label])
    write_jsonl(OUT / "data_label/valid.jsonl", [lab(r) for r in val])
    write_jsonl(OUT / "data_label_rag/train.jsonl", [lab(r, True) for r in tr_label])
    write_jsonl(OUT / "data_label_rag/valid.jsonl", [lab(r, True) for r in val])
    n_yes = sum(bears(r) == "yes" for r in tr)
    rep_yes = max(1, round((len(tr) - n_yes) / n_yes * 1.2))  # yes slightly outnumbers no, as in G2
    tr_bb = [r for r in tr for _ in range(rep_yes if bears(r) == "yes" else 1)]
    random.Random(SEED).shuffle(tr_bb)
    write_jsonl(OUT / "data_bearing_bal/train.jsonl", [bea(r) for r in tr_bb])
    write_jsonl(OUT / "data_bearing_bal/valid.jsonl", [bea(r) for r in val])

    ev = [r for r in tr + val if r["gold_evidence"] and r["gold_evidence"] != "MATURITY"]
    ev_dev = [r for r in dev if r["gold_evidence"] and r["gold_evidence"] != "MATURITY"]
    keep = lambda rs: f"{sum(r['gold_evidence'] in retrieve(r)['passages'] for r in rs)}/{len(rs)}"
    info = {"dev_briefs": sorted(DEV_BRIEFS), "fair_dev_rows": len(dev), "dropped_example_rows": sorted(ex_ids & {r['row_id'] for r in rows if brief(r) in DEV_BRIEFS}),
            "fair_train_rows": len(tr), "fair_val_rows": len(val),
            "train_briefs": sorted({brief(r) for r in tr}, key=lambda b: int(b[1:])),
            "fair_dev_mix": dict(Counter(r["gold_label"] for r in dev)),
            "fair_train_mix": dict(Counter(r["gold_label"] for r in tr)),
            "fair_val_mix": dict(Counter(r["gold_label"] for r in val)),
            "label_repeats": reps, "label_train_examples": len(tr_label),
            "bearing_bal_mix": dict(Counter(bears(r) for r in tr_bb)),
            "quotes_per_row_full": round(sum(len(r["passages"]) for r in dev) / len(dev), 2),
            "quotes_per_row_searched": round(sum(len(retrieve(r)["passages"]) for r in dev) / len(dev), 2),
            "search_keeps_gold_quote_train": keep(ev), "search_keeps_gold_quote_dev": keep(ev_dev)}
    (OUT / "data_info.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def train(kind):
    # reuse ft.train with this round's data and output folders
    ft.HERE = OUT
    ft.TRAIN_CFG = TRAIN_CFG
    ft.train(kind)


# ---------- inference ----------

def load_model(adapter=None):
    from mlx_lm import load
    return load(MODEL, adapter_path=str(OUT / adapter) if adapter else None)


def chat(tok, system, row):
    return tok.apply_chat_template([{"role": "system", "content": system}, {"role": "user", "content": build_row(row)}],
                                   add_generation_prompt=True, tokenize=False, enable_thinking=False)


def p_yes(model, tok, row):
    import mlx.core as mx
    ids = tok.encode(chat(tok, STEP1_RULES, row), add_special_tokens=False)
    logits = model(mx.array(ids)[None])[0, -1]
    y, n = logits[tok.encode("yes", add_special_tokens=False)[0]].item(), logits[tok.encode("no", add_special_tokens=False)[0]].item()
    return 1 / (1 + math.exp(n - y))


def pick_threshold(val_scores):
    """Largest t such that rows with P(yes) >= t keep >= MIN_RECALL of related validation rows."""
    rel = sorted(p for p, g in val_scores if g)
    k = math.floor(len(rel) * (1 - MIN_RECALL))  # number of related rows we may lose
    return rel[k]


def step2(model, tok, row, system):
    prompt = chat(tok, system, row)
    text = gen(model, tok, prompt, 200)
    p = parse(text)
    forced = False
    if not p or p["label"] not in FOUR:
        forced = True
        text = constrained_label(model, tok, prompt)
        p = parse(text)
    return text, p, forced


def log(setup, i, n, row, o):
    p = o["parsed"]
    s1 = f" step1={o['step1']}" if "step1" in o else ""
    print(f"{setup} {i}/{n} {row['row_id']} gold={row['gold_label']}{s1} "
          f"pred={p['label'] if p else 'UNPARSEABLE'} {o['seconds']:.1f}s", flush=True)


def run(setup):
    # I2_test: the locked setup I2, run once on test_heldout.json (briefs B4, B7, B9)
    test = setup.endswith("_test")
    rows = json.loads((PT / "test_heldout.json").read_text()) if test else load_split("fair_dev")
    out = []
    meta = {}
    if setup == "D":
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler
        model, tok = load_model()
        part = OUT / "raw_D.partial.json"  # D is slow: save after each row so a restart resumes
        out = json.loads(part.read_text()) if part.exists() else []
        for i, row in enumerate(rows, 1):
            if i <= len(out):
                continue
            prompt = tok.apply_chat_template(prompt_messages("D", row), add_generation_prompt=True, tokenize=False, enable_thinking=True)
            t0 = time.perf_counter()
            text = "".join(r.text for r in stream_generate(model, tok, prompt, max_tokens=1500, sampler=make_sampler(temp=0.0)))
            out.append({"row_id": row["row_id"], "raw": text, "parsed": parse(text), "seconds": time.perf_counter() - t0})
            log(setup, i, len(rows), row, out[-1])
            part.write_text(json.dumps(out))
    elif setup in ("I", "I2", "I2_test"):
        # I2: same as I with rules_v3 (sharper reusable/adaptable line) and 2 more adaptable examples from training briefs
        rules = (OUT / "rules_v3.txt").read_text().strip() if setup.startswith("I2") else RULES
        exs = json.loads((PT / "examples10.json").read_text())
        if setup.startswith("I2"):
            extra = {"B1-R4-P1-C1.3", "B5-R1-P4-C4.2"}
            exs += [r for r in load_split("fair_train") if r["row_id"] in extra]
        # H's step 1 (same adapter and threshold, read from raw_H.json), then D's prompt with thinking on searched quotes
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler
        h = json.loads((OUT / "raw_H.json").read_text())
        meta = h["meta"]
        step1 = {r["row_id"]: (r["p_yes"], r["step1"]) for r in h["rows"]}
        if test:  # same step-1 adapter and threshold as on the fair rows
            model, tok = load_model("adapters_bearing_bal")
            for r in rows:
                py = p_yes(model, tok, r)
                step1[r["row_id"]] = (py, "yes" if py >= meta["threshold"] else "no")
            del model
        model, tok = load_model()
        part = OUT / f"raw_{setup}.partial.json"
        out = json.loads(part.read_text()) if part.exists() else []
        for i, row in enumerate(rows, 1):
            if i <= len(out):
                continue
            py, s1 = step1[row["row_id"]]
            o = {"row_id": row["row_id"], "p_yes": py, "step1": s1}
            if s1 == "no":
                o.update(raw="", parsed={"label": "no_bearing", "evidence": None}, seconds=0.0)
            else:
                msgs = [{"role": "system", "content": rules}]
                for ex in exs:
                    msgs += [{"role": "user", "content": build_row(retrieve(ex))},
                             {"role": "assistant", "content": json.dumps({"label": ex["gold_label"], "evidence": ex["gold_evidence"]})}]
                msgs.append({"role": "user", "content": build_row(retrieve(row))})
                prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True)
                t0 = time.perf_counter()
                text = "".join(r.text for r in stream_generate(model, tok, prompt, max_tokens=1500, sampler=make_sampler(temp=0.0)))
                o.update(raw=text, parsed=parse(text), seconds=time.perf_counter() - t0)
            out.append(o)
            log(setup, i, len(rows), row, o)
            part.write_text(json.dumps(out))
    elif setup == "J":
        # no new model calls: D's answer, except take H's answer when H says adaptable (D's weakest label)
        d = {r["row_id"]: r for r in json.loads((OUT / "raw_D.json").read_text())["rows"]}
        h = {r["row_id"]: r for r in json.loads((OUT / "raw_H.json").read_text())["rows"]}
        for row in rows:
            a, b = d[row["row_id"]], h[row["row_id"]]
            pick = b if b["parsed"] and b["parsed"]["label"] == "adaptable" else a
            out.append({"row_id": row["row_id"], "from": "H" if pick is b else "D", "parsed": pick["parsed"],
                        "seconds": a["seconds"] + b["seconds"]})
    elif setup == "F":
        model, tok = load_model("adapters_label")
        for i, row in enumerate(rows, 1):
            t0 = time.perf_counter()
            text = gen(model, tok, chat(tok, RULES, row), 200)
            out.append({"row_id": row["row_id"], "raw": text, "parsed": parse(text), "seconds": time.perf_counter() - t0})
            log(setup, i, len(rows), row, out[-1])
    else:
        model, tok = load_model("adapters_bearing_bal")
        if setup in ("H0", "H"):
            val = load_split("fair_val")
            vs = [(p_yes(model, tok, r), r["gold_label"] != "no_bearing") for r in val]
            thr = pick_threshold(vs)
            meta = {"threshold": round(thr, 4), "val_related_kept": f"{sum(p >= thr for p, g in vs if g)}/{sum(g for _, g in vs)}",
                    "val_no_bearing_caught": f"{sum(p < thr for p, g in vs if not g)}/{sum(not g for _, g in vs)}"}
            print("step-1 threshold", meta, flush=True)
        for row in rows:
            t0 = time.perf_counter()
            if setup == "G2":
                raw1, b = ft.ask_bearing(model, tok, row)
                o = {"row_id": row["row_id"], "step1_raw": raw1, "step1": b}
            else:
                py = p_yes(model, tok, row)
                o = {"row_id": row["row_id"], "p_yes": py, "step1": "yes" if py >= meta["threshold"] else "no"}
            o["seconds"] = time.perf_counter() - t0
            out.append(o)
        del model
        model, tok = load_model("adapters_label_rag" if setup == "H" else "adapters_label")
        for i, (o, row) in enumerate(zip(out, rows), 1):
            if o["step1"] == "no":
                o.update(raw="", parsed={"label": "no_bearing", "evidence": None}, forced=False)
            else:
                t0 = time.perf_counter()
                text, p, forced = step2(model, tok, retrieve(row) if setup == "H" else row, RULES)
                o.update(raw=text, parsed=p, forced=forced)
                o["seconds"] += time.perf_counter() - t0
            log(setup, i, len(rows), row, o)
    for o, row in zip(out, rows):
        o.update(gold_label=row["gold_label"], gold_evidence=row["gold_evidence"])
    (OUT / f"raw_{setup}.json").write_text(json.dumps({"setup": setup, "model": MODEL, "meta": meta, "rows": out}, indent=1))


# ---------- report ----------

NAMES = {"D": "D rules + 10 examples + thinking (no training)", "F": "F trained model, one step",
         "G2": "G2 two steps, trained (last round's setup)", "H0": "H0 = G2 with lenient step 1",
         "H": "H = H0 + quote search", "I": "I = H's step 1, then D's prompt on searched quotes",
         "J": "J = D, but H's answer when H says adaptable",
         "I2": "I2 = I with sharper adaptable rule + 2 more adaptable examples"}
LEAKY = {"D": "49/100", "F": "41/100", "G2": "49/100"}


def report():
    info = json.loads((OUT / "data_info.json").read_text())
    res, metas = {}, {}
    for s in NAMES:
        p = OUT / f"raw_{s}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        rows, metas[s] = d["rows"], d.get("meta", {})
        res[s] = score(rows)
        if "step1" in rows[0]:
            gold_b = [r["gold_label"] != "no_bearing" for r in rows]
            res[s]["step1_recall_bears"] = f"{sum(1 for r, g in zip(rows, gold_b) if g and r['step1'] != 'no')}/{sum(gold_b)}"
            res[s]["step1_recall_no_bearing"] = f"{sum(1 for r, g in zip(rows, gold_b) if not g and r['step1'] == 'no')}/{len(rows) - sum(gold_b)}"
            res[s]["step2_label_forced"] = sum(r.get("forced", False) for r in rows)
            if "p_yes" in rows[0]:
                sweep = {}
                for t in (0.05, 0.1, 0.2, 0.3, 0.5):
                    sweep[t] = f"{sum(1 for r, g in zip(rows, gold_b) if g and r['p_yes'] >= t)}/{sum(gold_b)}"
                res[s]["step1_related_kept_by_threshold_dev"] = sweep
        res[s].update(metas[s])
    training = {k: json.loads((OUT / f"adapters_{k}/train_summary.json").read_text())
                for k in TRAIN_CFG if (OUT / f"adapters_{k}/train_summary.json").exists()}
    for t in training.values():
        t.pop("train_loss", None)
    best = sorted(res, key=lambda s: (-res[s]["macro_f1"], res[s]["median_seconds_per_row"]))[0] if res else None
    (OUT / "results.json").write_text(json.dumps({"model": MODEL, "split": "fair_dev", "best_on_fair_dev": best, "data": info,
                                                  "training": training, "fair_dev": res}, indent=1))
    n = info["fair_dev_rows"]
    md = [f"# Fair test: Qwen3-4B-4bit on {n} rows from briefs {', '.join(info['dev_briefs'])} (never trained on)", "",
          f"Training used only briefs {', '.join(info['train_briefs'])}. Label mix of the fair rows: {info['fair_dev_mix']}. "
          "Unlike dev100 this is not balanced, so macro-F1 matters more than accuracy.", "",
          "| setup | accuracy | macro-F1 | old leaky score (dev100) | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | median s/row | step 1 kept related |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, d in res.items():
        r = d["recall_per_label"]
        md.append(f"| {NAMES[s]} | {d['accuracy_count']} | {d['macro_f1']} | {LEAKY.get(s, '-')} | {r['no_bearing']} | {r['reusable']} | "
                  f"{r['adaptable']} | {r['conflict']} | {r['unknown']} | {d['evidence_match']} | {d['median_seconds_per_row']} | "
                  f"{d.get('step1_recall_bears', '-')} |")
    if best:
        md += ["", f"Best on the fair rows by macro-F1 (ties: faster): **{NAMES[best]}**", ""]
    for s in ("H0", "H", "I", "I2"):
        if s in metas and metas[s]:
            m = metas[s]
            md.append(f"- {s} step-1 threshold {m['threshold']} (picked on {info['fair_val_rows']} validation rows: kept {m['val_related_kept']} related, "
                      f"caught {m['val_no_bearing_caught']} no_bearing). On the fair rows: kept {res[s]['step1_recall_bears']} related, "
                      f"caught {res[s]['step1_recall_no_bearing']} no_bearing.")
    md += [f"- Quote search: {info['quotes_per_row_full']} quotes per row become {info['quotes_per_row_searched']}; the gold quote survives in "
           f"{info['search_keeps_gold_quote_dev']} fair rows that cite one ({info['search_keeps_gold_quote_train']} on training rows).",
           f"- Dropped from scoring because they are worked examples in D's prompt: {', '.join(info['dropped_example_rows']) or 'none'}.", "",
           "## Training", ""]
    for k, t in training.items():
        st = t["settings"]
        md.append(f"- {k}: {t['train_examples']} examples, LoRA rank {st['lora_parameters']['rank']}, {st['iters']} iterations, "
                  f"best checkpoint iter {t['best_iter']} (val loss {t['best_val_loss']}), {t['train_minutes']} min, peak {t['peak_memory_gb']} GB.")
    md += ["", "## Confusion tables (rows = gold, columns = predicted)", ""]
    for s, d in res.items():
        md += [f"### {NAMES[s]}", ""] + confusion_md(d["confusion"]) + [""]
    (OUT / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"prep": prep, "report": report}.get(cmd, lambda: (train if cmd == "train" else run)(sys.argv[2]))()
