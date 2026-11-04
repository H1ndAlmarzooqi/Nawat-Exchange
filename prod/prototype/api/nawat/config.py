"""Settings from environment variables (docker-compose.yml sets them)."""
import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    dsn: str = os.environ.get("NAWAT_DSN", "host=localhost port=5432 user=nawat password=nawat dbname=nawat")
    data_dir: str = os.environ.get("NAWAT_DATA", "/data")
    # where rows go when Run is clicked: replay (saved answers), mac, gpu, or auto (GPU, else Mac)
    backend: str = os.environ.get("NAWAT_BACKEND", "replay")
    # GPU: the two vLLM servers of Experiment 3, reached through an SSH tunnel on the Mac
    gpu_step1_url: str = os.environ.get("NAWAT_GPU_STEP1_URL", "")
    gpu_step2_url: str = os.environ.get("NAWAT_GPU_STEP2_URL", "")
    gpu_key: str = os.environ.get("NAWAT_GPU_KEY", "")
    # Mac: macserver/serve.py, one port for both steps
    mac_url: str = os.environ.get("NAWAT_MAC_URL", "")
    model_timeout: float = float(os.environ.get("NAWAT_MODEL_TIMEOUT", "900"))
    # replay pretends each row takes this long, so progress is visible (seconds)
    replay_delay: float = float(os.environ.get("NAWAT_REPLAY_DELAY", "0.15"))
    # rows in flight per worker: the GPU batches them (Experiment 3), the Mac runs one at a time
    concurrency: dict = field(default_factory=lambda: {
        "gpu": int(os.environ.get("NAWAT_CONCURRENCY_GPU", "128")),
        "mac": int(os.environ.get("NAWAT_CONCURRENCY_MAC", "1")),
        "replay": int(os.environ.get("NAWAT_CONCURRENCY_REPLAY", "8"))})
    lease_seconds: float = float(os.environ.get("NAWAT_LEASE", "60"))
    renew_seconds: float = float(os.environ.get("NAWAT_RENEW", "20"))
    demo_password: str = os.environ.get("NAWAT_DEMO_PASSWORD", "nawat-demo")
    cookie_secure: bool = os.environ.get("NAWAT_COOKIE_SECURE", "0") == "1"


settings = Settings()
