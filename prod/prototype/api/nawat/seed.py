"""Demo accounts and the two releases. Runs at API start; changes nothing that exists."""

import hashlib
import hmac
import os

from psycopg.types.json import Jsonb

from .config import settings

USERS = [
    ("analyst@nawat.test", "Analyst (demo)", "analyst"),
    ("analyst2@nawat.test", "Second analyst (demo)", "analyst"),
    ("reviewer@nawat.test", "Reviewer (demo)", "reviewer"),
    ("admin@nawat.test", "Administrator", "admin"),
]

# Scores are macro-F1 from the NLP model comparison, measured on the Mac (MLX 4-bit). v2 passed the
# release check on the GPU in Experiment 3 (338 unseen rows, 0.576 versus 0.579 on the Mac). v1 was
# never checked on the GPU, so it can be rolled back to there but not promoted.
RELEASES = {
    "v1": {
        "status": "retired",
        "manifest": {
            "name": "v1",
            "step1": "Qwen3-4B + step-1 adapter",
            "step1_cutoff": {"mac": 0.4073, "gpu": 0.50},
            "step2": "Qwen3-4B",
            "step2_model": "base4b",
            "step2_tokenizer": "qwen3-4b",
            "evidence_rule": False,
            "scores": {"held_out": 0.472, "locked_new": 0.554, "release_check": 0.383},
            "gate": {"mac": "passed", "gpu": "not run"},
        },
    },
    "v2": {
        "status": "active",
        "manifest": {
            "name": "v2",
            "step1": "Qwen3-4B + step-1 adapter",
            "step1_cutoff": {"mac": 0.4073, "gpu": 0.50},
            "step2": "Qwen3-30B-A3B (mixture of experts)",
            "step2_model": "step2",
            "step2_tokenizer": "qwen3-30b-a3b",
            "evidence_rule": False,
            "scores": {"held_out": 0.571, "locked_new": 0.572, "release_check": 0.526},
            "gate": {"mac": "passed", "gpu": "passed"},
        },
    },
}


def hash_password(pw, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_password(pw, stored):
    """Constant-time comparison, so the time taken does not reveal how much of the hash matched."""
    salt, _ = stored.split(":")
    return hmac.compare_digest(hash_password(pw, bytes.fromhex(salt)), stored)


def seed(conn):
    with conn.cursor() as cur:
        for email, name, role in USERS:
            cur.execute(
                """INSERT INTO app_user (email, display_name, role, password_hash) VALUES (%s, %s, %s, %s)
                           ON CONFLICT (email) DO NOTHING""",
                (email, name, role, hash_password(settings.demo_password)),
            )
        for rid, r in RELEASES.items():
            cur.execute(
                """INSERT INTO release (release_id, manifest, status, activated_at)
                           VALUES (%s, %s, %s, CASE WHEN %s = 'active' THEN now() END)
                           ON CONFLICT (release_id) DO NOTHING""",
                (rid, Jsonb(r["manifest"]), r["status"], r["status"]),
            )
