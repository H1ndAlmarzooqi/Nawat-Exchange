"""Who may see what: least privilege (proposal Section 9) and data-level authorisation
(Initial Implementation feedback points 1 and 2).

The users of Nawat are mostly the central holdco team, who must see across the portfolio to find
reuse; their coverage is NULL ("all companies"). A user can also be scoped to some companies
(coverage = a list), for example an AI lead inside one company. The rules:

- Profiles: each carries a company and an access label (data/access.json). A shared profile is
  visible to everyone; a restricted one only to users covering its company and to the central team.
- Initiatives and their assessments: visible to their creator, to users covering the initiative's
  company, and to the central team. A group-level initiative (company NULL) only to the central team.
- Admins see everything.

The filter is applied wherever a profile reaches a person or the model: the profile list, the BM25
shortlist, starting an assessment, the worker before any model call, and again in the worker before
the result is marked ready. Reads of initiatives and assessments are filtered the same way.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from .config import settings
from .snapshot import snapshot

COMPANY = re.compile(r'\("Company ([^"]+)"')


@lru_cache(maxsize=1)
def labels():
    """profile id -> {"company": ..., "access": "shared" | "restricted"}."""
    path = Path(settings.data_dir) / "access.json"
    given = json.loads(path.read_text()) if path.exists() else {}
    out = {}
    for pid, p in snapshot().profiles.items():
        m = COMPANY.search(p["title"])
        g = given.get(pid, {})
        out[pid] = {"company": m.group(1) if m else None, "access": g.get("access", "shared")}
    return out


def sees_all(user):
    return user["role"] == "admin" or user.get("coverage") is None


def visible_profiles(user):
    if sees_all(user):
        return set(labels())
    cov = set(user["coverage"])
    return {pid for pid, lab in labels().items() if lab["access"] == "shared" or lab["company"] in cov}


def can_see_initiative(user, company, owner_id):
    return sees_all(user) or owner_id == user["user_id"] or (company is not None and company in user["coverage"])


def require_initiative(user, company, owner_id, what="initiative"):
    """404, not 403, so a user cannot learn that a record they may not see exists."""
    if not can_see_initiative(user, company, owner_id):
        raise HTTPException(404, f"No such {what}")


def user_by_id(c, user_id):
    return c.execute("SELECT user_id, role, coverage FROM app_user WHERE user_id = %s", (user_id,)).fetchone()
