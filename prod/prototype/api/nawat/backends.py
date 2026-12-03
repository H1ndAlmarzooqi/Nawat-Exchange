"""Where a row gets its label. The worker only talks to this module.

  replay  saved answers from Experiment 1 (brief B13 only)
  gpu     vLLM on the university A100, reached through an SSH tunnel (two servers: step 1 + v1's
          step 2 on one port, v2's step 2 on another), exactly as in Experiment 3
  mac     the Mac model server (macserver/serve.py), the same API on one port
  auto    the GPU when its health check passes, otherwise the Mac; a row whose GPU call fails
          is retried once on the Mac

A passing failure (server down, connection cut, HTTP 5xx) is retried on the same server first,
NAWAT_ROW_TRIES times in all with a growing wait. A refusal (HTTP 4xx) or an answer that cannot
be read is not retried: the same request would get the same answer.

Both live servers take prompts as token IDs on /v1/completions, so the worker builds the
prompts itself with the tokenizers the experiments used (data/tokenizers/).
"""

import json
import logging
import math
import threading
import time
from functools import lru_cache
from pathlib import Path

import httpx

from . import prompts
from .config import settings

log = logging.getLogger("nawat.backends")

LABELS = ("reusable", "adaptable", "conflict", "unknown", "no_bearing")


class RowFailed(Exception):
    """The row could not be labelled. Saved as 'failed', never as 'unknown' (FR5)."""


class TooLong(RowFailed):
    """Step 2 hit the 1,500-token limit. Another server may still answer (greedy decoding differs
    slightly between the GPU and the Mac), so the router tries the next one before failing the row."""


class ServerDown(Exception):
    """The model server did not answer (connection refused, tunnel down, timeout)."""


_TOKENIZER_LOCK = threading.Lock()


def tokenizer(name):
    # many worker threads ask for the tokenizer at once on the first GPU job; transformers' lazy
    # import is not safe under that race, so the first load is serialised
    with _TOKENIZER_LOCK:
        return _load_tokenizer(name)


@lru_cache(maxsize=4)
def _load_tokenizer(name):
    from transformers import AutoTokenizer

    path = Path(settings.data_dir) / "tokenizers" / name
    if not path.exists():
        raise RowFailed(f"tokenizer files missing: {path}")
    return AutoTokenizer.from_pretrained(str(path))


def step1_ids(row):
    tok = tokenizer("qwen3-4b")
    text = tok.apply_chat_template(prompts.step1_messages(row), add_generation_prompt=True, tokenize=False, enable_thinking=False)
    return tok.encode(text, add_special_tokens=False)


def step2_ids(row, release):
    tok = tokenizer(release["step2_tokenizer"])
    text = tok.apply_chat_template(prompts.step2_messages(row), add_generation_prompt=True, tokenize=False, enable_thinking=True)
    return tok.encode(text, add_special_tokens=False)


def extract_ids(title, sector, description):
    tok = tokenizer("qwen3-30b-a3b")
    text = tok.apply_chat_template(
        prompts.extract_messages(title, sector, description), add_generation_prompt=True, tokenize=False, enable_thinking=False
    )
    return tok.encode(text, add_special_tokens=False)


class ReplayBackend:
    name = "replay"

    def extract(self, title, sector, description):
        """Replay mode has no model: the example briefs return their own requirements."""
        from .snapshot import snapshot

        for ex in snapshot().examples:
            if ex["description"].strip() == description.strip():
                return [{"text": r["text"], "mandatory": r["mandatory"]} for r in ex["requirements"]]
        raise RowFailed("replay mode can only read the example briefs; type the requirements instead")

    @lru_cache(maxsize=4)  # noqa: B019  one ReplayBackend lives for the whole process; the cache is the point
    def _answers(self, release_id):
        path = Path(settings.data_dir) / "replay" / f"{release_id}.json"
        return json.loads(path.read_text())["answers"] if path.exists() else {}

    def health(self):
        return {"up": True, "detail": "saved answers, brief B13 only"}

    def step1(self, row, release):
        time.sleep(settings.replay_delay / 2)
        saved = self._saved(row, release)
        return saved["p_yes"], saved["step1"] == "yes"

    def step2(self, row, release):
        time.sleep(settings.replay_delay / 2)
        saved = self._saved(row, release)
        return saved["reasoning"], saved["tokens_out"]

    def _saved(self, row, release):
        saved = self._answers(release["name"]).get(f"{row['requirement_norm']}|{row['component_id']}")
        if saved is None:
            raise RowFailed("no saved answer for this row (replay mode only covers example brief B13)")
        return saved


class LiveBackend:
    """An OpenAI-compatible completions server (vLLM, or the Mac server with the same API)."""

    def __init__(self, name, step1_url, step2_url, key, cutoff_key):
        self.name, self.cutoff_key = name, cutoff_key
        self.urls = {"step1": step1_url.rstrip("/"), "base4b": step1_url.rstrip("/"), "step2": step2_url.rstrip("/")}
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        # at most this many calls in flight per worker process (the Mac answers one at a time)
        self.slots = threading.BoundedSemaphore(settings.concurrency.get(name, 8))
        self.client = httpx.Client(
            timeout=httpx.Timeout(settings.model_timeout, connect=5),
            limits=httpx.Limits(max_connections=512, max_keepalive_connections=512),
        )

    def health(self):
        if not self.urls["step1"]:
            return {"up": False, "detail": "not configured"}
        try:
            for url in sorted(set(self.urls.values())):
                r = self.client.get(f"{url}/v1/models", headers=self.headers, timeout=3)
                if r.status_code != 200:
                    return {"up": False, "detail": f"{url}: HTTP {r.status_code}"}
            return {"up": True, "detail": ", ".join(sorted(set(self.urls.values())))}
        except httpx.HTTPError as e:
            return {"up": False, "detail": type(e).__name__}

    def _post(self, model, body):
        try:
            with self.slots:
                r = self.client.post(f"{self.urls[model]}/v1/completions", headers=self.headers, json={"model": model, **body})
        except httpx.TransportError as e:
            raise ServerDown(f"{self.name}: {type(e).__name__}") from e
        if r.status_code >= 500:
            raise ServerDown(f"{self.name}: HTTP {r.status_code}")
        if r.status_code != 200:
            raise RowFailed(f"{self.name} refused the request: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def step1(self, row, release):
        j = self._post("step1", {"prompt": step1_ids(row), "max_tokens": 1, "temperature": 0, "logprobs": 20})
        top = j["choices"][0]["logprobs"]["top_logprobs"][0]
        y, n = top.get("yes"), top.get("no")
        if y is None and n is None:
            raise RowFailed("step 1: neither yes nor no among the top 20 tokens")
        p = 1.0 if n is None else 0.0 if y is None else 1 / (1 + math.exp(n - y))  # sigmoid(logit_yes - logit_no)
        return p, p >= release["step1_cutoff"][self.cutoff_key]

    def extract(self, title, sector, description):
        """Propose the brief's requirements with the v2 model (no reasoning, so it takes seconds)."""
        j = self._post("step2", {"prompt": extract_ids(title, sector, description), "max_tokens": 500, "temperature": 0})
        reqs = prompts.parse_requirements(j["choices"][0]["text"])
        if not reqs:
            raise RowFailed("the model's list of requirements could not be read")
        return reqs

    def step2(self, row, release):
        j = self._post(
            release["step2_model"], {"prompt": step2_ids(row, release), "max_tokens": 1500, "temperature": 0, "skip_special_tokens": False}
        )
        ch = j["choices"][0]
        if ch.get("finish_reason") == "length":
            raise TooLong("step 2: the answer hit the 1,500-token limit before giving a label")
        return ch["text"], j["usage"]["completion_tokens"]


@lru_cache(maxsize=1)
def backends():
    return {
        "replay": ReplayBackend(),
        "gpu": LiveBackend("gpu", settings.gpu_step1_url, settings.gpu_step2_url, settings.gpu_key, "gpu"),
        "mac": LiveBackend("mac", settings.mac_url, settings.mac_url, "", "mac"),
    }


def gate_passed(manifest, name):
    """A release may run on a model server only if it passed its release check on that server. Replay
    returns stored answers, so it needs no check."""
    return name == "replay" or manifest.get("gate", {}).get(name) == "passed"


def permitted(job_backend):
    """The model servers a job with this backend setting may run on."""
    return ["gpu", "mac"] if job_backend == "auto" else [job_backend]


def route(job_backend, manifest=None):
    """The servers to try for a job, in order. With a release manifest, only the servers whose release
    check that release passed: a release checked only on the Mac (v1) never runs on the GPU, whichever
    way it became live (promote or rollback)."""
    names = permitted(job_backend)
    if manifest is not None:
        names = [n for n in names if gate_passed(manifest, n)]
    if names == ["gpu", "mac"]:
        gpu, mac = backends()["gpu"], backends()["mac"]
        return [gpu, mac] if gpu_up(gpu) else [mac]
    return [backends()[n] for n in names]


def gpu_up(gpu):
    """The GPU's health check, tried settings.health_tries times. One failed check used to send a whole
    check to the Mac (~8-10 min instead of under a minute): under a burst of model calls the SSH tunnel to
    the cluster sometimes refuses one connection although the GPU is fine (Experiment 10)."""
    for attempt in range(settings.health_tries):
        if gpu.health()["up"]:
            return True
        if attempt + 1 < settings.health_tries:
            time.sleep(settings.health_pause)
    return False


def propose_requirements(title, sector, description):
    """(requirements, server name, ms) from the first server that answers."""
    last = None
    for server in route(settings.backend):
        t0 = time.monotonic()
        try:
            return server.extract(title, sector, description), server.name, int((time.monotonic() - t0) * 1000)
        except ServerDown as e:
            last = e
    raise RowFailed(f"no model server answered ({last})")


def with_retries(call, row, release):
    """Try a call up to settings.row_tries times while the server is down (ServerDown); anything
    else, including a successful answer, returns or raises at once."""
    for attempt in range(1, settings.row_tries + 1):
        try:
            return call(row, release)
        except ServerDown:
            if attempt == settings.row_tries:
                raise
            log.warning(
                "%s: %s down, trying again (%d of %d)",
                call.__name__,
                getattr(getattr(call, "__self__", None), "name", "?"),
                attempt + 1,
                settings.row_tries,
            )
            time.sleep(settings.row_backoff * 2 ** (attempt - 1))


def run_step1(row, release, servers):
    """Step 1 on the first server that answers: (P(yes), keep?, server name, ms)."""
    last = None
    for server in servers:
        t0 = time.monotonic()
        try:
            p, keep = with_retries(server.step1, row, release)
        except ServerDown as e:
            last = e
            continue
        return p, keep, server.name, int((time.monotonic() - t0) * 1000)
    raise RowFailed(f"step 1: no model server answered ({last})")


def run_step2(row, release, servers):
    """Step 2 on the first server that answers: (label, evidence, reasoning, tokens, server name, ms)."""
    last = None
    for server in servers:
        t0 = time.monotonic()
        try:
            text, tokens = with_retries(server.step2, row, release)
        except ServerDown as e:
            last = e
            continue
        except TooLong as e:
            last = e
            continue  # try the next server, if there is one
        parsed = prompts.parse(text)
        if parsed is None:
            raise RowFailed("step 2: no valid JSON answer after the reasoning")
        return parsed["label"], parsed["evidence"], text, tokens, server.name, int((time.monotonic() - t0) * 1000)
    if isinstance(last, TooLong):
        raise RowFailed(f"{last} (on every server)")
    raise RowFailed(f"step 2: no model server answered ({last})")


def check(row, label, quote, manifest):
    """Section D.1 step 4: schema, quote and evidence-rule checks before a row is saved."""
    if label not in LABELS:
        raise RowFailed(f"model returned an unknown label: {label!r}")
    if quote is not None and quote not in row["quotes"]:
        quote = None  # a quote that does not exist in this profile
    if manifest.get("evidence_rule") and label in ("reusable", "adaptable") and quote is None:
        label = "unknown"
    return label, quote
