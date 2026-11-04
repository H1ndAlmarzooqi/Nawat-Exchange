"""The two prompts, copied exactly from the NLP code that produced the measured results
(prompt_test/run_prompts.py build_row, finetune/fair.py retrieve and chat, finetune/improve.py
label_messages and examples). Do not edit the wording here: the release checks are only valid
for these exact prompts. tests/test_prompts.py compares the token IDs with Experiment 3's.
"""
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .config import settings

TOP_OTHER = 2   # fair.py: the part's own quotes plus the 2 best other quotes, for step 2


def is_synthetic(pid, text):
    return ".S" in pid or "[synthetic]" in text.lower()


def build_row(row):
    """Same row layout as model_check.py, without the rubric; synthetic quotes are marked."""
    own = row["part_passage_ids"]
    order = own + [pid for pid in row["passages"] if pid not in own]
    lines = [
        f"Client brief: {row['brief_description']}",
        f"Requirement: {row['requirement']}",
        f"Priority: {'must-have' if row['mandatory'] else 'nice-to-have'}",
        f"System: {row['system']}",
        f"Maturity: {row['maturity']}",
        f"Part ({row['part_kind']}): {row['part_description']}",
        "",
        "Quotes (this part's own quotes first):",
    ]
    for pid in order:
        text = row["passages"][pid]
        tags = (" [this part]" if pid in own else "") + (" [synthetic]" if is_synthetic(pid, text) and "[synthetic]" not in text.lower() else "")
        lines.append(f"[{pid}]{tags} {text}")
    return "\n".join(lines)


def _tok(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2]


def bm25(query, docs, k1=1.2, b=0.75):
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter(w for d in docs for w in set(d))
    out = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for w in set(query):
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
        out.append(s)
    return out


def retrieve(row):
    """Copy of row keeping the part's own quotes plus the TOP_OTHER best-matching other quotes."""
    own = row["part_passage_ids"]
    others = [p for p in row["passages"] if p not in own]
    sc = bm25(_tok(row["requirement"] + " " + row["part_description"]), [_tok(row["passages"][p]) for p in others])
    keep = set(own) | {p for _, p in sorted(zip(sc, others), key=lambda x: -x[0])[:TOP_OTHER]}
    r = dict(row)
    r["passages"] = {p: t for p, t in row["passages"].items() if p in keep}
    return r


@lru_cache(maxsize=1)
def _texts():
    d = Path(settings.data_dir) / "prompt"
    return ((d / "step1_rules.txt").read_text(),
            (d / "rules_v3.txt").read_text().strip(),
            json.loads((d / "examples12.json").read_text()))


def step1_messages(row):
    """fair.chat(tok, STEP1_RULES, row): all of the profile's quotes, reasoning off."""
    rules = _texts()[0]
    return [{"role": "system", "content": rules}, {"role": "user", "content": build_row(row)}]


def step2_messages(row):
    """improve.label_messages(row, rules_v3, 12 examples) on searched quotes, reasoning on."""
    _, rules, exs = _texts()
    msgs = [{"role": "system", "content": rules}]
    for ex in exs:
        msgs += [{"role": "user", "content": build_row(retrieve(ex))},
                 {"role": "assistant", "content": json.dumps({"label": ex["gold_label"], "evidence": ex["gold_evidence"]})}]
    msgs.append({"role": "user", "content": build_row(retrieve(row))})
    return msgs


def parse(text):
    """model_check.parse: the JSON answer after the reasoning, or None."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"\{.*?\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    label = str(obj.get("label", "")).strip().lower().replace(" ", "_").replace("-", "_")
    if label not in ("no_bearing", "reusable", "adaptable", "conflict", "unknown"):
        return None
    ev = obj.get("evidence")
    if isinstance(ev, str) and ev.strip().lower() in ("", "null", "none"):
        ev = None
    return {"label": label, "evidence": ev}
