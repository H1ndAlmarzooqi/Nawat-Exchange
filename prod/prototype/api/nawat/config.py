"""Settings from environment variables (docker-compose.yml sets them from .env).

Secrets have no defaults: NAWAT_DSN and NAWAT_DEMO_PASSWORD must be set, or the process stops at
start with a message saying which variable is missing (see .env.example).
"""

import os
from dataclasses import dataclass, field

BACKENDS = ("replay", "gpu", "mac", "auto")


def required(name: str) -> str:
    """Read a variable that has no safe default; empty counts as missing."""
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value


@dataclass
class Settings:
    dsn: str = field(default_factory=lambda: required("NAWAT_DSN"))
    data_dir: str = field(default_factory=lambda: os.environ.get("NAWAT_DATA", "/data"))
    # where rows go when Run is clicked: replay (saved answers), mac, gpu, or auto (GPU, else Mac)
    backend: str = field(default_factory=lambda: os.environ.get("NAWAT_BACKEND", "replay"))
    # GPU: the two vLLM servers of Experiment 3, reached through an SSH tunnel on the Mac
    gpu_step1_url: str = field(default_factory=lambda: os.environ.get("NAWAT_GPU_STEP1_URL", ""))
    gpu_step2_url: str = field(default_factory=lambda: os.environ.get("NAWAT_GPU_STEP2_URL", ""))
    gpu_key: str = field(default_factory=lambda: os.environ.get("NAWAT_GPU_KEY", ""))
    # Mac: macserver/serve.py, one port for both steps
    mac_url: str = field(default_factory=lambda: os.environ.get("NAWAT_MAC_URL", ""))
    model_timeout: float = field(default_factory=lambda: float(os.environ.get("NAWAT_MODEL_TIMEOUT", "900")))
    # replay pretends each row takes this long, so progress is visible (seconds)
    replay_delay: float = field(default_factory=lambda: float(os.environ.get("NAWAT_REPLAY_DELAY", "0.15")))
    # rows in flight per worker: the GPU batches them (Experiment 3), the Mac runs one at a time
    concurrency: dict = field(
        default_factory=lambda: {
            "gpu": int(os.environ.get("NAWAT_CONCURRENCY_GPU", "128")),
            "mac": int(os.environ.get("NAWAT_CONCURRENCY_MAC", "1")),
            "replay": int(os.environ.get("NAWAT_CONCURRENCY_REPLAY", "8")),
        }
    )
    # a job is tried at most this many times (a worker crash or an unexpected error uses one try)
    max_attempts: int = field(default_factory=lambda: int(os.environ.get("NAWAT_MAX_ATTEMPTS", "3")))
    # admission limit: new checks are refused (429) while this many are waiting or running.
    # One GPU finishes about 9 a minute (Experiment 7), so 20 means at most ~2-3 minutes of wait.
    max_active: int = field(default_factory=lambda: int(os.environ.get("NAWAT_MAX_ACTIVE", "20")))
    # ... and while one person already has this many waiting or running
    max_per_user: int = field(default_factory=lambda: int(os.environ.get("NAWAT_MAX_PER_USER", "5")))
    # a model call that fails for a passing reason (server down, connection cut, HTTP 5xx) is tried
    # this many times on each server, waiting row_backoff, then 2x, ... seconds between tries
    row_tries: int = field(default_factory=lambda: int(os.environ.get("NAWAT_ROW_TRIES", "2")))
    row_backoff: float = field(default_factory=lambda: float(os.environ.get("NAWAT_ROW_BACKOFF", "2")))
    # auto mode: the GPU counts as down for a new check only after this many failed health checks in a row
    health_tries: int = field(default_factory=lambda: int(os.environ.get("NAWAT_HEALTH_TRIES", "3")))
    health_pause: float = field(default_factory=lambda: float(os.environ.get("NAWAT_HEALTH_PAUSE", "2")))
    lease_seconds: float = field(default_factory=lambda: float(os.environ.get("NAWAT_LEASE", "60")))
    renew_seconds: float = field(default_factory=lambda: float(os.environ.get("NAWAT_RENEW", "20")))
    # worker autoscaling (nawat.autoscale): between workers_min and workers_max worker processes, one per
    # waiting or running check. workers_max is the GPU's limit: more checks at once only slow each other
    # down (Experiment 7: ~9 checks a minute per GPU). Fewer workers only after scale_down_after seconds.
    workers_min: int = field(default_factory=lambda: int(os.environ.get("NAWAT_WORKERS_MIN", "1")))
    workers_max: int = field(default_factory=lambda: int(os.environ.get("NAWAT_WORKERS_MAX", "4")))
    scale_down_after: float = field(default_factory=lambda: float(os.environ.get("NAWAT_SCALE_DOWN_AFTER", "60")))
    # Mac overflow (auto backend only): a waiting check goes to the Mac when it would finish sooner there.
    # Estimates come from recent finished checks; these are the starting values (Experiment 9: ~45 s per
    # check on the GPU with 4 at once, ~600 s on the Mac).
    overflow: bool = field(default_factory=lambda: os.environ.get("NAWAT_OVERFLOW", "1") == "1")
    gpu_check_s: float = field(default_factory=lambda: float(os.environ.get("NAWAT_GPU_CHECK_S", "45")))
    mac_check_s: float = field(default_factory=lambda: float(os.environ.get("NAWAT_MAC_CHECK_S", "600")))
    # MLflow tracking server; empty = do not record release changes there
    mlflow_url: str = field(default_factory=lambda: os.environ.get("NAWAT_MLFLOW_URL", ""))
    demo_password: str = field(default_factory=lambda: required("NAWAT_DEMO_PASSWORD"))
    cookie_secure: bool = field(default_factory=lambda: os.environ.get("NAWAT_COOKIE_SECURE", "0") == "1")
    # beta: the four shared demo accounts can be switched off (0) so testers use only personal accounts,
    # which come from a JSON file of {email, name, role, password_hash} made by tools/beta_users.py
    demo_logins: bool = field(default_factory=lambda: os.environ.get("NAWAT_DEMO_LOGINS", "1") == "1")
    beta_users: str = field(default_factory=lambda: os.environ.get("NAWAT_BETA_USERS", ""))
    # beta mode flag, reported by /portal (the web app shows no consent statement or beta notice)
    beta: bool = field(default_factory=lambda: os.environ.get("NAWAT_BETA", "0") == "1")

    def __post_init__(self):
        if self.backend not in BACKENDS:
            raise RuntimeError(f"NAWAT_BACKEND must be one of {', '.join(BACKENDS)}, not {self.backend!r}")


settings = Settings()
