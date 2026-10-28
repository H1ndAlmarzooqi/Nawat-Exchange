"""Fine-tuned cross-encoder arm of the NLP comparison (proposal: "fine-tuned cross-encoder vs one prompted small language model").

Same rows as the prompted Qwen3-4B setup: settings are fixed on the three brief-level folds of the training briefs
(F1 = B3, B6, B8; F2 = B1, B2, B5; F3 = B10-B13, as in prompt_test/finetune/improve.py), then one run on the held-out
briefs B4, B7, B9 (test_heldout.json, 163 rows), the set where the frozen Qwen3-4B setup scored 0.472.

Two small cross-encoders, both reading (requirement, part of an existing system) as one text pair:
  label model     5-way classifier: no_bearing / reusable / adaptable / conflict / unknown
  evidence model  scores (requirement, one quote) pairs; for reusable / adaptable / conflict the top quote is the evidence

Usage (from the project folder, e.g. ~/Desktop/NLP/Project):
  .venv-ce/bin/python crossenc/cross_encoder.py grid      # every base model x learning rate on F1-F3, every epoch scored
  .venv-ce/bin/python crossenc/cross_encoder.py seeds     # chosen setting with 3 seeds + evidence model, on F1-F3
  .venv-ce/bin/python crossenc/cross_encoder.py final     # train on all 752 training rows, score ONCE on B4/B7/B9
  .venv-ce/bin/python crossenc/cross_encoder.py report    # results.md (folds, final, majority baseline, Qwen3-4B side by side)
Options: --data DIR (default prompt_test), --out DIR (default crossenc/out), --compare "NAME=FILE" (raw answers of a
prompted model on B4/B7/B9, repeatable: Qwen3-4B and the MoE go side by side, with a paired test), --quick (tiny run for testing the code).
"""
import argparse
import json
import math
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]
WITH_EVIDENCE = {"reusable", "adaptable", "conflict"}
FOLDS = {"F1": {"B3", "B6", "B8"}, "F2": {"B1", "B2", "B5"}, "F3": {"B10", "B11", "B12", "B13"}}
EXTRA_EXAMPLES = {"B1-R4-P1-C1.3", "B5-R1-P4-C4.2"}  # extra worked examples in the Qwen prompt, never scored
# Grid: two base models, two learning rates each, up to EPOCHS epochs (every epoch is scored on the folds)
GRID = {
    "cross-encoder/ms-marco-MiniLM-L-12-v2": [3e-5, 6e-5],  # 33M, already trained as a passage re-ranker (Nogueira & Cho)
    "BAAI/bge-reranker-base": [2e-5, 4e-5],               # 278M (XLM-RoBERTa), trained as a re-ranker, multilingual
}
# microsoft/deberta-v3-base was in the grid first; on MPS its loss went NaN (F2, F3) or it never left all-no_bearing (F1),
# at ~40 min per job, so it was replaced before any setting was chosen. Its partial jobs stay in grid.json (incomplete, unused).
EPOCHS = 10
EV_EPOCHS = 4
BATCH = 16
MAX_LEN = 512
SEEDS = [0, 1, 2]


def brief(r):
    return r["row_id"].split("-")[0]


# ---------- data ----------

def load_data(data):
    train = json.loads((data / "train.json").read_text()) + json.loads((data / "dev100.json").read_text())
    test = json.loads((data / "test_heldout.json").read_text())
    ex = {e["row_id"] for e in json.loads((data / "examples10.json").read_text())} | EXTRA_EXAMPLES
    return train, test, ex


def system_name(r):
    return r["system"].split("·", 1)[-1].strip()  # drop the profile id (P1 ...) so the model cannot key on it


def pair_text(r):
    a = (f"Project: {r['brief_description']} Requirement ({'mandatory' if r['mandatory'] else 'optional'}): "
         f"{r['requirement']}")
    own = [q for q in r["part_passage_ids"] if q in r["passages"]]
    other = [q for q in r["passages"] if q not in own]
    b = (f"System: {system_name(r)}. Maturity: {r['maturity']}. Part ({r['part_kind']}): {r['part_description']}. "
         f"Part quotes: " + " ".join(f"[{q}] {r['passages'][q]}" for q in own) +
         " Other quotes from this system: " + " ".join(f"[{q}] {r['passages'][q]}" for q in other))
    return a, b


def candidates(r):
    """Evidence candidates: every quote of the system plus the maturity line (gold evidence can be MATURITY)."""
    c = [(q, t) for q, t in r["passages"].items()]
    return c + [("MATURITY", f"The system is {r['maturity']}.")]


def ev_query(r):
    return f"Requirement ({'mandatory' if r['mandatory'] else 'optional'}): {r['requirement']}"


# ---------- model ----------

def device():
    import torch
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def build(base, n_labels):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(base)
    model = AutoModelForSequenceClassification.from_pretrained(base, num_labels=n_labels, ignore_mismatched_sizes=True)
    return tok, model.float()  # some checkpoints (DeBERTa-v3) load in half precision; train in float32


def free_memory():
    import gc
    import torch
    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()


def batches(items, size, shuffle, rng):
    idx = list(range(len(items)))
    if shuffle:
        rng.shuffle(idx)
    for i in range(0, len(idx), size):
        yield [items[j] for j in idx[i:i + size]]


def encode(tok, pairs, dev):
    enc = tok([a for a, _ in pairs], [b for _, b in pairs], truncation="only_second", max_length=MAX_LEN,
              padding=True, return_tensors="pt")
    return {k: v.to(dev) for k, v in enc.items()}


def class_weights(labels, n):
    """Inverse square-root frequency, mean 1: rare labels count more without swamping no_bearing."""
    c = Counter(labels)
    w = [1 / math.sqrt(c.get(i, 1)) for i in range(n)]
    m = sum(w) / n
    return [x / m for x in w]


def set_seed(seed):
    import numpy as np
    import torch
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def train_loop(tok, model, examples, lr, epochs, seed, weights=None, on_epoch=None):
    """examples: list of ((text_a, text_b), label_index). on_epoch(epoch, model) is called after every epoch."""
    import torch
    from transformers import get_linear_schedule_with_warmup
    set_seed(seed)
    dev = device()
    model.to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    steps = epochs * math.ceil(len(examples) / BATCH)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    loss_fn = torch.nn.CrossEntropyLoss(weight=torch.tensor(weights, device=dev) if weights else None)
    rng = random.Random(seed)
    for ep in range(1, epochs + 1):
        model.train()
        t0, tot = time.perf_counter(), 0.0
        for b in batches(examples, BATCH, True, rng):
            enc = encode(tok, [p for p, _ in b], dev)
            loss = loss_fn(model(**enc).logits, torch.tensor([y for _, y in b], device=dev))
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            tot += loss.item() * len(b)
        print(f"  epoch {ep}/{epochs} loss {tot / len(examples):.4f} {time.perf_counter() - t0:.0f}s", flush=True)
        if math.isnan(tot):
            print("  WARNING: loss is NaN, this run learns nothing", flush=True)
        if on_epoch:
            on_epoch(ep, model)


def predict_probs(tok, model, rows, timed=False):
    """Label probabilities per row. timed=True runs one row at a time and records seconds (the per-row cost)."""
    import torch
    dev = device()
    model.eval()
    out, secs = [], []
    with torch.no_grad():
        for b in batches(rows, 1 if timed else 32, False, None):
            t0 = time.perf_counter()
            p = torch.softmax(model(**encode(tok, [pair_text(r) for r in b], dev)).logits.float(), -1).cpu().tolist()
            if timed:
                secs.append(time.perf_counter() - t0)
            out += p
    return out, secs


def ev_examples(rows):
    ex = []
    for r in rows:
        if r["gold_label"] in WITH_EVIDENCE and r.get("gold_evidence"):
            for q, t in candidates(r):
                ex.append(((ev_query(r), t), int(q == r["gold_evidence"])))
    return ex


def pick_evidence(tok, model, rows):
    import torch
    dev = device()
    model.eval()
    out, secs = {}, {}
    with torch.no_grad():
        for r in rows:
            c = candidates(r)
            t0 = time.perf_counter()
            logits = model(**encode(tok, [(ev_query(r), t) for _, t in c], dev)).logits.float()
            s = (logits[:, 1] - logits[:, 0]).cpu().tolist()
            secs[r["row_id"]] = time.perf_counter() - t0
            out[r["row_id"]] = c[max(range(len(c)), key=lambda i: s[i])][0]
    return out, secs


# ---------- scoring (same definitions as the Qwen runs: macro-F1 over the 5 labels) ----------

def score(rows):
    """rows: dicts with gold_label, gold_evidence, parsed {label, evidence}. Mirrors run_prompts.score's main numbers."""
    conf = {g: Counter() for g in LABELS}
    for r in rows:
        conf[r["gold_label"]][r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE"] += 1
    f1s, rec = {}, {}
    for l in LABELS:
        tp = conf[l][l]
        fp = sum(conf[g][l] for g in LABELS if g != l)
        fn = sum(conf[l].values()) - tp
        p = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1s[l] = 2 * p * rc / (p + rc) if p + rc else 0.0
        rec[l] = f"{tp}/{tp + fn}"
    ev_rows = [r for r in rows if r["gold_label"] in WITH_EVIDENCE and r.get("gold_evidence")]
    ev_ok = sum(1 for r in ev_rows if r["parsed"] and r["parsed"]["label"] == r["gold_label"]
                and r["parsed"].get("evidence") == r["gold_evidence"])
    return {"rows": len(rows), "accuracy_count": f"{sum(conf[l][l] for l in LABELS)}/{len(rows)}",
            "macro_f1": round(statistics.mean(f1s.values()), 3),
            "balanced_accuracy": round(statistics.mean(conf[l][l] / max(1, sum(conf[l].values())) for l in LABELS), 3),
            "f1_per_label": {l: round(v, 3) for l, v in f1s.items()}, "recall_per_label": rec,
            "evidence_right_with_right_label": f"{ev_ok}/{len(ev_rows)}",
            "confusion": {g: dict(conf[g]) for g in LABELS}}


def as_rows(rows, probs, evidence=None, secs=None):
    out = []
    for i, r in enumerate(rows):
        lab = LABELS[max(range(len(LABELS)), key=lambda j: probs[i][j])]
        ev = evidence.get(r["row_id"]) if evidence and lab in WITH_EVIDENCE else None
        out.append({"row_id": r["row_id"], "gold_label": r["gold_label"], "gold_evidence": r.get("gold_evidence"),
                    "parsed": {"label": lab, "evidence": ev}, "probs": [round(x, 4) for x in probs[i]],
                    "seconds": secs[i] if secs else None})
    return out


def majority_rows(train, rows):
    lab = Counter(r["gold_label"] for r in train).most_common(1)[0][0]
    return [{"row_id": r["row_id"], "gold_label": r["gold_label"], "gold_evidence": r.get("gold_evidence"),
             "parsed": {"label": lab, "evidence": None}} for r in rows]


# ---------- commands ----------

def fold_split(train, ex, fold):
    tr = [r for r in train if brief(r) not in FOLDS[fold]]
    te = [r for r in train if brief(r) in FOLDS[fold] and r["row_id"] not in ex]
    return tr, te


def grid(a):
    train, _, ex = load_data(a.data)
    path = a.out / "grid.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    for base, lrs in GRID.items():
        for lr in lrs:
            for fold in FOLDS:
                key = f"{base}|{lr}|{fold}"
                if key in res:
                    continue
                tr, te = fold_split(train, ex, fold)
                print(f"{key}: train {len(tr)} rows, score {len(te)}", flush=True)
                tok, model = build(base, len(LABELS))
                exs = [(pair_text(r), LABELS.index(r["gold_label"])) for r in tr]
                per_epoch = {}

                def on_epoch(ep, m):
                    probs, _ = predict_probs(tok, m, te)
                    per_epoch[ep] = as_rows(te, probs)
                    print(f"    {fold} epoch {ep} macro-F1 {score(per_epoch[ep])['macro_f1']}", flush=True)

                t0 = time.perf_counter()
                train_loop(tok, model, exs, lr, a.epochs, SEEDS[0], class_weights([y for _, y in exs], len(LABELS)), on_epoch)
                res[key] = {"train_seconds": round(time.perf_counter() - t0), "epochs": per_epoch}
                path.write_text(json.dumps(res))
                del model
                free_memory()
    summary = grid_summary(res)
    (a.out / "grid_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary["chosen"], indent=1))


def grid_summary(res):
    """Pooled macro-F1 over all fold rows for every (base, lr, epoch); the best pooled score is the chosen setting."""
    table = {}
    for key, v in res.items():
        base, lr, fold = key.split("|")
        for ep, rows in v["epochs"].items():
            table.setdefault((base, lr, int(ep)), {})[fold] = rows
    out = []
    for (base, lr, ep), per in table.items():
        if len(per) < len(FOLDS):
            continue
        out.append({"base": base, "lr": float(lr), "epochs": ep,
                    "pooled_macro_f1": score([r for f in per for r in per[f]])["macro_f1"],
                    "per_fold": {f: score(per[f])["macro_f1"] for f in sorted(per)}})
    out.sort(key=lambda d: (-d["pooled_macro_f1"], d["epochs"]))
    return {"chosen": out[0] if out else None, "all": out}


def chosen(a):
    s = json.loads((a.out / "grid_summary.json").read_text())["chosen"]
    return s["base"], s["lr"], s["epochs"]


def train_label(base, lr, epochs, rows, seed):
    tok, model = build(base, len(LABELS))
    exs = [(pair_text(r), LABELS.index(r["gold_label"])) for r in rows]
    train_loop(tok, model, exs, lr, epochs, seed, class_weights([y for _, y in exs], len(LABELS)))
    return tok, model


def train_evidence(base, lr, rows):
    tok, model = build(base, 2)
    train_loop(tok, model, ev_examples(rows), lr, EV_EPOCHS, SEEDS[0], None)
    return tok, model


def run_setting(base, lr, epochs, tr, te, timed):
    """3 seeds (averaged probabilities) + evidence model. Returns per-seed rows, averaged rows, timing."""
    seed_probs, per_seed, label_secs = [], {}, None
    for s in SEEDS:
        tok, model = train_label(base, lr, epochs, tr, s)
        probs, secs = predict_probs(tok, model, te, timed=timed and s == SEEDS[0])
        label_secs = label_secs or secs
        seed_probs.append(probs)
        per_seed[s] = as_rows(te, probs)
        del model
        free_memory()
    avg = [[statistics.mean(p[i][j] for p in seed_probs) for j in range(len(LABELS))] for i in range(len(te))]
    etok, emodel = train_evidence(base, lr, tr)
    evidence, ev_secs = pick_evidence(etok, emodel, te)
    rows = as_rows(te, avg, evidence)
    if timed:
        for r, s in zip(rows, label_secs):
            # one row costs 3 label passes (one per seed) + the evidence pass when the label needs evidence
            r["seconds"] = 3 * s + (ev_secs[r["row_id"]] if r["parsed"]["label"] in WITH_EVIDENCE else 0.0)
    return per_seed, rows


def seeds(a):
    train, _, ex = load_data(a.data)
    base, lr, epochs = chosen(a)
    out = {"setting": {"base": base, "lr": lr, "epochs": epochs, "seeds": SEEDS}, "folds": {}}
    for fold in FOLDS:
        tr, te = fold_split(train, ex, fold)
        print(f"{fold}: {base} lr {lr} {epochs} epochs, seeds {SEEDS}", flush=True)
        per_seed, rows = run_setting(base, lr, epochs, tr, te, timed=a.quick)  # quick: also exercise the timed path
        out["folds"][fold] = {"per_seed": per_seed, "averaged": rows, "majority": majority_rows(tr, te)}
        print(fold, "averaged macro-F1", score(rows)["macro_f1"], flush=True)
    (a.out / "seeds.json").write_text(json.dumps(out))


def final(a):
    path = a.out / "final.json"
    if path.exists() and not a.force:
        sys.exit(f"{path} exists: the held-out briefs are scored once. Use report to see the result.")
    train, test, _ = load_data(a.data)
    assert not {brief(r) for r in test} & {brief(r) for r in train}, "held-out briefs leaked into training"
    base, lr, epochs = chosen(a)
    print(f"final: {base} lr {lr} {epochs} epochs, seeds {SEEDS}, train {len(train)} rows, test {len(test)} rows", flush=True)
    t0 = time.perf_counter()
    per_seed, rows = run_setting(base, lr, epochs, train, test, timed=True)
    import resource, torch, transformers
    mem = {"peak_process_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 2**10))}
    if torch.backends.mps.is_available():
        mem["mps_driver_allocated_mb_at_end"] = round(torch.mps.driver_allocated_memory() / 2**20)
    path.write_text(json.dumps({"setting": {"base": base, "lr": lr, "epochs": epochs, "seeds": SEEDS}, "memory": mem,
                                "device": str(device()), "torch": torch.__version__, "transformers": transformers.__version__,
                                "wall_seconds": round(time.perf_counter() - t0), "per_seed": per_seed, "rows": rows,
                                "majority": majority_rows(train, test)}, indent=1))
    print("final macro-F1", score(rows)["macro_f1"], flush=True)


def load_qwen(path, test):
    """Qwen3-4B answers on B4/B7/B9 (any raw_*.json with rows carrying row_id + parsed); gold labels taken from the test file."""
    gold = {r["row_id"]: r for r in test}
    d = json.loads(Path(path).read_text())
    rows = d["rows"] if isinstance(d, dict) else d
    out = []
    for o in rows:
        g = gold[o["row_id"]]
        sec = o.get("seconds")
        if sec is None and "step2_seconds" in o:
            sec = o.get("step1_seconds", 0) + o["step2_seconds"]
        out.append({"row_id": o["row_id"], "gold_label": g["gold_label"], "gold_evidence": g.get("gold_evidence"),
                    "parsed": o.get("parsed"), "seconds": sec})
    assert len(out) == len(test), f"Qwen file has {len(out)} rows, test has {len(test)}"
    return out


def paired(a_rows, b_rows, n_boot=10000):
    """Paired bootstrap over rows: share of resamples where a's macro-F1 beats b's, and the 95% interval of the gap."""
    by = {r["row_id"]: r for r in b_rows}
    pairs = [(r, by[r["row_id"]]) for r in a_rows]
    rng = random.Random(0)
    gaps = []
    for _ in range(n_boot):
        s = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        gaps.append(score([x for x, _ in s])["macro_f1"] - score([y for _, y in s])["macro_f1"])
    gaps.sort()
    disagree = sum((x["parsed"] or {}).get("label") != (y["parsed"] or {}).get("label") for x, y in pairs)
    return {"gap": round(score([x for x, _ in pairs])["macro_f1"] - score([y for _, y in pairs])["macro_f1"], 3),
            "ci95": [round(gaps[int(0.025 * n_boot)], 3), round(gaps[int(0.975 * n_boot)], 3)],
            "share_a_better": round(sum(g > 0 for g in gaps) / n_boot, 3), "rows_where_labels_differ": disagree}


def line(name, s, secs=None):
    r = s["recall_per_label"]
    t = f"{statistics.mean(secs):.3f}" if secs else "-"
    return (f"| {name} | {s['accuracy_count']} | {s['macro_f1']} | {s['balanced_accuracy']} | {r['no_bearing']} | "
            f"{r['reusable']} | {r['adaptable']} | {r['conflict']} | {r['unknown']} | {s['evidence_right_with_right_label']} | {t} |")


HEAD = ["| setup | right | macro-F1 | balanced acc. | no_bearing | reusable | adaptable | conflict | unknown | "
        "evidence right | mean s/row |", "|---|---|---|---|---|---|---|---|---|---|---|"]


def confusion_md(c):
    md = ["| gold \\ predicted | " + " | ".join(LABELS) + " |", "|---" * (len(LABELS) + 1) + "|"]
    return md + [f"| {g} | " + " | ".join(str(c[g].get(p, 0)) for p in LABELS) + " |" for g in LABELS]


def report(a):
    _, test, _ = load_data(a.data)
    md = ["# Fine-tuned cross-encoder vs prompted Qwen3-4B", ""]
    gs = a.out / "grid_summary.json"
    if gs.exists():
        g = json.loads(gs.read_text())
        md += ["## 1. Settings picked on the training-brief folds (F1 = B3,B6,B8; F2 = B1,B2,B5; F3 = B10-B13)", "",
               "One seed per setting, every epoch scored. The best pooled macro-F1 is the chosen setting.", "",
               "| base model | learning rate | epochs | pooled macro-F1 | per fold |", "|---|---|---|---|---|"]
        best = {}
        for d in g["all"]:
            k = (d["base"], d["lr"])
            best.setdefault(k, d)
        for d in best.values():
            md.append(f"| {d['base']} | {d['lr']} | {d['epochs']} | {d['pooled_macro_f1']} | "
                      f"{', '.join(f'{f} {x}' for f, x in d['per_fold'].items())} |")
        c = g["chosen"]
        md += ["", f"Chosen: {c['base']}, learning rate {c['lr']}, {c['epochs']} epochs (best epoch per base model shown above).", ""]
    sp = a.out / "seeds.json"
    if sp.exists():
        s = json.loads(sp.read_text())
        pooled = [r for f in s["folds"].values() for r in f["averaged"]]
        maj = [r for f in s["folds"].values() for r in f["majority"]]
        md += ["## 2. Chosen setting on the folds: 3 seeds averaged + evidence model", "",
               "Reference on the same fold rows: Qwen3-4B setup macro-F1 0.424, Qwen3-30B-A3B in step 2 0.532.", ""] + HEAD
        md.append(line("cross-encoder (3 seeds averaged)", score(pooled)))
        for sd in s["setting"]["seeds"]:
            md.append(line(f"cross-encoder seed {sd} alone", score([r for f in s["folds"].values() for r in f["per_seed"][str(sd)]])))
        md.append(line("majority label (always no_bearing)", score(maj)))
        md += ["", "Per fold (averaged): " + ", ".join(f"{f} {score(v['averaged'])['macro_f1']}" for f, v in s["folds"].items()), ""]
    fp = a.out / "final.json"
    if fp.exists():
        f = json.loads(fp.read_text())
        ce, maj = f["rows"], f["majority"]
        md += ["## 3. Held-out briefs B4, B7, B9 (163 rows), scored once", "",
               f"Trained on all 752 training rows on {f['device']} (torch {f['torch']}, transformers {f['transformers']}), "
               f"{f['wall_seconds']} s for training 3 label models + 1 evidence model and scoring. Memory (peak over training and "
               f"scoring): {f.get('memory')}. Seconds per row are one row at a time (3 label passes + 1 evidence pass when needed); "
               f"per 100 rows = 100 x that, before any batching.", ""] + HEAD
        md.append(line("fine-tuned cross-encoder", score(ce), [r["seconds"] for r in ce]))
        others = [(name, load_qwen(path, test)) for name, path in (c.split("=", 1) for c in a.compare)]
        for name, rows in others:
            secs = [r["seconds"] for r in rows if r["seconds"] is not None]
            md.append(line(name, score(rows), secs or None))
        md.append(line("majority label (always no_bearing)", score(maj)))
        if others:
            md += ["", "Paired bootstrap on the same 163 rows (10,000 resamples), cross-encoder minus each prompted model:", ""]
        for name, rows in others:
            p = paired(ce, rows)
            md.append(f"- {name}: macro-F1 gap {p['gap']} (95% interval {p['ci95'][0]} to {p['ci95'][1]}); cross-encoder ahead in "
                      f"{p['share_a_better'] * 100:.0f}% of resamples; labels differ on {p['rows_where_labels_differ']} rows.")
        md += ["", "### Confusion, cross-encoder (rows = gold, columns = predicted)", ""] + confusion_md(score(ce)["confusion"])
        for name, rows in others:
            md += ["", f"### Confusion, {name}", ""] + confusion_md(score(rows)["confusion"])
    (a.out / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["grid", "seeds", "final", "report"])
    p.add_argument("--data", type=Path, default=Path("prompt_test"))
    p.add_argument("--out", type=Path, default=Path("crossenc/out"))
    p.add_argument("--compare", action="append", default=[], metavar="NAME=FILE",
                   help="raw answers of a prompted model on B4/B7/B9, e.g. \"prompted Qwen3-4B (frozen)=prompt_test/...json\"")
    p.add_argument("--force", action="store_true")
    p.add_argument("--quick", action="store_true", help="test the code: tiny grid, 2 epochs, 1 seed")
    p.add_argument("--base", help="override the grid with one base model (testing)")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    a.epochs = EPOCHS
    global SEEDS, EV_EPOCHS, GRID
    if a.base:
        GRID = {a.base: [5e-4]}
    if a.quick:
        a.epochs, EV_EPOCHS, SEEDS = 2, 1, [0, 1]
    {"grid": grid, "seeds": seeds, "final": final, "report": report}[a.cmd](a)


if __name__ == "__main__":
    main()
