"""Two-step labelling and LoRA fine-tuning of Qwen3-4B-4bit, scored on dev100.

Usage (from the project folder):
  .venv/bin/python prompt_test/finetune/ft.py prep                 # writes data_label/ and data_bearing/
  .venv/bin/python prompt_test/finetune/ft.py train <label|bearing|bearing_bal> # LoRA -> adapters_<kind>/
  .venv/bin/python prompt_test/finetune/ft.py run <E|F|G|G2>         # raw_<setup>_dev100.json
  .venv/bin/python prompt_test/finetune/ft.py report                # results.json + results.md

Setups (greedy, thinking off):
  E  two-step, prompt only: base model answers yes/no "does this part bear on the requirement?";
     no -> no_bearing; yes -> rules_v2 restricted to the 4 other labels.
  F  LoRA on train.json, single step, rules_v2 as system prompt, target {"label","evidence"}.
  G  two-step with LoRA: bearing adapter for step 1; F's adapter for step 2, restricted to 4 labels.
  G2 G with the step-1 adapter retrained on balanced yes/no data (G's step 1 said "no" to every row).
Step 2 restriction: the model answers freely; if it still says no_bearing (or its label is unreadable),
the label is chosen among the 4 by the model's own likelihood and the evidence is then generated.
test_heldout.json is not used here.
"""
import json
import random
import statistics
import sys
import time
import types
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
PT = HERE.parent
sys.path.insert(0, str(PT))
sys.path.insert(0, str(PT.parent))
from run_prompts import RULES, build_row, score, confusion_md  # noqa: E402
from model_check import LABELS, parse  # noqa: E402

MODEL = "mlx-community/Qwen3-4B-4bit"
VAL_BRIEF = "B6"  # ~9% of train.json rows, has every label
FOUR = ["reusable", "adaptable", "conflict", "unknown"]
MIN_SHARE = 0.15
SEED = 0

STEP1_RULES = """You decide whether one part of an existing AI system bears on one requirement of a new project: is this part the kind of thing the requirement is about? Use ONLY the information given.
- A requirement about the whole system (where it runs, how much it handles, which systems it connects to, whether it is in production) bears on every part that does real work: models, pipelines, integrations, architecture.
- Evaluation assets (test sets, accuracy or savings figures) only measure; they rarely bear on a requirement.
Answer with one word: yes or no."""

# rules_v2 without question 1 and without the no_bearing label
RULES_4 = (
    RULES.replace(
        "Answer with exactly one label. Work through these questions in order and stop at the first that applies:",
        "This part has already been judged relevant to the requirement. Answer with exactly one of four labels. "
        "Work through these questions in order and stop at the first that applies:")
    .replace(RULES[RULES.index("1. Is this part"):RULES.index("2. Do the quotes")], "")
    .replace("2. Do the quotes or", "1. Do the quotes or")
    .replace("3. Do the quotes SHOW", "2. Do the quotes SHOW")
    .replace("4. Do the quotes show", "3. Do the quotes show")
    .replace("5. Otherwise", "4. Otherwise")
    .replace("null for unknown and no_bearing", "null for unknown")
    .replace("reusable|adaptable|conflict|unknown|no_bearing", "reusable|adaptable|conflict|unknown")
)

TRAIN_CFG = {
    "label": {"iters": 400, "data": "data_label"},
    "bearing": {"iters": 300, "data": "data_bearing"},
    "bearing_bal": {"iters": 300, "data": "data_bearing_bal"},
}
COMMON_CFG = dict(fine_tune_type="lora", num_layers=16, lora_parameters={"rank": 8, "dropout": 0.0, "scale": 20.0},
                  batch_size=4, learning_rate=1e-4, steps_per_eval=50, save_every=50, steps_per_report=10,
                  val_batches=-1, max_seq_length=3072, grad_checkpoint=True, mask_prompt=True, optimizer="adam")


def brief(row):
    return row["row_id"].split("-")[0]


def label_target(row):
    return json.dumps({"label": row["gold_label"], "evidence": row["gold_evidence"]})


def bears(row):
    return "no" if row["gold_label"] == "no_bearing" else "yes"


def oversample(rows):
    """Repeat rare-label rows until each label is at least MIN_SHARE of the set."""
    by = {lab: [r for r in rows if r["gold_label"] == lab] for lab in LABELS}
    reps = {lab: 1 for lab in LABELS}
    while True:
        n = sum(len(by[l]) * reps[l] for l in LABELS)
        low = [l for l in LABELS if len(by[l]) * reps[l] < MIN_SHARE * n]
        if not low:
            break
        for l in low:
            reps[l] += 1
    out = [r for l in LABELS for r in by[l] for _ in range(reps[l])]
    random.Random(SEED).shuffle(out)
    return out, reps


def write_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in items))


def prep():
    rows = json.loads((PT / "train.json").read_text())
    tr = [r for r in rows if brief(r) != VAL_BRIEF]
    va = [r for r in rows if brief(r) == VAL_BRIEF]

    tr_label, reps = oversample(tr)
    lab = lambda r: {"messages": [{"role": "system", "content": RULES}, {"role": "user", "content": build_row(r)},
                                  {"role": "assistant", "content": label_target(r)}]}
    write_jsonl(HERE / "data_label/train.jsonl", [lab(r) for r in tr_label])
    write_jsonl(HERE / "data_label/valid.jsonl", [lab(r) for r in va])

    tr_b = tr[:]
    random.Random(SEED).shuffle(tr_b)
    bea = lambda r: {"messages": [{"role": "system", "content": STEP1_RULES}, {"role": "user", "content": build_row(r)},
                                  {"role": "assistant", "content": bears(r)}]}
    write_jsonl(HERE / "data_bearing/train.jsonl", [bea(r) for r in tr_b])
    write_jsonl(HERE / "data_bearing/valid.jsonl", [bea(r) for r in va])
    # G2: the plain bearing adapter collapsed to always "no", so "yes" rows are repeated twice (444 yes / 373 no)
    tr_bb = [r for r in tr for _ in range(2 if bears(r) == "yes" else 1)]
    random.Random(SEED).shuffle(tr_bb)
    write_jsonl(HERE / "data_bearing_bal/train.jsonl", [bea(r) for r in tr_bb])
    write_jsonl(HERE / "data_bearing_bal/valid.jsonl", [bea(r) for r in va])

    info = {"val_brief": VAL_BRIEF, "train_rows": len(tr), "valid_rows": len(va),
            "label_train_examples": len(tr_label), "label_repeats": reps,
            "label_train_mix": dict(Counter(r["gold_label"] for r in tr_label)),
            "bearing_train_mix": dict(Counter(bears(r) for r in tr_b)),
            "bearing_bal_train_mix": dict(Counter(bears(r) for r in tr_bb)),
            "valid_mix": dict(Counter(r["gold_label"] for r in va))}
    (HERE / "data_info.json").write_text(json.dumps(info, indent=1))
    (HERE / "rules_v2_4labels.txt").write_text(RULES_4 + "\n")
    (HERE / "step1_rules.txt").write_text(STEP1_RULES + "\n")
    print(json.dumps(info, indent=1))


def train(kind):
    import shutil
    import mlx.core as mx
    from mlx_lm import load
    from mlx_lm.lora import CONFIG_DEFAULTS, train_model
    from mlx_lm.tuner.callbacks import TrainingCallback
    from mlx_lm.tuner.datasets import load_dataset

    out = HERE / f"adapters_{kind}"
    args = dict(CONFIG_DEFAULTS)
    args.update(COMMON_CFG)
    args.update(model=MODEL, train=True, data=str(HERE / TRAIN_CFG[kind]["data"]), iters=TRAIN_CFG[kind]["iters"],
                adapter_path=str(out), seed=SEED, test=False)
    args = types.SimpleNamespace(**args)

    class Log(TrainingCallback):
        def __init__(self):
            self.train, self.val = [], []

        def on_train_loss_report(self, i):
            self.train.append(i)

        def on_val_loss_report(self, i):
            self.val.append(i)

    log = Log()
    model, tok = load(MODEL)
    train_set, valid_set, _ = load_dataset(args, tok)
    mx.reset_peak_memory()
    t0 = time.perf_counter()
    train_model(args, model, train_set, valid_set, log)
    secs = time.perf_counter() - t0

    # early stopping: keep the checkpoint with the lowest validation loss
    vals = {v["iteration"] + 1: v["val_loss"] for v in log.val}
    ckpts = {it: l for it, l in vals.items() if (out / f"{it:07d}_adapters.safetensors").exists()}
    best_it = min(ckpts, key=ckpts.get)
    shutil.copy(out / "adapters.safetensors", out / "final_adapters.safetensors")
    shutil.copy(out / f"{best_it:07d}_adapters.safetensors", out / "adapters.safetensors")
    summary = {"kind": kind, "settings": {k: getattr(args, k) for k in list(COMMON_CFG) + ["iters"]},
               "train_examples": len(train_set), "valid_examples": len(valid_set),
               "train_minutes": round(secs / 60, 1), "peak_memory_gb": round(mx.get_peak_memory() / 1e9, 2),
               "val_loss": {it: round(l, 4) for it, l in vals.items()}, "best_iter": best_it,
               "best_val_loss": round(ckpts[best_it], 4),
               "train_loss": [(t["iteration"], round(t["train_loss"], 4)) for t in log.train]}
    (out / "train_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "train_loss"}, indent=1))


# ---------- inference ----------

def load_model(adapter=None):
    from mlx_lm import load
    return load(MODEL, adapter_path=str(HERE / adapter) if adapter else None)


def gen(model, tok, prompt, max_tokens):
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    text = ""
    for r in stream_generate(model, tok, prompt, max_tokens=max_tokens, sampler=make_sampler(temp=0.0)):
        text += r.text
    return text


def chat(tok, system, row):
    return tok.apply_chat_template([{"role": "system", "content": system}, {"role": "user", "content": build_row(row)}],
                                   add_generation_prompt=True, tokenize=False, enable_thinking=False)


def ask_bearing(model, tok, row):
    text = gen(model, tok, chat(tok, STEP1_RULES, row), 8)
    w = text.strip().lower().lstrip("\"'*").split()
    w = w[0].strip(".,!\"'*") if w else ""
    return text, ("yes" if w == "yes" else "no" if w == "no" else None)


def constrained_label(model, tok, prompt):
    """Pick the most likely of the 4 labels after '{"label": "', then generate the evidence."""
    import mlx.core as mx
    head = '{"label": "'
    base = tok.encode(prompt + head, add_special_tokens=False)
    best, best_lp = None, -1e9
    for lab in FOUR:
        full = tok.encode(prompt + head + lab + '"', add_special_tokens=False)
        logits = model(mx.array(full)[None])[0]
        lp = logits - mx.logsumexp(logits, axis=-1, keepdims=True)
        tot = sum(lp[i - 1, full[i]].item() for i in range(len(base), len(full)))
        if tot > best_lp:
            best, best_lp = lab, tot
    pre = head + best + '", "evidence":'
    rest = gen(model, tok, prompt + pre, 40)
    return pre + rest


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


def run(setup):
    rows = json.loads((PT / "dev100.json").read_text())
    out = []

    if setup == "F":
        model, tok = load_model("adapters_label")
        for row in rows:
            t0 = time.perf_counter()
            text = gen(model, tok, chat(tok, RULES, row), 200)
            out.append({"row_id": row["row_id"], "raw": text, "parsed": parse(text), "seconds": time.perf_counter() - t0})
            log(setup, out, row, rows)
    else:
        step1_adapter, step2_adapter, system2 = {"E": (None, None, RULES_4), "G": ("adapters_bearing", "adapters_label", RULES),
                                                  "G2": ("adapters_bearing_bal", "adapters_label", RULES)}[setup]
        model, tok = load_model(step1_adapter)
        for row in rows:
            t0 = time.perf_counter()
            raw1, b = ask_bearing(model, tok, row)
            out.append({"row_id": row["row_id"], "step1_raw": raw1, "step1": b, "seconds": time.perf_counter() - t0})
        del model
        model, tok = load_model(step2_adapter)
        for o, row in zip(out, rows):
            if o["step1"] == "no":
                o.update(raw="", parsed={"label": "no_bearing", "evidence": None}, forced=False)
            else:  # yes, or unreadable step-1 answer: send on to step 2
                t0 = time.perf_counter()
                text, p, forced = step2(model, tok, row, system2)
                o.update(raw=text, parsed=p, forced=forced)
                o["seconds"] += time.perf_counter() - t0
            log(setup, out[:out.index(o) + 1], row, rows)

    for o, row in zip(out, rows):
        o.update(gold_label=row["gold_label"], gold_evidence=row["gold_evidence"])
    (HERE / f"raw_{setup}_dev100.json").write_text(json.dumps({"setup": setup, "model": MODEL, "rows": out}, indent=1))


def log(setup, out, row, rows):
    o = out[-1]
    p = o["parsed"]
    s1 = f" step1={o['step1']}" if "step1" in o else ""
    print(f"{setup} {len(out)}/{len(rows)} {row['row_id']} gold={row['gold_label']}{s1} "
          f"pred={p['label'] if p else 'UNPARSEABLE'} {o['seconds']:.1f}s", flush=True)


# ---------- report ----------

NAMES = {"D": "D rules_v2 + 10 examples + thinking (reference)", "E": "E two-step, prompt only",
         "F": "F LoRA, single step", "G": "G two-step, LoRA both steps",
         "G2": "G2 = G with balanced yes/no training for step 1"}


def report():
    res = {}
    res["D"] = score(json.loads((PT / "raw_D_dev100.json").read_text())["rows"])
    for s in ["E", "F", "G", "G2"]:
        p = HERE / f"raw_{s}_dev100.json"
        if not p.exists():
            continue
        rows = json.loads(p.read_text())["rows"]
        res[s] = score(rows)
        if "step1" in rows[0]:
            gold_b = [r["gold_label"] != "no_bearing" for r in rows]
            res[s]["step1_bearing_accuracy"] = f"{sum((r['step1'] != 'no') == g for r, g in zip(rows, gold_b))}/{len(rows)}"
            res[s]["step1_said_yes"] = sum(r["step1"] != "no" for r in rows)
            res[s]["step1_unreadable"] = sum(r["step1"] is None for r in rows)
            res[s]["step2_label_forced"] = sum(r.get("forced", False) for r in rows)
            tp = sum(1 for r, g in zip(rows, gold_b) if g and r["step1"] != "no")
            res[s]["step1_recall_bears"] = f"{tp}/{sum(gold_b)}"
            tn = sum(1 for r, g in zip(rows, gold_b) if not g and r["step1"] == "no")
            res[s]["step1_recall_no_bearing"] = f"{tn}/{len(rows) - sum(gold_b)}"

    training = {k: json.loads((HERE / f"adapters_{k}/train_summary.json").read_text())
                for k in ("label", "bearing", "bearing_bal") if (HERE / f"adapters_{k}/train_summary.json").exists()}
    for t in training.values():
        t.pop("train_loss", None)
    info = json.loads((HERE / "data_info.json").read_text())
    best = sorted(res, key=lambda s: (-res[s]["macro_f1"], res[s]["median_seconds_per_row"]))[0]
    (HERE / "results.json").write_text(json.dumps({"model": MODEL, "split": "dev100", "best_on_dev": best, "data": info,
                                                   "training": training, "dev100": res}, indent=1))

    md = ["# Two-step labelling and LoRA fine-tuning: Qwen3-4B-4bit on dev100", "",
          "Greedy decoding, thinking off for E/F/G. D is last run's best setup, kept as the reference.", "",
          "| setup | accuracy | macro-F1 | recall no_bearing | reusable | adaptable | conflict | unknown | evidence match | unparseable | median s/row | step-1 bearing acc. |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, d in res.items():
        r = d["recall_per_label"]
        md.append(f"| {NAMES[s]} | {d['accuracy_count']} | {d['macro_f1']} | {r['no_bearing']} | {r['reusable']} | {r['adaptable']} | "
                  f"{r['conflict']} | {r['unknown']} | {d['evidence_match']} | {d['unparseable']} | {d['median_seconds_per_row']} | "
                  f"{d.get('step1_bearing_accuracy', '-')} |")
    md += ["", f"Best on dev by macro-F1 (ties: faster): **{NAMES[best]}**", ""]
    for s in ("E", "G", "G2"):
        if s in res:
            d = res[s]
            md.append(f"- {s} step 1: bearing accuracy {d['step1_bearing_accuracy']}; caught {d['step1_recall_bears']} relevant rows "
                      f"and {d['step1_recall_no_bearing']} no_bearing rows; {d['step1_unreadable']} unreadable answers (sent to step 2); "
                      f"step 2 needed the 4-label fallback on {d['step2_label_forced']} rows.")
    md += ["", "## Fine-tuning settings", "",
           f"- Validation for early stopping: brief {info['val_brief']} held out of train.json ({info['valid_rows']} rows); "
           f"training on the other 9 briefs ({info['train_rows']} rows).",
           f"- Label adapter (F, G step 2): rare labels repeated {info['label_repeats']} -> {info['label_train_examples']} "
           f"examples, mix {info['label_train_mix']}.",
           f"- Bearing adapter (G step 1): {info['bearing_train_mix']}, no oversampling. It collapsed to answering \"no\" on every row; "
           "its validation loss looked fine because it is averaged over the fixed reply-format tokens too.",
           f"- Balanced bearing adapter (G2 step 1): {info['bearing_bal_train_mix']} (\"yes\" rows repeated twice).", ""]
    for k, t in training.items():
        st = t["settings"]
        md.append(f"- {k}: LoRA rank {st['lora_parameters']['rank']} (scale {st['lora_parameters']['scale']}), last {st['num_layers']} layers, "
                  f"batch {st['batch_size']}, lr {st['learning_rate']}, {st['iters']} iterations, loss on answer only; "
                  f"best checkpoint at iter {t['best_iter']} (val loss {t['best_val_loss']}); "
                  f"train time {t['train_minutes']} min; peak memory {t['peak_memory_gb']} GB. Val loss by iter: {t['val_loss']}")
    md += ["", "## Confusion tables on dev100 (rows = gold, columns = predicted)", ""]
    for s, d in res.items():
        md += [f"### {NAMES[s]}", ""] + confusion_md(d["confusion"]) + [""]
    (HERE / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "prep":
        prep()
    elif cmd == "train":
        train(sys.argv[2])
    elif cmd == "run":
        run(sys.argv[2])
    else:
        report()
