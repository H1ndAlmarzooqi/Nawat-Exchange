"""The worker's prompts, as token IDs, must equal the ones Experiment 3 sent to vLLM for brief B13
(100 rows, step 1 and v2's step 2). Skipped until data/tokenizers/ holds the tokenizer files
(exported on the Mac with macserver/serve.py --export-tokenizers)."""
import json
from pathlib import Path

import pytest

from nawat import backends as be
from nawat.config import settings
from nawat.seed import RELEASES
from nawat.snapshot import snapshot

SAVED = Path(__file__).parent / "data" / "b13_token_ids.jsonl"


@pytest.mark.skipif(not (Path(settings.data_dir) / "tokenizers" / "qwen3-30b-a3b").exists(),
                    reason="tokenizer files not exported yet")
def test_b13_token_ids_match_experiment_3():
    snap = snapshot()
    ex = next(e for e in snap.examples if e["id"] == "B13")
    pids = snap.rank(ex["title"], ex["sector"], ex["description"], ex["requirements"])[:5]
    rows = {r["row_key"]: r for r in snap.build_rows(ex["requirements"], pids, ex["description"])}
    saved = [json.loads(l) for l in SAVED.read_text().splitlines()]
    assert len(saved) == len(rows) == 100
    bad1 = bad2 = 0
    for s in saved:
        _, req, _, comp = s["row_id"].split("-")
        row = rows[f"{req}|{comp}"]
        bad1 += be.step1_ids(row) != s["s1"]
        bad2 += be.step2_ids(row, RELEASES["v2"]["manifest"]) != s["s2"]
    assert (bad1, bad2) == (0, 0)
