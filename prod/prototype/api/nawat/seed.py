"""Demo accounts, beta testers' accounts and the two releases. Runs at API start.

Demo accounts and releases are only added, never changed. Beta accounts follow the file named by
NAWAT_BETA_USERS (made by tools/beta_users.py): a tester in the file is added, or updated if the file
gave them a new name, role, password or coverage (the companies they work for; left out = the whole
portfolio, see access.py)."""

import hashlib
import hmac
import json
import os
from pathlib import Path

from psycopg.types.json import Jsonb

from .config import settings
from .release_manifests import RELEASES

DEMO_DOMAIN = "@nawat.test"
ROLES = ("analyst", "reviewer", "admin")

# (email, name, role, coverage): coverage None = the whole portfolio (central team, access.py)
USERS = [
    ("analyst@nawat.test", "Analyst (demo)", "analyst", None),
    ("analyst2@nawat.test", "Second analyst (demo)", "analyst", None),
    ("reviewer@nawat.test", "Reviewer (demo)", "reviewer", None),
    ("admin@nawat.test", "Administrator", "admin", None),
    ("analyst.dune@nawat.test", "Company Dune analyst (demo)", "analyst", ["Dune"]),
    ("reviewer.dune@nawat.test", "Company Dune reviewer (demo)", "reviewer", ["Dune"]),
    ("analyst.allegheny@nawat.test", "Company Allegheny Health analyst (demo)", "analyst", ["Allegheny Health"]),
]


def hash_password(pw, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_password(pw, stored):
    """Constant-time comparison, so the time taken does not reveal how much of the hash matched."""
    salt, _ = stored.split(":")
    return hmac.compare_digest(hash_password(pw, bytes.fromhex(salt)), stored)


def is_demo(email):
    return email.lower().endswith(DEMO_DOMAIN)


def beta_users(path=None):
    """The testers in the NAWAT_BETA_USERS file, checked; an empty list when no file is set."""
    path = path if path is not None else settings.beta_users
    if not path:
        return []
    users = json.loads(Path(path).read_text())
    for u in users:
        email = u["email"].strip().lower()
        if is_demo(email) or "@" not in email:
            raise RuntimeError(f"beta user {email!r}: use a real email address, not a demo one")
        if u["role"] not in ROLES:
            raise RuntimeError(f"beta user {email}: role must be one of {', '.join(ROLES)}")
        if ":" not in u["password_hash"]:
            raise RuntimeError(f"beta user {email}: password_hash must come from tools/beta_users.py")
        if u.get("coverage") is not None and not (isinstance(u["coverage"], list) and u["coverage"]):
            raise RuntimeError(f"beta user {email}: coverage must be a non-empty list of companies, or left out for all")
        u["email"] = email
    return users


def seed(conn):
    with conn.cursor() as cur:
        if settings.demo_logins:
            for email, name, role, coverage in USERS:
                cur.execute(
                    """INSERT INTO app_user (email, display_name, role, password_hash, coverage) VALUES (%s, %s, %s, %s, %s)
                               ON CONFLICT (email) DO NOTHING""",
                    (email, name, role, hash_password(settings.demo_password), coverage),
                )
        for u in beta_users():
            cur.execute(
                """INSERT INTO app_user (email, display_name, role, password_hash, coverage) VALUES (%s, %s, %s, %s, %s)
                           ON CONFLICT (email) DO UPDATE SET display_name = EXCLUDED.display_name,
                               role = EXCLUDED.role, password_hash = EXCLUDED.password_hash, coverage = EXCLUDED.coverage""",
                (u["email"], u["name"], u["role"], u["password_hash"], u.get("coverage")),
            )
        for rid, r in RELEASES.items():
            cur.execute(
                """INSERT INTO release (release_id, manifest, status, activated_at)
                           VALUES (%s, %s, %s, CASE WHEN %s = 'active' THEN now() END)
                           ON CONFLICT (release_id) DO NOTHING""",
                (rid, Jsonb(r["manifest"]), r["status"], r["status"]),
            )
