"""Builds prototype/data from the project files: the frozen snapshot (31 profiles),
the example briefs (gold fields stripped), and the replay answers from Experiment 1.

    python tools/build_data.py --project /path/to/nawat --out data
"""

import argparse
import json
import re
from pathlib import Path

ANSWER = re.compile(r'\{[^{}]*"label"[^{}]*\}')


def norm(text):
    return re.sub(r"\s+", " ", text.strip().lower())


def final_answer(raw):
    """The JSON answer after the reasoning, or None."""
    tail = raw.split("</think>")[-1]
    found = ANSWER.findall(tail)
    if not found:
        return None
    try:
        return json.loads(found[-1])
    except json.JSONDecodeError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    src, out = Path(a.project), Path(a.out)
    (out / "replay").mkdir(parents=True, exist_ok=True)

    profiles = json.loads((src / "labelling/data/profiles.json").read_text())
    (out / "profiles.json").write_text(json.dumps(profiles, ensure_ascii=False, indent=1))

    briefs = json.loads((src / "labelling/data/briefs.json").read_text())
    briefs += json.loads((src / "labelling/newtest/briefs_new.json").read_text())
    keep = ("id", "title", "sector", "description", "requirements")
    (out / "examples.json").write_text(json.dumps([{k: b[k] for k in keep} for b in briefs], ensure_ascii=False, indent=1))

    exp = src / "architecture/exp1_batching"
    rows = {r["row_id"]: r for r in json.loads((exp / "rows.json").read_text())}
    for release in ("v1", "v2"):
        res = json.loads((exp / f"results_{release}_seq_1.json").read_text())
        answers = {}
        for r in res["rows"]:
            row = rows[r["row_id"]]
            comp = r["row_id"].split("-")[-1]
            ans = final_answer(r["raw"]) if r["step1"] == "yes" else None
            answers[f"{norm(row['requirement'])}|{comp}"] = {
                "source_row": r["row_id"],
                "p_yes": r["p_yes"],
                "step1": r["step1"],
                "label": r["label"],
                "evidence": (ans or {}).get("evidence"),
                "reasoning": r["raw"],
                "tokens_out": r["gen_tokens"],
            }
        meta = {k: res[k] for k in ("release", "step1_model", "step1_threshold", "step2_model", "total_seconds")}
        meta["source"] = "Architecture Experiment 1, brief B13, one row at a time on the Mac"
        (out / "replay" / f"{release}.json").write_text(json.dumps({"meta": meta, "answers": answers}, ensure_ascii=False, indent=1))
        print(release, len(answers), "answers")


if __name__ == "__main__":
    main()
