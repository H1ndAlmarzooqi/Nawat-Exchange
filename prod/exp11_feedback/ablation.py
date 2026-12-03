"""Experiment 11 (a): one-variable-at-a-time ablation of the GPU serving choices (Initial Implementation feedback 6-7).

Runs INSIDE the serve pod, next to vLLM (as Experiment 10 phase I), with the app's own model code
(nawat.backends.run_step1 / run_step2 / check, same prompts, tokenizers, retries and limits) on brief B13's
100 rows (../exp10_scale/incluster/b13_rows.json, the rows and 5 systems the app builds).

    /work/venv_vllm/bin/python ablation.py --out results --reps 3 A B        # on the servers started for A and B

Setups (the server side - prefix caching on/off, one card or tensor parallelism - is set when the pod starts;
this script sets the client side):

    A  rows one at a time, no step-1 filter (every row to step 2)            server: one card for step 2, no prefix cache
    B  A + rows sent together (the app's 128 in flight)                      same server as A
    C  B + prefix caching                                                    server: one card, prefix cache on
    D  C + step-1 filter (the deployed two-step cascade)                     same server as C
    E  D + tensor parallelism (step 2 over 2 cards) = the deployed setup     server: TP=2, prefix cache on

Each repeat is one B13 check alone. A fresh vLLM `cache_salt` per repeat keeps one repeat from reusing the
previous repeat's cached prompts: prefix caching then only helps inside a check (shared instructions,
examples and brief across rows), which is what a new brief gets in real use. One unmeasured warm-up check per
server start comes first.

Per repeat it saves: wall time per stage, rows sent to step 2, prompt and generated tokens and prefix-cache hit
share from vLLM's own counters (both servers), per-card GPU utilisation sampled every 0.5 s (busy GPU-seconds),
and every row's final label.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("NAWAT_DSN", "unused")  # the app's settings insist on these; nothing here uses them
os.environ.setdefault("NAWAT_DEMO_PASSWORD", "unused")
os.environ.setdefault("NAWAT_DATA", str(HERE / "data"))
os.environ.setdefault("NAWAT_BACKEND", "gpu")
os.environ.setdefault("NAWAT_GPU_STEP1_URL", "http://127.0.0.1:18431")
os.environ.setdefault("NAWAT_GPU_STEP2_URL", "http://127.0.0.1:18432")
os.environ.setdefault("NAWAT_GPU_KEY", os.environ.get("VLLM_KEY", ""))  # the pod's own key; never printed
sys.path.insert(0, str(HERE / "api"))
sys.path.insert(0, str(HERE))

SETUPS = {  # setup -> (rows together?, step-1 filter?)
    "A": (False, False),
    "B": (True, False),
    "C": (True, False),
    "D": (True, True),
    "E": (True, True),
}
SALT = {"value": None}


def salted_post():
    """Add the current cache_salt to every completion request the app's client sends."""
    from nawat import backends as be

    orig = be.LiveBackend._post

    def _post(self, model, body):
        if SALT["value"]:
            body = {**body, "cache_salt": SALT["value"]}
        return orig(self, model, body)

    be.LiveBackend._post = _post


class GpuTrace:
    """nvidia-smi every 0.5 s: busy GPU-seconds per card = sum of utilisation x interval."""

    def __init__(self):
        self.samples, self.stop = [], threading.Event()
        self.t = threading.Thread(target=self.run, daemon=True)

    def run(self):
        p = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=index,utilization.gpu,memory.used", "--format=csv,noheader,nounits", "-lms", "500"],
            stdout=subprocess.PIPE, text=True,
        )
        for line in p.stdout:
            if self.stop.is_set():
                break
            try:
                i, u, m = (int(x) for x in line.split(","))
            except ValueError:
                continue
            self.samples.append((time.time(), i, u, m))
        p.terminate()

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.stop.set()
        self.t.join(3)

    def busy(self):
        out = {}
        for i in sorted({s[1] for s in self.samples}):
            xs = [s for s in self.samples if s[1] == i]
            out[str(i)] = {
                "busy_gpu_s": round(sum(u / 100 * 0.5 for _, _, u, _ in xs), 1),
                "util_mean": round(sum(u for _, _, u, _ in xs) / len(xs), 1),
                "mem_max_mib": max(m for *_, m in xs),
            }
        return out


def run_check(rows, man, servers, together, use_filter):
    from nawat import backends as be

    width = 128 if together else 1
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
            out[r["row_key"]] = {"status": "ok", "label": "no_bearing", "p_yes": p, "tokens": 0, "step2": False}

    def one_step2(item):
        r, p = item
        try:
            label, quote, _text, tokens, _server, ms = be.run_step2(r, man, servers)
            label, quote = be.check(r, label, quote, man)
            out[r["row_key"]] = {"status": "ok", "label": label, "p_yes": p, "tokens": tokens, "s2_ms": ms, "step2": True}
        except be.RowFailed as e:
            out[r["row_key"]] = {"status": "failed", "failure": str(e), "p_yes": p, "step2": True}

    if use_filter:
        with ThreadPoolExecutor(width) as ex:
            list(ex.map(one_step1, rows))
    else:
        kept = [(r, None) for r in rows]
    t1 = time.time()
    with ThreadPoolExecutor(width) as ex:
        list(ex.map(one_step2, list(kept)))
    t2 = time.time()
    return {"total_s": round(t2 - t0, 2), "step1_s": round(t1 - t0, 2), "step2_s": round(t2 - t1, 2), "to_step2": len(kept)}, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("setups", nargs="+", choices=sorted(SETUPS))
    ap.add_argument("--out", default="results")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--server", default="", help="what the pod runs, recorded with the results")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def log(msg):
        line = f"{time.strftime('%H:%M:%S', time.gmtime())} {msg}"
        print(line, flush=True)
        with (out / "ablation.log").open("a") as f:
            f.write(line + "\n")

    from replay_load import servers_up  # Experiment 10 phase I wait, unchanged
    from nawat import backends as be
    from nawat.release_manifests import RELEASES
    from vllm_metrics import diff, snap

    salted_post()
    rows = json.loads((HERE / "b13_rows.json").read_text())["rows"]
    man = RELEASES["v2"]["manifest"]
    servers = [be.backends()["gpu"]]
    log(f"waiting for the vLLM servers ({len(rows)} rows per check; {a.server})")
    if not servers_up(1500):
        log("servers not answering after 25 min; stopping")
        sys.exit(1)
    s1url, s2url = os.environ["NAWAT_GPU_STEP1_URL"], os.environ["NAWAT_GPU_STEP2_URL"]
    SALT["value"] = "warmup-" + uuid.uuid4().hex
    t = time.time()
    run_check(rows, man, servers, True, True)
    log(f"warm-up check (not measured) {time.time() - t:.1f} s")
    for s in a.setups:
        together, use_filter = SETUPS[s]
        for k in range(1, a.reps + 1):
            SALT["value"] = f"{s}{k}-" + uuid.uuid4().hex
            m1a, m2a = snap(s1url), snap(s2url)
            with GpuTrace() as gt:
                times, res = run_check(rows, man, servers, together, use_filter)
            m1b, m2b = snap(s1url), snap(s2url)
            rec = {
                "setup": s, "rep": k, "server": a.server, "together": together, "step1_filter": use_filter,
                **times,
                "rows_failed": sum(r["status"] == "failed" for r in res.values()),
                "failures": sorted({r["failure"] for r in res.values() if r["status"] == "failed"}),
                "step1_vllm": diff(m1a, m1b), "step2_vllm": diff(m2a, m2b), "gpu": gt.busy(),
                "rows": [{"row_key": key, **v} for key, v in sorted(res.items())],
            }
            (out / f"{s}_rep{k}.json").write_text(json.dumps(rec, indent=1))
            log(
                f"{s} rep {k}: {times['total_s']} s (step 1 {times['step1_s']}, step 2 {times['step2_s']}), "
                f"step-2 rows {times['to_step2']}, failed {rec['rows_failed']}, "
                f"step-2 tokens in/out {rec['step2_vllm']['prompt_tokens']:.0f}/{rec['step2_vllm']['generated_tokens']:.0f}, "
                f"prefix hits {rec['step2_vllm']['prefix_cache_hit_share']}, busy GPU-s {json.dumps({i: g['busy_gpu_s'] for i, g in rec['gpu'].items()})}"
            )
    log("done")


if __name__ == "__main__":
    main()
