"""QLoRA fine-tuning of Qwen3-30B-A3B (step 2 of v2) on the GPU node. Runs in /data/nawat/venv_ft.
  python train_lora.py --data data/train_F1.jsonl --out adapters/F1 [--epochs 2]
LoRA on the attention projections only (q, k, v, o): the MoE experts stay frozen, and vLLM can serve the adapter on
top of the GPTQ 4-bit model used in production. Loss only on the answer (short reason + label json)."""
import argparse
import json
import math
import random
import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, BitsAndBytesConfig, get_cosine_schedule_with_warmup

BASE = "Qwen/Qwen3-30B-A3B"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--accum", type=int, default=8)
    ap.add_argument("--max_len", type=int, default=4096)
    ap.add_argument("--max_steps", type=int, default=0, help="smoke test: stop after this many optimizer steps")
    a = ap.parse_args()
    torch.manual_seed(0)
    rows = [json.loads(l) for l in open(a.data)]
    rng = random.Random(0)
    rng.shuffle(rows)
    nval = max(20, len(rows) // 20)
    val, tr = rows[:nval], rows[nval:]

    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                           bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=q, torch_dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation="sdpa")
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, bias="none",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                                             task_type="CAUSAL_LM"))
    model.print_trainable_parameters()

    def batch(r):
        p, t = r["p"], r["t"]
        p = p[-(a.max_len - len(t)):]  # keep the end of the prompt (the row) if ever too long
        ids = torch.tensor([p + t], device="cuda")
        lab = torch.tensor([[-100] * len(p) + t], device="cuda")
        return ids, lab

    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=a.lr, weight_decay=0.0)
    steps = math.ceil(len(tr) * a.epochs / a.accum)
    if a.max_steps:
        steps = min(steps, a.max_steps)
    sch = get_cosine_schedule_with_warmup(opt, max(1, steps // 20), steps)

    def val_loss():
        model.eval()
        tot = 0.0
        with torch.no_grad():
            for r in val:
                ids, lab = batch(r)
                tot += model(input_ids=ids, labels=lab).loss.item()
        model.train()
        return tot / len(val)

    log = {"examples": len(tr), "val": len(val), "steps": steps, "val_loss": [round(val_loss(), 4)]}
    print(f"start: {len(tr)} examples, {steps} steps, val loss {log['val_loss'][0]}", flush=True)
    model.train()
    t0, step, i = time.time(), 0, 0
    order = [r for _ in range(a.epochs) for r in rng.sample(tr, len(tr))]
    while step < steps and i < len(order):
        for _ in range(a.accum):
            if i >= len(order):
                break
            ids, lab = batch(order[i])
            (model(input_ids=ids, labels=lab).loss / a.accum).backward()
            i += 1
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sch.step()
        opt.zero_grad(set_to_none=True)
        step += 1
        if step in (1, 5, 10):
            print(f"step {step}/{steps} ({time.time() - t0:.0f} s since start, no validation yet)", flush=True)
        if step % 50 == 0 or step == steps:
            vl = round(val_loss(), 4)
            log["val_loss"].append(vl)
            print(f"step {step}/{steps} val loss {vl} ({time.time() - t0:.0f} s, peak {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB)", flush=True)
    log.update(seconds=round(time.time() - t0), peak_gib=round(torch.cuda.max_memory_allocated() / 2**30, 1))
    model.save_pretrained(a.out)
    json.dump(log, open(f"{a.out}/train_log.json", "w"), indent=1)
    print("saved", a.out, log, flush=True)


if __name__ == "__main__":
    main()
