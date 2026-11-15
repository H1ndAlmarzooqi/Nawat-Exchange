"""Held-out scores split by whether the capability profile was seen in training.

The NLP proposal promised splits at both the initiative and the capability level.
The held-out briefs (B4, B7, B9) are unseen initiatives, but some of their
profiles also appear in training briefs. This script re-scores the existing
held-out predictions (no new model runs) on two slices:
  unseen - rows whose profile has no labelled row in any training brief
           (the Qwen prompts' 12 worked examples all come from training briefs,
           so their profiles are already counted as seen)
  seen   - the rest
Scoring is cross_encoder.score, the same macro-F1 used for every reported number.

Usage (repo root): python nlp/unseen_profiles/slice.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "nlp" / "crossenc"))
from cross_encoder import score  # noqa: E402  (stdlib-only at import time)

RUNS = {
    "MoE (Qwen3-30B-A3B)": "nlp/prompt_test/finetune/improve/final/raw_moe_H.json",
    "Qwen3-4B (frozen setup)": "nlp/prompt_test/finetune/fair/raw_I2_test.json",
    "cross-encoder (MiniLM-L-12)": "nlp/crossenc/out/final.json",
}


def profile(row_id):
    return row_id.split("-")[2]


def main():
    briefs = {b["id"]: b["split"] for b in json.load(open(ROOT / "data" / "briefs.json"))}
    labels = json.load(open(ROOT / "data" / "final_labels.json"))
    train_profiles = {profile(r["row_id"]) for r in labels if briefs[r["brief"]] == "train"}

    majority = [dict(r, parsed={"label": "no_bearing", "evidence": None})
                for r in json.load(open(ROOT / RUNS["cross-encoder (MiniLM-L-12)"]))["rows"]]
    runs = {name: json.load(open(ROOT / path))["rows"] for name, path in RUNS.items()}
    runs["majority label (always no_bearing)"] = majority

    out = {"train_profiles": sorted(train_profiles, key=lambda p: int(p[1:])), "slices": {}}
    for name, rows in runs.items():
        unseen = [r for r in rows if profile(r["row_id"]) not in train_profiles]
        seen = [r for r in rows if profile(r["row_id"]) in train_profiles]
        out["slices"][name] = {"all": score(rows), "unseen": score(unseen), "seen": score(seen)}
    first = next(iter(runs.values()))
    out["unseen_profiles"] = sorted({profile(r["row_id"]) for r in first if profile(r["row_id"]) not in train_profiles},
                                    key=lambda p: int(p[1:]))
    json.dump(out, open(Path(__file__).parent / "slice_results.json", "w"), indent=1)

    print(f'unseen profiles: {", ".join(out["unseen_profiles"])}')
    for name, s in out["slices"].items():
        print(f'{name:38s} all {s["all"]["macro_f1"]:.3f} ({s["all"]["rows"]})  '
              f'unseen {s["unseen"]["macro_f1"]:.3f} ({s["unseen"]["rows"]})  '
              f'seen {s["seen"]["macro_f1"]:.3f} ({s["seen"]["rows"]})')


if __name__ == "__main__":
    main()
