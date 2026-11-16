"""In-cluster load test for Experiment 10 (run inside the serve pod, next to vLLM: no Mac tunnel in the path).

    /work/venv_vllm/bin/python replay_load.py --out results 1x1 4x20 8x20 8x40

Each "WxN" run puts N checks of brief B13 (100 rows, the same 5 systems the app proposes: b13_rows.json) in a
queue at once and runs them with W worker processes. A worker runs a check exactly like the app's worker
(nawat/worker.py run_job): step 1 for every row through a pool as wide as the GPU's concurrency (128), then step 2
for the rows step 1 kept, calling the same functions (nawat.backends.run_step1 / run_step2 / check) with the same
prompts, tokenizers, retries and limits. Like the app, each worker is its own process with its own client.

Left out on purpose (small next to the model time; measured in the app runs): the API, PostgreSQL saves and lease
renewals. So the times here are the model + queue part of the app's times. The 4x20 run checks that: it is the
same load as phase C's valid 4-worker run in the app (p95 230 s).
"""

import argparse
import json
import multiprocessing as mp
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault(
    "NAWAT_DSN", "unused"
)  # the app's settings insist on these; nothing here uses them
os.environ.setdefault("NAWAT_DEMO_PASSWORD", "unused")
os.environ.setdefault("NAWAT_DATA", str(HERE / "data"))
os.environ.setdefault("NAWAT_BACKEND", "gpu")
os.environ.setdefault("NAWAT_GPU_STEP1_URL", "http://127.0.0.1:18431")
os.environ.setdefault("NAWAT_GPU_STEP2_URL", "http://127.0.0.1:18432")
os.environ.setdefault(
    "NAWAT_GPU_KEY", os.environ.get("VLLM_KEY", "")
)  # the serve pod's own key; never printed
sys.path.insert(0, str(HERE / "api"))
sys.path.insert(0, str(HERE))


def manifest():
    from nawat.release_manifests import RELEASES

    return RELEASES["v2"]["manifest"]


def run_check(rows, man, servers):
    """worker.run_job without the database: (per-phase times, row results)."""
    from nawat import backends as be
    from nawat.config import settings

    kept, out = [], {}
    t0 = time.time()

    def one_step1(r):
        try:
            p, keep, _server, ms = be.run_step1(r, man, servers)
        except be.RowFailed as e:
            out[r["row_key"]] = {"status": "failed", "failure": str(e)}
            return
        if keep:
            kept.append((r, p))
        else:
            out[r["row_key"]] = {
                "status": "ok",
                "label": "no_bearing",
                "p_yes": p,
                "tokens": 0,
                "s1_ms": ms,
            }

    def one_step2(item):
        r, p = item
        try:
            label, quote, _text, tokens, _server, ms = be.run_step2(r, man, servers)
            label, quote = be.check(r, label, quote, man)
            out[r["row_key"]] = {
                "status": "ok",
                "label": label,
                "p_yes": p,
                "tokens": tokens,
                "s2_ms": ms,
            }
        except be.RowFailed as e:
            out[r["row_key"]] = {"status": "failed", "failure": str(e), "p_yes": p}

    width = max(1, max(settings.concurrency.get(s.name, 8) for s in servers))
    with ThreadPoolExecutor(width) as ex:
        for f in [ex.submit(one_step1, r) for r in rows]:
            f.result()
    t1 = time.time()
    with ThreadPoolExecutor(width) as ex:
        for f in [ex.submit(one_step2, x) for x in list(kept)]:
            f.result()
    t2 = time.time()
    return {
        "step1_s": round(t1 - t0, 2),
        "step2_s": round(t2 - t1, 2),
        "to_step2": len(kept),
    }, out


def worker(me, queue, results, rows):
    from nawat import backends as be

    servers = [
        be.backends()["gpu"]
    ]  # this process's own client and 128 slots, as one app worker process
    man = manifest()
    while True:
        job = queue.get()
        if job is None:
            return
        claimed = time.time()
        try:
            times, out = run_check(rows, man, servers)
            status = "draft"
        except Exception as e:  # noqa: BLE001  (record it, keep the worker alive, like release_after_error)
            times, out, status = {}, {}, f"error: {type(e).__name__}: {e}"
        done = time.time()
        results.put(
            {
                "check": job["check"],
                "worker": me,
                "status": status,
                "submitted": job["submitted"],
                "claimed": claimed,
                "finished": done,
                "wait_s": round(claimed - job["submitted"], 2),
                "total_s": round(done - job["submitted"], 2),
                **times,
                "rows_failed": sum(r["status"] == "failed" for r in out.values()),
                "failures": sorted(
                    {r["failure"] for r in out.values() if r["status"] == "failed"}
                ),
                "rows": [{"row_key": k, **v} for k, v in sorted(out.items())],
            }
        )


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def one_run(workers, n, rows, ctx):
    queue, results = ctx.Queue(), ctx.Queue()
    procs = [
        ctx.Process(target=worker, args=(w, queue, results, rows))
        for w in range(workers)
    ]
    for p in procs:
        p.start()
    time.sleep(
        20
    )  # let every worker import transformers and load the tokenizers before the clock starts
    t0 = time.time()
    for k in range(n):
        queue.put({"check": k, "submitted": t0})
    res = [results.get() for _ in range(n)]
    wall = time.time() - t0
    for _ in procs:
        queue.put(None)
    for p in procs:
        p.join(60)
    res.sort(key=lambda r: r["check"])
    summary = {
        "workers": workers,
        "n": n,
        "draft": sum(r["status"] == "draft" for r in res),
        "errors": [r["status"] for r in res if r["status"] != "draft"],
        "total_p50_s": pct([r["total_s"] for r in res], 0.5),
        "total_p95_s": pct([r["total_s"] for r in res], 0.95),
        "total_max_s": round(max(r["total_s"] for r in res), 1),
        "wait_p50_s": pct([r["wait_s"] for r in res], 0.5),
        "step1_p50_s": pct([r.get("step1_s") for r in res], 0.5),
        "step2_p50_s": pct([r.get("step2_s") for r in res], 0.5),
        "rows_failed": sum(r["rows_failed"] for r in res),
        "failures": sorted({f for r in res for f in r["failures"]}),
        "checks_per_min": round(n / wall * 60, 1),
        "wall_s": round(wall, 1),
        "under_180_s": sum(r["total_s"] <= 180 for r in res),
    }
    return summary, res


def servers_up(timeout_s):
    import httpx

    h = {"Authorization": f"Bearer {os.environ['NAWAT_GPU_KEY']}"}
    end = time.time() + timeout_s
    while time.time() < end:
        try:
            if all(
                httpx.get(
                    f"{os.environ[v]}/v1/models", headers=h, timeout=5
                ).status_code
                == 200
                for v in ("NAWAT_GPU_STEP1_URL", "NAWAT_GPU_STEP2_URL")
            ):
                return True
        except httpx.HTTPError:
            pass
        time.sleep(10)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="WxN: W workers, N checks at once")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from vllm_metrics import snap

    def log(msg):
        line = f"{time.strftime('%H:%M:%S', time.gmtime())} {msg}"
        print(line, flush=True)
        with (out / "incluster.log").open("a") as f:
            f.write(line + "\n")

    rows = json.loads((HERE / "b13_rows.json").read_text())["rows"]
    log(f"waiting for the vLLM servers ({len(rows)} rows per check)")
    if not servers_up(1500):
        log("servers not answering after 25 min; stopping")
        sys.exit(1)
    log("servers up")
    ctx = mp.get_context("spawn")
    step2 = os.environ["NAWAT_GPU_STEP2_URL"]
    for spec in a.runs:
        w, n = (int(x) for x in spec.lower().split("x"))
        tag = f"I{w}_load{n}" if n > 1 else f"I{w}_single"
        before = snap(step2)
        summary, res = one_run(w, n, rows, ctx)
        after = snap(step2)
        (out / f"{tag}.json").write_text(
            json.dumps({"tag": tag, "summary": summary, "checks": res}, indent=1)
        )
        (out / f"m_{tag}_before.json").write_text(json.dumps(before))
        (out / f"m_{tag}_after.json").write_text(json.dumps(after))
        log(
            f"{tag}: "
            + json.dumps({k: v for k, v in summary.items() if k != "failures"})
        )
        for f in summary["failures"][:5]:
            log(f"  failure: {f[:200]}")
    log("done")


if __name__ == "__main__":
    main()
