"""The live path against stand-in model servers that speak the same API as vLLM: step 1 then
step 2, the per-server cutoff, GPU-to-Mac fallback, and the stage timers. Real tokenizers are
replaced by a stand-in (they are tested in test_prompts.py where the files exist).
"""

import hashlib
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from helpers import drain_queue, login, make_assessment

from nawat import backends as be
from nawat.config import settings


def standin(name, fail_after=None, too_long=False):
    """A fake model server. P(yes) is fixed per prompt; step 2 always answers 'adaptable'."""
    api = FastAPI()
    calls = {"n": 0}

    @api.get("/v1/models")
    def models():
        return {"data": [{"id": "step1"}, {"id": "step2"}]}

    @api.post("/v1/completions")
    async def completions(request: Request):
        body = await request.json()
        calls["n"] += 1
        if fail_after is not None and calls["n"] > fail_after:
            return JSONResponse({"error": "gone"}, status_code=503)
        if body["max_tokens"] == 1:
            h = int(hashlib.sha256(str(body["prompt"]).encode()).hexdigest(), 16) % 100
            y = -1.0 if h < 45 else 1.0  # about half the rows go on to step 2
            return {"choices": [{"logprobs": {"top_logprobs": [{"yes": y, "no": 0.0}]}}]}
        if too_long:
            return {"choices": [{"text": "<think>and so on", "finish_reason": "length"}], "usage": {"completion_tokens": 1500}}
        return {
            "choices": [{"text": f'<think>stand-in {name}</think>\n{{"label": "adaptable", "evidence": null}}', "finish_reason": "stop"}],
            "usage": {"completion_tokens": 7},
        }

    return api, calls


def serve(api, port):
    server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("stand-in did not start")


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(be, "step1_ids", lambda row: [hash(row["row_key"]) % 1000])
    monkeypatch.setattr(be, "step2_ids", lambda row, release: [1, 2, 3])
    started = []

    def setup(gpu_fail_after=None, gpu_up=True, gpu_too_long=False):
        gpu_api, gpu_calls = standin("gpu", gpu_fail_after, gpu_too_long)
        mac_api, mac_calls = standin("mac")
        if gpu_up:
            started.append(serve(gpu_api, 18931))
        started.append(serve(mac_api, 18932))
        for k, v in {
            "gpu_step1_url": "http://127.0.0.1:18931",
            "gpu_step2_url": "http://127.0.0.1:18931",
            "mac_url": "http://127.0.0.1:18932",
            "backend": "auto",
        }.items():
            monkeypatch.setattr(settings, k, v)
        be.backends.cache_clear()
        return gpu_calls, mac_calls

    yield setup
    for s in started:
        s.should_exit = True
    be.backends.cache_clear()
    time.sleep(0.3)


def run_one(app):
    analyst = login(app, "analyst@nawat.test")
    _, _, _, aid = make_assessment(analyst)
    drain_queue()
    return analyst.get(f"/v1/assessments/{aid}").json()


def test_gpu_path_and_timers(app, live):
    gpu_calls, mac_calls = live()
    a = run_one(app)
    assert a["status"] == "draft" and a["rows_failed"] == 0 and mac_calls["n"] == 0
    assert {r["endpoint"] for r in a["rows"]} == {"gpu"}
    kept = [r for r in a["rows"] if r["label"] == "adaptable"]
    assert 20 < len(kept) < 80 and gpu_calls["n"] == 100 + len(kept)
    assert a["build_ms"] is not None and a["step1_done_at"] and a["step2_done_at"]


def test_gpu_down_from_the_start_uses_mac(app, live):
    _, mac_calls = live(gpu_up=False)
    a = run_one(app)
    assert a["rows_failed"] == 0 and {r["endpoint"] for r in a["rows"]} == {"mac"} and a["servers"] == "mac"


def test_gpu_fails_mid_run_rest_goes_to_mac(app, live):
    gpu_calls, mac_calls = live(gpu_fail_after=60)
    a = run_one(app)
    assert a["status"] == "draft" and a["rows_failed"] == 0
    assert {r["endpoint"] for r in a["rows"]} == {"gpu", "mac"} and mac_calls["n"] > 0


def test_answer_too_long_on_gpu_is_retried_on_mac(app, live):
    gpu_calls, mac_calls = live(gpu_too_long=True)
    a = run_one(app)
    assert a["status"] == "draft" and a["rows_failed"] == 0
    kept = [r for r in a["rows"] if r["label"] == "adaptable"]
    assert kept and {r["endpoint"] for r in kept} == {"mac"} and mac_calls["n"] == len(kept)
