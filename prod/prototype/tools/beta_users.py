"""Make personal beta accounts: one random password per tester, stored only as a hash.

Input: a text file with one tester per line, "email, display name, role" (role: analyst, reviewer or admin),
optionally followed by ", companies": the companies the tester works for, separated by ";" (for example
"Dune; Falcon"). Without it the tester covers the whole portfolio, like the central holdco team (api/nawat/access.py).
Lines starting with # are ignored.

    python3 tools/beta_users.py beta/testers.txt

Writes, in the same folder as the input (beta/ is never committed):
  users.json      what the API reads (NAWAT_BETA_USERS=/beta/users.json): email, name, role, password hash
  passwords.txt   the plain passwords, to hand to each tester once; delete it afterwards
A tester already in users.json keeps their password unless --new-passwords is given, so the tool can be
re-run to add people. Restart the API afterwards: docker compose up -d api.
"""

import argparse
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

ROLES = ("analyst", "reviewer", "admin")


def hash_password(pw, salt=None):
    """Same scrypt hash as api/nawat/seed.py (test_beta.py checks that the two agree)."""
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def read_testers(path):
    testers = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) not in (3, 4) or parts[2] not in ROLES or "@" not in parts[0]:
            sys.exit(f"{path}:{n}: expected 'email, display name, role[, companies]' with role in {ROLES}: {line!r}")
        if parts[0].lower().endswith("@nawat.test"):
            sys.exit(f"{path}:{n}: {parts[0]} is a demo address; use the tester's own email")
        t = {"email": parts[0].lower(), "name": parts[1], "role": parts[2]}
        if len(parts) == 4:
            t["coverage"] = [c.strip() for c in parts[3].split(";") if c.strip()]
            if not t["coverage"]:
                sys.exit(f"{path}:{n}: the companies column is empty: {line!r}")
        testers.append(t)
    return testers


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("testers")
    ap.add_argument("--new-passwords", action="store_true", help="give everyone a new password")
    args = ap.parse_args()
    folder = Path(args.testers).parent
    users_file, pw_file = folder / "users.json", folder / "passwords.txt"
    old = {u["email"]: u for u in json.loads(users_file.read_text())} if users_file.exists() else {}
    users, new_pw = [], []
    for t in read_testers(args.testers):
        if t["email"] in old and not args.new_passwords:
            t["password_hash"] = old[t["email"]]["password_hash"]
        else:
            pw = secrets.token_urlsafe(12)
            t["password_hash"] = hash_password(pw)
            new_pw.append(f"{t['email']}\t{t['role']}\t{pw}")
        users.append(t)
    users_file.write_text(json.dumps(users, indent=1))
    if new_pw:
        with pw_file.open("a") as f:
            f.write("\n".join(new_pw) + "\n")
        os.chmod(pw_file, 0o600)
    print(f"{len(users)} testers in {users_file}; {len(new_pw)} new passwords added to {pw_file}")


if __name__ == "__main__":
    main()
