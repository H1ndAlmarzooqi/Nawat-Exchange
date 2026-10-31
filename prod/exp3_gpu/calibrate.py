"""Experiment 3, run 2: re-pick the step-1 cutoff on the GPU with exactly the Mac procedure (fair.pick_threshold):
score the 61 validation rows of the fair round (fair_val, never used for training or testing) with the step-1 server,
then take the largest cutoff that still keeps at least 90% of the related validation rows.
The new cutoff is written into data/meta.json (the Mac cutoff is kept as mac_threshold); later client runs use it."""
import asyncio
import json
import math

import httpx

import client

MIN_RECALL = 0.9  # as in fair.py


async def main():
    E = client.E
    rows = [json.loads(l) for l in (E / "data" / "val.jsonl").read_text().splitlines()]
    related = json.loads((E / "data" / "val_related.json").read_text())
    async with httpx.AsyncClient(timeout=httpx.Timeout(900.0)) as c:
        res = await asyncio.gather(*(client.step1(c, r["s1"]) for r in rows))
    vs = [(p, related[r["row_id"]]) for r, (p, _) in zip(rows, res)]
    rel = sorted(p for p, g in vs if g)
    thr = rel[math.floor(len(rel) * (1 - MIN_RECALL))]
    meta = json.loads((E / "data" / "meta.json").read_text())
    out = {"gpu_threshold": round(thr, 4), "mac_threshold": meta["threshold"],
           "val_related_kept": f"{sum(p >= thr for p, g in vs if g)}/{sum(g for _, g in vs)}",
           "val_no_bearing_caught": f"{sum(p < thr for p, g in vs if not g)}/{sum(not g for _, g in vs)}",
           "val_related_kept_at_mac_threshold": f"{sum(p >= meta['threshold'] for p, g in vs if g)}/{sum(g for _, g in vs)}",
           "val_no_bearing_caught_at_mac_threshold": f"{sum(p < meta['threshold'] for p, g in vs if not g)}/{sum(not g for _, g in vs)}",
           "rows": [{"row_id": r["row_id"], "p_yes": p, "related": g} for r, (p, g) in zip(rows, vs)]}
    (E / "results").mkdir(exist_ok=True)
    (E / "results" / "calibration.json").write_text(json.dumps(out, indent=1))
    meta.update(mac_threshold=meta["threshold"], threshold=round(thr, 4))
    (E / "data" / "meta.json").write_text(json.dumps(meta, indent=1))
    print("step-1 cutoff on the GPU:", {k: v for k, v in out.items() if k != "rows"}, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
