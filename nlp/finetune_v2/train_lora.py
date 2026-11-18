"""QLoRA fine-tuning of Qwen3-30B-A3B (step 2 of v2) on the GPU node. Runs in /data/nawat/venv_ft.
  python train_lora.py --data data/train_F1.jsonl --out adapters/F1 [--epochs 2]
LoRA on the attention projections only (q, k, v, o): the MoE experts stay frozen, and vLLM can serve the adapter on
top of the GPTQ 4-bit model used in production. Loss only on the answer (short reason + label json).
Saves a checkpoint (adapter + optimizer + position) to <out>/ckpt every --ckpt_minutes and resumes from it when restarted,
so a scheduler (KAI on gpu-01) can stop and restart the job without losing more than that much work."""
import argparse
import json
import math
import os
import random
import shutil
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
    ap.add_argument("--ckpt_minutes", type=float, default=20)
    ap.add_argument("--stop_after", type=int, default=0, help="smoke test only: exit after this step, as if preempted")
    a = ap.parse_args()
    if os.path.exists(f"{a.out}/train_log.json"):
        print("already finished:", a.out, flush=True)
        return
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

    order = [r for _ in range(a.epochs) for r in rng.sample(tr, len(tr))]  # same order on every restart (seeded)
    ck = f"{a.out}/ckpt"
    step, i, prev = 0, 0, 0
    if os.path.exists(f"{ck}/state.pt"):
        from peft import set_peft_model_state_dict
        from safetensors.torch import load_file
        set_peft_model_state_dict(model, load_file(f"{ck}/adapter_model.safetensors"))
        st = torch.load(f"{ck}/state.pt", weights_only=False)
        opt.load_state_dict(st["opt"])
        sch.load_state_dict(st["sch"])
        step, i, log, prev = st["step"], st["i"], st["log"], st["seconds"]
        print(f"resumed from checkpoint at step {step}/{steps}", flush=True)
    else:
        log = {"examples": len(tr), "val": len(val), "steps": steps, "val_loss": [round(val_loss(), 4)]}
        print(f"start: {len(tr)} examples, {steps} steps, val loss {log['val_loss'][0]}", flush=True)

    def save_ckpt():
        tmp = f"{a.out}/ckpt_tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        model.save_pretrained(tmp)
        torch.save({"opt": opt.state_dict(), "sch": sch.state_dict(), "step": step, "i": i, "log": log,
                    "seconds": prev + time.time() - t0}, f"{tmp}/state.pt")
        shutil.rmtree(ck, ignore_errors=True)
        os.replace(tmp, ck)
        print(f"checkpoint saved at step {step}/{steps}", flush=True)

    model.train()
    t0 = last = time.time()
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
        if step < steps and time.time() - last > a.ckpt_minutes * 60:
            save_ckpt()
            last = time.time()
        if a.stop_after and step == a.stop_after:
            print(f"stopping at step {step} (simulated preemption)", flush=True)
            raise SystemExit(3)
    log.update(seconds=round(prev + time.time() - t0), peak_gib=round(torch.cuda.max_memory_allocated() / 2**30, 1))
    model.save_pretrained(a.out)
    json.dump(log, open(f"{a.out}/train_log.json", "w"), indent=1)
    shutil.rmtree(ck, ignore_errors=True)
    print("saved", a.out, log, flush=True)


if __name__ == "__main__":
    main()
