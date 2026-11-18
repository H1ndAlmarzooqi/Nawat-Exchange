"""Fine-tune v2's step 2 (Qwen3-30B-A3B) with LoRA: step A, on the Mac. Builds ft_pkg.tgz for the GPU node.

What goes in the package (token IDs only, made with the exact Mac code; no gold labels of evaluation rows):
  train_<F>.jsonl  training examples for fold F (F1, F2, F3) and for ALL (the final adapter):
                   training briefs not in F (train.json + dev100.json) + all 840 new rows (train2.json).
                   no_bearing rows are down-sampled to the number of other rows (step 2 sees about half no_bearing).
                   prompt = rules_v3 + the row with its searched quotes (no worked examples: the adapter learns them),
                   target = "<think>\n{short reason}\n</think>\n\n{label json}" -> short answers (~40-60 tokens instead
                   of ~530), which is also what raises GPU capacity.
  eval_<F>.jsonl   the fold's rows that the Mac step 1 kept (same step-1 decisions as the 'moe' baseline):
                   s2_ft (prompt for the adapter) and s2_ctl (today's v2 prompt: rules_v3 + 12 examples), so v2 and the
                   fine-tuned model are compared on the GPU, same rows, same run.
No test or gate row (B4, B7, B9, G1, G2, N1-N6) is read here.

Run from the project folder:  .venv/bin/python prompt_test/finetune/ft2/prepare_ft.py
Needs prompt_test/finetune/ft2/train2.json (copied from the project files).
"""
import json
import os
import random
import shutil
import sys
import tarfile
from collections import Counter
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
HERE = Path(__file__).resolve().parent
FT = HERE.parent
sys.path.insert(0, str(FT))
import improve  # noqa: E402
from improve import FAIR, FOLDS, MOE, OUT, all_rows, examples, fold_rows, label_messages, brief  # noqa: E402

PKG = HERE / "ft_pkg"
SEED = 0
TEST_BRIEFS = {"B4", "B7", "B9", "G1", "G2", "N1", "N2", "N3", "N4", "N5", "N6"}


def target(r):
    reason = (r.get("gold_reason") or "").strip().replace("Excluded: ", "")
    ans = json.dumps({"label": r["gold_label"], "evidence": r["gold_evidence"]})
    return f"<think>\n{reason}\n</think>\n\n{ans}"


def main():
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MOE)
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    old = all_rows()
    new = json.loads((HERE / "train2.json").read_text())
    for r in old + new:
        assert brief(r) not in TEST_BRIEFS, r["row_id"]
    if PKG.exists():
        shutil.rmtree(PKG)
    d = PKG / "ft" / "data"
    d.mkdir(parents=True)
    eos = tok.convert_tokens_to_ids("<|im_end|>")
    info = {}

    def enc_train(rows, name):
        rng = random.Random(SEED)
        nb = [r for r in rows if r["gold_label"] == "no_bearing"]
        other = [r for r in rows if r["gold_label"] != "no_bearing"]
        rng.shuffle(nb)
        keep = other + nb[:len(other)]
        rng.shuffle(keep)
        lens = []
        with open(d / f"train_{name}.jsonl", "w") as f:
            for r in keep:
                p = tok.apply_chat_template(label_messages(r, rules, []), add_generation_prompt=True, tokenize=False,
                                            enable_thinking=True)
                pi = tok.encode(p, add_special_tokens=False)
                ti = tok.encode(target(r), add_special_tokens=False) + [eos]
                lens.append(len(pi) + len(ti))
                f.write(json.dumps({"row_id": r["row_id"], "p": pi, "t": ti}) + "\n")
        info[f"train_{name}"] = {"examples": len(keep), "mix": dict(Counter(r["gold_label"] for r in keep)),
                                 "tokens_mean": round(sum(lens) / len(lens)), "tokens_max": max(lens)}

    for fold, held in FOLDS.items():
        enc_train([r for r in old if brief(r) not in held] + new, fold)
        s1 = json.loads((OUT / fold / "step1.json").read_text())["rows"]
        rows = fold_rows(fold)
        n = 0
        with open(d / f"eval_{fold}.jsonl", "w") as f:
            for r in rows:
                if s1[r["row_id"]]["step1"] != "yes":
                    continue
                pf = tok.apply_chat_template(label_messages(r, rules, []), add_generation_prompt=True, tokenize=False,
                                             enable_thinking=True)
                pc = tok.apply_chat_template(label_messages(r, rules, exs), add_generation_prompt=True, tokenize=False,
                                             enable_thinking=True)
                f.write(json.dumps({"row_id": r["row_id"], "s2_ft": tok.encode(pf, add_special_tokens=False),
                                    "s2_ctl": tok.encode(pc, add_special_tokens=False)}) + "\n")
                n += 1
        info[f"eval_{fold}"] = {"fold_rows": len(rows), "step2_rows": n}
    enc_train(old + new, "ALL")
    (d / "meta.json").write_text(json.dumps({"tokenizer": MOE, "info": info}, indent=1))
    for f in ("run_ft.sh", "train_lora.py", "eval_client.py"):
        shutil.copy(HERE / f, PKG / "ft" / f)
    tgz = HERE / "ft_pkg.tgz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(PKG / "ft", arcname="ft")
    shutil.rmtree(PKG)
    print(json.dumps(info, indent=1))
    print(f"\nPACKAGE READY: {tgz} ({tgz.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
