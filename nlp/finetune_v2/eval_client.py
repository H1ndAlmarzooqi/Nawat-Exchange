"""Sends a fold's step-2 prompts to the vLLM server (all rows at once, greedy, like the shipping setup) and saves raw
answers. --model step2 uses today's v2 prompt (s2_ctl); --model ft uses the LoRA adapter with its own prompt (s2_ft).
  python eval_client.py --fold F1 --model step2|ft --tag NAME"""
import argparse
import asyncio
import json
import os
import time
from pathlib import Path

import httpx

E = Path(__file__).resolve().parent
HDR = {"Authorization": f"Bearer {os.environ['VLLM_KEY']}"}
URL = f"http://127.0.0.1:{os.environ.get('P2', '18432')}/v1/completions"


async def one(c, model, ids):
    for k in range(4):
        try:
            t = time.perf_counter()
            r = await c.post(URL, headers=HDR, json={"model": model, "prompt": ids, "max_tokens": 1500,
                                                     "temperature": 0, "skip_special_tokens": False})
            r.raise_for_status()
            j = r.json()
            return {"raw": j["choices"][0]["text"], "gen_tokens": j["usage"]["completion_tokens"],
                    "finish": j["choices"][0].get("finish_reason"), "s": round(time.perf_counter() - t, 2)}
        except httpx.TransportError:
            if k == 3:
                raise
            await asyncio.sleep(5)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fold", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    a = ap.parse_args()
    rows = [json.loads(l) for l in (E / "data" / f"eval_{a.fold}.jsonl").read_text().splitlines()]
    key = "s2_ctl" if a.model == "step2" else "s2_ft"
    lim = httpx.Limits(max_connections=256, max_keepalive_connections=256)
    async with httpx.AsyncClient(timeout=httpx.Timeout(1800.0), limits=lim) as c:
        t = time.perf_counter()
        res = await asyncio.gather(*(one(c, a.model, r[key]) for r in rows))
        wall = time.perf_counter() - t
    out = [dict(row_id=r["row_id"], **x) for r, x in zip(rows, res)]
    (E / "results").mkdir(exist_ok=True)
    (E / "results" / f"{a.tag}.json").write_text(json.dumps({"tag": a.tag, "fold": a.fold, "model": a.model,
                                                              "wall_s": round(wall, 1), "answers": out}, indent=1))
    print(f"{a.tag}: {len(out)} rows in {wall:.0f} s, {sum(x['gen_tokens'] for x in out)} tokens, "
          f"max-token hits {sum(x['finish'] == 'length' for x in out)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
