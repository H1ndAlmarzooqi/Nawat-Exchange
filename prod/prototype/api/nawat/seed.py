"""Demo accounts and the two releases. Runs at API start; changes nothing that exists."""

import hashlib
import hmac
import os

from psycopg.types.json import Jsonb

from .config import settings
from .release_manifests import RELEASES

USERS = [
    ("analyst@nawat.test", "Analyst (demo)", "analyst"),
    ("analyst2@nawat.test", "Second analyst (demo)", "analyst"),
    ("reviewer@nawat.test", "Reviewer (demo)", "reviewer"),
    ("admin@nawat.test", "Administrator", "admin"),
]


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
