"""Architecture experiment 1: wall time of ONE full assessment on this Mac, rows one at a time vs batched. Timing only.

Usage (from the project folder):
  .venv/bin/python prompt_test/arch_exp1/exp1.py --release v1|v2 --mode seq|batch --batch-size N [--max-minutes 25]

Releases (step 1 identical in both: Qwen3-4B + the fair-test step-1 adapter fair/adapters_bearing_bal and its
threshold from fair/raw_H.json, exactly as the shipped I2 setup):
  v1  step 2 = Qwen3-4B-4bit
  v2  step 2 = mlx-community/Qwen3-30B-A3B-4bit
Step 2 = I2's prompt: rules_v3 + the 12 examples, BM25-searched quotes, thinking on, greedy, max_tokens 1500.

Assessment = brief B13 x every component of its BM25 top-5 profiles P24, P11, P1, P10, P2 (100 rows). Rows come
from the labelled row files (same row shape); B13 has no labelled rows for P1/P2, so those components are copied
from other briefs' rows of P1/P2 and paired with B13's requirements (see rows.json, built by build_rows()).

Modes:
  seq    step 1 one row per forward pass (fair.p_yes); step 2 one row at a time with stream_generate.
  batch  step 1 in batches of N (right-padded, logits read at each row's last real token);
         step 2 through mlx_lm's BatchGenerator with at most N rows generating at once (continuous batching:
         a finished row's slot is refilled at once; prefill in groups of min(N, 8), or --prefill-size).
"""
import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
PT = HERE.parent
FT = PT / "finetune"
sys.path.insert(0, str(FT))
import improve as I  # noqa: E402
from improve import FAIR, MODEL, MOE, STEP1_RULES, examples, label_messages, parse  # noqa: E402
import fair  # noqa: E402

BRIEF = "B13"
PROFILES = ["P24", "P11", "P1", "P10", "P2"]  # BM25 top-5 for B13, given by the coordinator
ROW_FILES = [PT / "train.json", PT / "dev100.json", PT / "test_heldout.json", FT / "test_new_LOCKED.json",
             FT / "gate_G1G2.json", PT / "examples10.json"]
STEP2_KEYS = ["system", "maturity", "part_kind", "part_description", "part_passage_ids", "passages"]


def build_rows():
    """B13 requirements x components of the 5 profiles, in the labelled-row shape (gold fields kept when known)."""
    rows = [r for f in ROW_FILES for r in json.loads(f.read_text())]
    reqs, comps, gold = {}, {}, {}
    for r in rows:
        b, R, P, C = r["row_id"].split("-")[:4]
        if b == BRIEF:
            reqs[R] = {k: r[k] for k in ("brief_description", "requirement", "mandatory")}
            gold[r["row_id"]] = r
        if P in PROFILES:
            key = json.dumps({k: r[k] for k in STEP2_KEYS}, sort_keys=True)
            comps.setdefault((P, C), Counter())[key] += 1
    out = []
    for R in sorted(reqs, key=lambda x: int(x[1:])):
        for P in PROFILES:
            for (p, C) in sorted((pc for pc in comps if pc[0] == P), key=lambda pc: float(pc[1][1:])):
                rid = f"{BRIEF}-{R}-{P}-{C}"
                comp = json.loads(comps[(p, C)].most_common(1)[0][0])  # majority version if files differ
                row = {"row_id": rid, **reqs[R], **comp}
                g = gold.get(rid)
                row.update({k: g.get(k) if g else None for k in ("gold_label", "gold_evidence", "gold_reason", "confidence")})
                out.append(row)
    return out


def peak_gb():
    import mlx.core as mx
    return round(mx.get_peak_memory() / 1e9, 2)


def p_yes_batch(model, tok, rows):
    """Step 1 for several rows in one forward pass. Right padding + causal attention: real positions are unaffected."""
    import mlx.core as mx
    ids = [tok.encode(fair.chat(tok, STEP1_RULES, r), add_special_tokens=False) for r in rows]
    L = max(map(len, ids))
    pad = tok.pad_token_id if tok.pad_token_id is not None else 0
    x = mx.array([s + [pad] * (L - len(s)) for s in ids])
    # full logits like fair.p_yes (bf16 logits give P(yes) in ~0.03 steps, so batched kernels can flip rows at the threshold)
    logits = model(x)[mx.arange(len(ids)), mx.array([len(s) - 1 for s in ids])]
    y_id, n_id = tok.encode("yes", add_special_tokens=False)[0], tok.encode("no", add_special_tokens=False)[0]
    y, n = logits[:, y_id].tolist(), logits[:, n_id].tolist()
    return [1 / (1 + math.exp(b - a)) for a, b in zip(y, n)]


def step2_prompt(tok, row, rules, exs):
    return tok.apply_chat_template(label_messages(row, rules, exs), add_generation_prompt=True, tokenize=False, enable_thinking=True)


def step2_seq(model, tok, prompt, max_tokens=1500):
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    text, last = "", None
    for r in stream_generate(model, tok, prompt, max_tokens=max_tokens, sampler=make_sampler(temp=0.0)):
        text += r.text
        last = r
    return text, last.generation_tokens, last.prompt_tokens


def step2_batch(model, tok, prompts, n, max_tokens=1500, deadline=None, prefill=None):
    """All prompts through one BatchGenerator, at most n generating at once. Returns texts, token counts, timeout flag."""
    from mlx_lm.generate import BatchGenerator
    from mlx_lm.sample_utils import make_sampler
    gen = BatchGenerator(model, max_tokens=max_tokens, stop_tokens=[[t] for t in tok.eos_token_ids],
                         sampler=make_sampler(temp=0.0), completion_batch_size=n, prefill_batch_size=prefill or min(n, 8))
    uids = gen.insert([tok.encode(p, add_special_tokens=False) for p in prompts], [max_tokens] * len(prompts))
    toks = {u: [] for u in uids}
    n_tok = {u: 0 for u in uids}
    done, timed_out = 0, False
    while responses := gen.next_generated():
        for r in responses:
            n_tok[r.uid] += 1
            if r.finish_reason != "stop":
                toks[r.uid].append(r.token)
            if r.finish_reason is not None:
                done += 1
                print(f"  step2 batch: {done}/{len(prompts)} finished", flush=True)
        if deadline and time.perf_counter() > deadline:
            timed_out = True
            break
    gen.close()
    return [tok.decode(toks[u]) for u in uids], [n_tok[u] for u in uids], timed_out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", choices=["v1", "v2"], required=True)
    ap.add_argument("--mode", choices=["seq", "batch"], required=True)
    ap.add_argument("--batch-size", type=int, default=1)
    ap.add_argument("--max-minutes", type=float, default=25)
    ap.add_argument("--prefill-size", type=int, default=None, help="prompts prefilled together in batch mode (default min(N, 8))")
    a = ap.parse_args()
    n = a.batch_size if a.mode == "batch" else 1
    import mlx.core as mx
    import importlib.metadata as md

    rows = build_rows()
    (HERE / "rows.json").write_text(json.dumps(rows, indent=1))
    thr = json.loads((FAIR / "raw_H.json").read_text())["meta"]["threshold"]
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    s2_id = MODEL if a.release == "v1" else MOE

    t0 = time.perf_counter()
    m1, tok1 = I.load(adapter=FAIR / "adapters_bearing_bal")
    load1 = time.perf_counter() - t0
    t0 = time.perf_counter()
    m2, tok2 = I.load(s2_id)
    load2 = time.perf_counter() - t0
    print(f"loaded step1 {load1:.1f}s, step2 {s2_id} {load2:.1f}s, peak {peak_gb()} GB", flush=True)

    # warm-up on one row (not timed): step 1 through the same path, step 2 for 32 tokens through the same path
    w = rows[0]
    if a.mode == "seq":
        fair.p_yes(m1, tok1, w)
        step2_seq(m2, tok2, step2_prompt(tok2, w, rules, exs), max_tokens=32)
    else:
        p_yes_batch(m1, tok1, rows[:n])
        step2_batch(m2, tok2, [step2_prompt(tok2, w, rules, exs)], n, max_tokens=32)
    mx.clear_cache()
    mx.reset_peak_memory()

    deadline = time.perf_counter() + a.max_minutes * 60
    T0 = time.perf_counter()
    out = [{"row_id": r["row_id"], "gold_label": r["gold_label"]} for r in rows]
    if a.mode == "seq":
        for o, r in zip(out, rows):
            o["p_yes"] = fair.p_yes(m1, tok1, r)
    else:
        for i in range(0, len(rows), n):
            for o, py in zip(out[i:i + n], p_yes_batch(m1, tok1, rows[i:i + n])):
                o["p_yes"] = py
    for o in out:
        o["step1"] = "yes" if o["p_yes"] >= thr else "no"
    t_step1 = time.perf_counter() - T0
    mx.clear_cache()  # free step-1 buffers before step 2 (no effect on results)
    print(f"step1 {t_step1:.1f}s kept {sum(o['step1'] == 'yes' for o in out)}/{len(out)}", flush=True)

    keep = [i for i, o in enumerate(out) if o["step1"] == "yes"]
    T1 = time.perf_counter()
    timed_out = False
    if a.mode == "seq":
        for k, i in enumerate(keep, 1):
            t = time.perf_counter()
            text, g, _ = step2_seq(m2, tok2, step2_prompt(tok2, rows[i], rules, exs))
            out[i].update(raw=text, gen_tokens=g, step2_seconds=round(time.perf_counter() - t, 2))
            print(f"  step2 {k}/{len(keep)} {rows[i]['row_id']} {out[i]['step2_seconds']}s {g} tok", flush=True)
            if time.perf_counter() > deadline:
                timed_out = True
                break
    else:
        texts, gens, timed_out = step2_batch(m2, tok2, [step2_prompt(tok2, rows[i], rules, exs) for i in keep], n, deadline=deadline,
                                                prefill=a.prefill_size)
        for i, text, g in zip(keep, texts, gens):
            out[i].update(raw=text, gen_tokens=g)
    t_step2 = time.perf_counter() - T1
    total = time.perf_counter() - T0

    for o in out:
        if o["step1"] == "no":
            o.update(raw="", gen_tokens=0, label="no_bearing")
        elif "raw" in o:
            p = parse(o["raw"])
            o["label"] = p["label"] if p else "UNPARSEABLE"
            o["evidence"] = p["evidence"] if p else None
        else:
            o["label"] = None  # not reached before the time limit
    gen_total = sum(o.get("gen_tokens", 0) for o in out)
    res = {
        "release": a.release, "mode": a.mode, "batch_size": n, "prefill_size": (a.prefill_size or min(n, 8)) if a.mode == "batch" else None, "step1_model": MODEL + " + fair/adapters_bearing_bal",
        "step1_threshold": thr, "step2_model": s2_id, "mlx": md.version("mlx"), "mlx_lm": md.version("mlx-lm"),
        "load_seconds": {"step1": round(load1, 1), "step2": round(load2, 1)},
        "total_seconds": round(total, 1), "total_minutes": round(total / 60, 2),
        "step1_seconds": round(t_step1, 1), "step2_seconds": round(t_step2, 1),
        "rows_total": len(rows), "rows_step2": len(keep), "rows_step2_done": sum("raw" in out[i] for i in keep),
        "generated_tokens": gen_total, "tokens_per_second_step2": round(gen_total / t_step2, 1) if t_step2 else None,
        "hit_max_tokens": sum(o.get("gen_tokens", 0) >= 1500 for o in out),
        "unparseable": sum(o["label"] == "UNPARSEABLE" for o in out),
        "peak_memory_gb": peak_gb(), "timed_out": timed_out,
        "label_mix": dict(Counter(o["label"] for o in out)),
        "note": "laptop may be busy with other apps; peak memory = mx.get_peak_memory after reset (weights included)",
        "rows": out,
    }
    path = HERE / (f"results_{a.release}_{a.mode}_{n}" + (f"_p{a.prefill_size}" if a.prefill_size else "") + ".json")
    path.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1), flush=True)


if __name__ == "__main__":
    main()
