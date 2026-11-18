"""Final test package (on the Mac), run ONCE after the fold adapters are done. Builds ft_test.tgz -> /work/ft/data/eval_TEST.jsonl.

Rows: fresh set N4-N6 (test_new2_LOCKED.json, 170 rows) + the 453-row release gate (G1/G2 115, N1-N3 175, B4/B7/B9 163).
Step 1 (Qwen3-4B filter) is the same for v2 and the adapter: the existing Mac step-1 decisions for N, G, H
(improve/final/step1_<set>.json) and a new step-1 pass for N4-N6 with the same adapter and threshold (no labels used).
Only prompts go into the package; gold labels stay on the Mac.

  .venv/bin/python prompt_test/finetune/ft2/prepare_test.py      (needs ft2/test_new2_LOCKED.json)
"""
import hashlib
import json
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FT = HERE.parent
sys.path.insert(0, str(FT))
import final_compare as C  # noqa: E402
from improve import FAIR, MOE, examples, label_messages, load  # noqa: E402
from fair import p_yes  # noqa: E402

M_FILE = HERE / "test_new2_LOCKED.json"
M_SHA = "bbc119051f766ceebbd41cf48b3744c6c27f34990d847fb3727638eea2d2db8d"
SETS = {"M": M_FILE, "N": C.SETS["N"], "G": C.SETS["G"], "H": C.SETS["H"]}  # M = N4-N6 (fresh), N+G+H = 453-row gate


def step1_m():
    f = C.OUT / "step1_M.json"
    if f.exists():
        return
    thr = json.loads((FAIR / "raw_H.json").read_text())["meta"]["threshold"]
    model, tok = load(adapter=FAIR / "adapters_bearing_bal")
    out = {}
    for r in json.loads(M_FILE.read_text()):
        t0 = time.perf_counter()
        py = p_yes(model, tok, r)
        out[r["row_id"]] = {"p_yes": py, "step1": "yes" if py >= thr else "no", "seconds": time.perf_counter() - t0}
    f.write_text(json.dumps({"threshold": thr, "rows": out}, indent=1))
    print("M step 1 kept", sum(o["step1"] == "yes" for o in out.values()), "of", len(out), flush=True)


def main():
    assert hashlib.sha256(M_FILE.read_bytes()).hexdigest() == M_SHA, "N4-N6 file changed"
    step1_m()
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MOE)
    rules = (FAIR / "rules_v3.txt").read_text().strip()
    exs = examples()
    d = HERE / "ft_test" / "ft" / "data"
    d.mkdir(parents=True, exist_ok=True)
    info = {}
    with open(d / "eval_TEST.jsonl", "w") as f:
        for s, path in SETS.items():
            s1 = json.loads((C.OUT / f"step1_{s}.json").read_text())["rows"]
            rows = json.loads(Path(path).read_text())
            n = 0
            for r in rows:
                if s1[r["row_id"]]["step1"] != "yes":
                    continue
                r = {k: v for k, v in r.items() if not k.startswith("gold")}  # prompts never see labels
                pf = tok.apply_chat_template(label_messages(r, rules, []), add_generation_prompt=True, tokenize=False, enable_thinking=True)
                pc = tok.apply_chat_template(label_messages(r, rules, exs), add_generation_prompt=True, tokenize=False, enable_thinking=True)
                f.write(json.dumps({"row_id": r["row_id"], "set": s, "s2_ft": tok.encode(pf, add_special_tokens=False),
                                    "s2_ctl": tok.encode(pc, add_special_tokens=False)}) + "\n")
                n += 1
            info[s] = {"rows": len(rows), "step2_rows": n}
    with tarfile.open(HERE / "ft_test.tgz", "w:gz") as t:
        t.add(HERE / "ft_test" / "ft", arcname="ft")
    print(json.dumps(info), "\nPACKAGE READY:", HERE / "ft_test.tgz")


if __name__ == "__main__":
    main()
