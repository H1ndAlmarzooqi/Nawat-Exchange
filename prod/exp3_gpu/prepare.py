"""Experiment 3, step A (on the Mac). Builds exp3_pkg.tgz for the GPU node:
  - the prompts of every row as token IDs, made with the exact code used for the Mac results
    (step 1: fair.chat + STEP1_RULES; step 2: rules_v3 + 12 examples + searched quotes, thinking on)
    for brief B13 (the Experiment 1 assessment, 100 rows) and the release-gate set G1/G2 (115 rows);
    no gold labels go into the package: scoring happens back on the Mac (score.py);
  - the step-1 adapter converted from MLX to the Hugging Face (PEFT) LoRA format that vLLM loads;
  - the cluster scripts (run.sh, client.py).

Run from the project folder:
  .venv/bin/python prompt_test/arch_exp1/exp3/prepare.py
"""
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
HERE = Path(__file__).resolve().parent
EXP1 = HERE.parent
PT = EXP1.parent
FT = PT / "finetune"
sys.path.insert(0, str(FT))
from improve import FAIR, MODEL, MOE, STEP1_RULES, examples, label_messages  # noqa: E402
import fair  # noqa: E402

PKG = HERE / "exp3_pkg"
ADAPTER = FAIR / "adapters_bearing_bal"


def convert_adapter(src, dst):
    """MLX LoRA: y = Wx + scale * (x @ a) @ b, a: (in, r), b: (r, out).
    PEFT LoRA:   y = Wx + (alpha / r) * B(A(x)), A: (r, in), B: (out, r).  So A = a.T, B = b.T, alpha = scale * r."""
    import mlx.core as mx
    import numpy as np
    from safetensors.numpy import save_file
    cfg = json.loads((src / "adapter_config.json").read_text())
    if cfg.get("fine_tune_type", "lora") != "lora" or cfg.get("use_dora"):
        raise SystemExit(f"adapter is not plain LoRA: {cfg}")
    lp = cfg["lora_parameters"]
    r, scale = lp["rank"], lp["scale"]
    out, mods = {}, set()
    for k, v in mx.load(str(src / "adapters.safetensors")).items():
        a = np.array(v.astype(mx.float32))
        base, kind = k.rsplit(".", 1)
        if kind == "lora_a":
            assert a.shape[1] == r, (k, a.shape)
            out[f"base_model.model.{base}.lora_A.weight"] = np.ascontiguousarray(a.T)
        elif kind == "lora_b":
            assert a.shape[0] == r, (k, a.shape)
            out[f"base_model.model.{base}.lora_B.weight"] = np.ascontiguousarray(a.T)
        else:
            raise SystemExit(f"unexpected tensor in adapter: {k}")
        mods.add(base.rsplit(".", 1)[1])
    dst.mkdir(parents=True)
    save_file(out, str(dst / "adapter_model.safetensors"))
    (dst / "adapter_config.json").write_text(json.dumps({
        "peft_type": "LORA", "task_type": "CAUSAL_LM", "base_model_name_or_path": "Qwen/Qwen3-4B",
        "r": r, "lora_alpha": scale * r, "lora_dropout": 0.0, "target_modules": sorted(mods), "bias": "none",
        "fan_in_fan_out": False, "use_rslora": False, "use_dora": False, "modules_to_save": None}, indent=1))
    layers = sorted({int(k.split(".layers.")[1].split(".")[0]) for k in out})
    return {"rank": r, "mlx_scale": scale, "lora_alpha": scale * r, "tensors": len(out), "modules": sorted(mods),
            "layers": f"{layers[0]}-{layers[-1]} ({len(layers)})"}


def main():
    from transformers import AutoTokenizer
    if PKG.exists():
        shutil.rmtree(PKG)
    d = PKG / "exp3" / "data"
    d.mkdir(parents=True)
    tok1, tok2 = AutoTokenizer.from_pretrained(MODEL), AutoTokenizer.from_pretrained(MOE)
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    thr = json.loads((FAIR / "raw_H.json").read_text())["meta"]["threshold"]
    sets = {"b13": json.loads((EXP1 / "rows.json").read_text()), "g": json.loads((FT / "gate_G1G2.json").read_text()),
            # run 3: the rows the GPU has never answered (revised release check 3, CHECK3_RULE.md)
            "n": json.loads((FT / "test_new_LOCKED.json").read_text()), "h": json.loads((PT / "test_heldout.json").read_text())}
    lens = {}
    for name, rows in sets.items():
        l1, l2 = [], []
        with open(d / f"{name}.jsonl", "w") as f:
            for r in rows:
                s1 = tok1.encode(fair.chat(tok1, STEP1_RULES, r), add_special_tokens=False)
                p2 = tok2.apply_chat_template(label_messages(r, rules, exs), add_generation_prompt=True, tokenize=False,
                                              enable_thinking=True)
                s2 = tok2.encode(p2, add_special_tokens=False)
                l1.append(len(s1))
                l2.append(len(s2))
                f.write(json.dumps({"row_id": r["row_id"], "s1": s1, "s2": s2}) + "\n")
        lens[name] = {"rows": len(rows), "step1_tokens_mean": round(sum(l1) / len(l1)), "step2_tokens_mean": round(sum(l2) / len(l2))}
    # run 2: the 61 validation rows of the fair round (step-1 prompts only), to re-pick the step-1 cutoff on the GPU
    val = json.loads((FAIR / "fair_val.json").read_text())
    with open(d / "val.jsonl", "w") as f:
        for r in val:
            f.write(json.dumps({"row_id": r["row_id"], "s1": tok1.encode(fair.chat(tok1, STEP1_RULES, r), add_special_tokens=False)}) + "\n")
    (d / "val_related.json").write_text(json.dumps({r["row_id"]: r["gold_label"] != "no_bearing" for r in val}))
    lens["val"] = {"rows": len(val)}
    y = tok1.encode("yes", add_special_tokens=False)[0]
    n = tok1.encode("no", add_special_tokens=False)[0]
    ad = convert_adapter(ADAPTER, PKG / "exp3" / "step1-adapter")
    meta = {"threshold": thr, "yes_token": tok1.convert_ids_to_tokens(y), "no_token": tok1.convert_ids_to_tokens(n),
            "step1_tokenizer": MODEL, "step2_tokenizer": MOE, "adapter": ad, "sets": lens}
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    for f in ("run.sh", "client.py", "calibrate.py", "CHECK3_RULE.md"):
        shutil.copy(HERE / f, PKG / "exp3" / f)
    tgz = HERE / "exp3_pkg.tgz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(PKG / "exp3", arcname="exp3")
    shutil.rmtree(PKG)
    print(json.dumps(meta, indent=1))
    print(f"\nPACKAGE READY: {tgz} ({tgz.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
