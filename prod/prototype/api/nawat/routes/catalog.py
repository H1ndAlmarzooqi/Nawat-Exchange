"""The frozen portfolio snapshot: system profiles and example briefs."""

from fastapi import APIRouter, Depends

from .. import access
from ..deps import current_user
from ..snapshot import snapshot

router = APIRouter()


@router.get("/profiles")
def profiles(user=Depends(current_user)):
    """Only the profiles this user may see (access.py)."""
    s, lab, mine = snapshot(), access.labels(), access.visible_profiles(user)
    return [
        {
            "id": pid,
            "title": s.short_title(pid),
            "summary": p["summary"],
            "parts": len(p["components"]),
            "maturity": p.get("maturity", "unknown"),
            "company": lab[pid]["company"],
            "access": lab[pid]["access"],
        }
        for pid, p in sorted(s.profiles.items(), key=lambda kv: int(kv[0][1:]))
        if pid in mine
    ]


@router.get("/examples")
def examples(user=Depends(current_user)):
    return snapshot().examples
