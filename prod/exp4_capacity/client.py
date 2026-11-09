"""Experiment 4 client (copy of the Experiment 3 client with ONE change: step 1 and step 2 use separate
connection pools, so short step-1 requests never wait behind long step-2 requests). Experiment 3 client (runs on the GPU node, inside /data/nawat/venv). Sends one or more assessments to the two
vLLM servers started by run.sh and saves timings and raw answers. No NLP code needed here: the prompts arrive as
token IDs built on the Mac by prepare.py with the exact code used for the Mac results.

  python client.py --set b13|g --mode seq|batch [--copies K] [--reps R] --tag NAME
seq   = rows one at a time (baseline). batch = every row of an assessment sent at once (step 1, then step 2).
copies = K assessments submitted at the same moment (load test)."""
import argparse
import asyncio
import json
import math
import os
import statistics
import subprocess
import time
from pathlib import Path

import httpx

E = Path(__file__).resolve().parent
KEY = os.environ["VLLM_KEY"]
HDR = {"Authorization": f"Bearer {KEY}"}
S1, S2 = f"http://127.0.0.1:{os.environ.get('P1', '18431')}", f"http://127.0.0.1:{os.environ.get('P2', '18432')}"
META = json.loads((E / "data" / "meta.json").read_text())


RETRIES = {"count": 0}


async def post(c, url, body):
    """A request that lost its connection (no answer) is re-sent, at most 3 times; answered requests are never re-run."""
    for k in range(4):
        try:
            return await c.post(url, headers=HDR, json=body)
        except httpx.TransportError:
            if k == 3:
                raise
            RETRIES["count"] += 1
            await asyncio.sleep(5)


async def step1(c, ids):
    t = time.perf_counter()
    r = await post(c, f"{S1}/v1/completions",
                   {"model": "step1", "prompt": ids, "max_tokens": 1, "temperature": 0, "logprobs": 20})
    r.raise_for_status()
    top = r.json()["choices"][0]["logprobs"]["top_logprobs"][0]
    y, n = top.get(META["yes_token"]), top.get(META["no_token"])
    if y is None and n is None:
        p = None
    elif n is None:
        p = 1.0
    elif y is None:
        p = 0.0
    else:
        p = 1 / (1 + math.exp(n - y))  # same as the Mac: sigmoid(logit_yes - logit_no)
    return p, time.perf_counter() - t


async def step2(c, ids):
    t = time.perf_counter()
    r = await post(c, f"{S2}/v1/completions", {"model": "step2", "prompt": ids, "max_tokens": 1500, "temperature": 0,
                                                "skip_special_tokens": False})
    r.raise_for_status()
    j = r.json()
    ch = j["choices"][0]
    return ch["text"], j["usage"]["completion_tokens"], ch.get("finish_reason"), time.perf_counter() - t


async def assessment(cc, rows, mode):
    c1, c2 = cc
    thr = META["threshold"]
    T0 = time.perf_counter()
    if mode == "seq":
        s1 = [await step1(c1, r["s1"]) for r in rows]
    else:
        s1 = await asyncio.gather(*(step1(c1, r["s1"]) for r in rows))
    T1 = time.perf_counter()
    out = [{"row_id": r["row_id"], "p_yes": p, "step1": "yes" if p is not None and p >= thr else "no",
            "step1_s": round(s, 3)} for r, (p, s) in zip(rows, s1)]
    keep = [i for i, o in enumerate(out) if o["step1"] == "yes"]
    if mode == "seq":
        s2 = [await step2(c2, rows[i]["s2"]) for i in keep]
    else:
        s2 = await asyncio.gather(*(step2(c2, rows[i]["s2"]) for i in keep))
    T2 = time.perf_counter()
    for i, (text, g, fin, s) in zip(keep, s2):
        out[i].update(raw=text, gen_tokens=g, finish=fin, step2_s=round(s, 2))
    gen = sum(o.get("gen_tokens", 0) for o in out)
    return {"total_s": round(T2 - T0, 2), "step1_s": round(T1 - T0, 2), "step2_s": round(T2 - T1, 2),
            "rows": len(rows), "rows_step2": len(keep), "p_yes_missing": sum(o["p_yes"] is None for o in out),
            "generated_tokens": gen, "slowest_step2_row_s": max((x[3] for x in s2), default=0),
            "hit_max_tokens": sum(o.get("finish") == "length" for o in out), "answers": out}


async def metrics():
    async with httpx.AsyncClient(timeout=10) as c:
        m = {}
        for name, url in (("step1", S1), ("step2", S2)):
            txt = (await c.get(f"{url}/metrics")).text
            for line in txt.splitlines():
                if line.startswith("#"):
                    continue
                if any(k in line for k in ("prefix_cache", "prompt_tokens_total", "generation_tokens_total")):
                    k, v = line.rsplit(" ", 1)
                    m[f"{name}:{k}"] = float(v)
        return m


def gpu_mem():
    q = subprocess.run(["nvidia-smi", "-i", os.environ.get("GPU", "7"), "--query-gpu=memory.used,memory.total",
                        "--format=csv,noheader"], capture_output=True, text=True)
    return q.stdout.strip()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--mode", choices=["seq", "batch"], required=True)
    ap.add_argument("--copies", type=int, default=1)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--tag", required=True)
    a = ap.parse_args()
    rows = [json.loads(l) for l in (E / "data" / f"{a.set}.jsonl").read_text().splitlines()]
    reps = []
    # 256 open connections at most: 20 assessments x ~100 rows would exceed the open-file limit;
    # vLLM runs at most 256 sequences at once anyway, so the cap does not slow anything down
    # Experiment 3 used ONE pool of 256 connections for both servers. Under 20 assessments at once, long step-2
    # requests held the connections and step-1 requests queued in the client (step 1 took 140 s of 230 s while the
    # step-1 server sat idle). Now each server gets its own pool; step 2's cap follows --max-num-seqs (S2_CONN).
    l1 = httpx.Limits(max_connections=128, max_keepalive_connections=128)
    l2 = httpx.Limits(max_connections=int(os.environ.get("S2_CONN", "256")), max_keepalive_connections=256)
    async with httpx.AsyncClient(timeout=httpx.Timeout(900.0), limits=l1) as c1, \
            httpx.AsyncClient(timeout=httpx.Timeout(900.0), limits=l2) as c2:
        c = (c1, c2)
        for k in range(a.reps):
            m0 = await metrics()
            t = time.perf_counter()
            res = await asyncio.gather(*(assessment(c, rows, a.mode) for _ in range(a.copies)))
            wall = time.perf_counter() - t
            m1 = await metrics()
            totals = sorted(x["total_s"] for x in res)
            rep = {"rep": k + 1, "wall_s": round(wall, 2), "assessment_s_p50": statistics.median(totals),
                   "assessment_s_p95": totals[min(len(totals) - 1, math.ceil(0.95 * len(totals)) - 1)],
                   "assessment_s_max": totals[-1], "gpu_memory": gpu_mem(),
                   "metrics_delta": {kk: m1[kk] - m0.get(kk, 0) for kk in m1}, "assessments": res}
            reps.append(rep)
            print(f"{a.tag} rep {k + 1}: wall {wall:.1f}s, per assessment p50 {rep['assessment_s_p50']}s "
                  f"p95 {rep['assessment_s_p95']}s, step-2 rows {res[0]['rows_step2']}, "
                  f"max-token hits {sum(x['hit_max_tokens'] for x in res)}", flush=True)
    (E / "results").mkdir(exist_ok=True)
    (E / "results" / f"{a.tag}.json").write_text(json.dumps(
        {"tag": a.tag, "set": a.set, "mode": a.mode, "copies": a.copies, "env_batch_invariant": os.environ.get("VLLM_BATCH_INVARIANT"),
         "threshold": META["threshold"], "resent_after_lost_connection": RETRIES["count"],
         "reps": reps}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
