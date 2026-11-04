"""Mac model server: the same two calls the worker makes to vLLM, answered by MLX on the Mac,
with the same models, adapter and decoding as Architecture Experiment 1 (one row at a time).

Run with the NLP project's environment, from the project folder:
  .venv/bin/python <prototype>/macserver/serve.py --port 18500
  .venv/bin/python <prototype>/macserver/serve.py --export-tokenizers <prototype>/data/tokenizers

Models: "step1" = Qwen3-4B + the step-1 adapter, "step2" = Qwen3-30B-A3B (v2), "base4b" = Qwen3-4B
without the adapter (v1's step 2, loaded only when first asked for). Requests run one at a time:
the Mac's 29 GB GPU limit does not allow more with v2 loaded (Experiment 1).
"""
import argparse
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT = Path.cwd()
ADAPTER = PROJECT / "prompt_test/finetune/fair/adapters_bearing_bal"
MODELS = {"step1": ("mlx-community/Qwen3-4B-4bit", ADAPTER),
          "base4b": ("mlx-community/Qwen3-4B-4bit", None),
          "step2": ("mlx-community/Qwen3-30B-A3B-4bit", None)}
TOKENIZERS = {"qwen3-4b": "mlx-community/Qwen3-4B-4bit", "qwen3-30b-a3b": "mlx-community/Qwen3-30B-A3B-4bit"}

# MLX streams belong to the thread that made them, so every model call runs on this one thread
# (which also means one request at a time). HTTP stays threaded: /v1/models answers during step 2.
MLX = ThreadPoolExecutor(max_workers=1)
LOADED = {}
TOKENIZER_FILES = ["tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt",
                   "added_tokens.json", "special_tokens_map.json"]


def model(name):
    if name not in LOADED:
        from mlx_lm import load
        repo, adapter = MODELS[name]
        t = time.perf_counter()
        LOADED[name] = load(repo, adapter_path=str(adapter) if adapter else None)
        print(f"loaded {name} in {time.perf_counter() - t:.1f} s", flush=True)
    return LOADED[name]


def step1(name, ids):
    """One forward pass; log-probabilities of the top 20 tokens plus "yes" and "no" (sigmoid of their
    difference is exactly Experiment 1's P(yes))."""
    import mlx.core as mx
    m, tok = model(name)
    logits = m(mx.array(ids)[None])[0, -1].astype(mx.float32)
    lse = mx.logsumexp(logits).item()
    # subtract in Python floats so logp(yes) - logp(no) is exactly Experiment 1's logit difference
    top = mx.argsort(-logits)[:20].tolist()
    yes, no = tok.encode("yes", add_special_tokens=False)[0], tok.encode("no", add_special_tokens=False)[0]
    out = {tok.decode([t]): logits[t].item() - lse for t in top}
    out.update({"yes": logits[yes].item() - lse, "no": logits[no].item() - lse})
    return {"choices": [{"text": "", "logprobs": {"top_logprobs": [out]}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": len(ids), "completion_tokens": 1}}


def generate(name, ids, max_tokens):
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler
    m, tok = model(name)
    text, last = "", None
    for r in stream_generate(m, tok, ids, max_tokens=max_tokens, sampler=make_sampler(temp=0.0)):
        text += r.text
        last = r
    return {"choices": [{"text": text, "finish_reason": last.finish_reason or "stop"}],
            "usage": {"prompt_tokens": len(ids), "completion_tokens": last.generation_tokens}}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/v1/models":
            return self.reply(200, {"data": [{"id": k, "loaded": k in LOADED} for k in MODELS]})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/v1/completions":
            return self.reply(404, {"error": "not found"})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name, ids = body.get("model"), body.get("prompt")
        if name not in MODELS or not isinstance(ids, list):
            return self.reply(400, {"error": "need model in step1/step2/base4b and prompt as token IDs"})
        try:
            if body.get("max_tokens") == 1 and body.get("logprobs"):
                out = MLX.submit(step1, name, ids).result()
            else:
                out = MLX.submit(generate, name, ids, int(body.get("max_tokens", 1500))).result()
            return self.reply(200, out)
        except Exception as e:     # report, keep serving
            return self.reply(500, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18500)
    ap.add_argument("--export-tokenizers", metavar="DIR")
    a = ap.parse_args()
    if a.export_tokenizers:
        # copy the original files: save_pretrained under transformers 5.x writes a format the API's
        # transformers 4.57 cannot read
        from huggingface_hub import snapshot_download
        for name, repo in TOKENIZERS.items():
            src, dst = Path(snapshot_download(repo, allow_patterns=TOKENIZER_FILES)), Path(a.export_tokenizers) / name
            dst.mkdir(parents=True, exist_ok=True)
            for f in TOKENIZER_FILES:
                if (src / f).exists():
                    shutil.copy(src / f, dst / f)
            print(f"saved tokenizer {name}")
        return
    MLX.submit(model, "step1").result()
    MLX.submit(model, "step2").result()
    # the worker sends up to 128 rows at once; Python's default listen backlog of 5 drops them
    ThreadingHTTPServer.request_queue_size = 256
    print(f"Mac model server on http://127.0.0.1:{a.port} (step1, step2 loaded; base4b on first use)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
