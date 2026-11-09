"""The frozen portfolio snapshot: system profiles and example briefs."""

from fastapi import APIRouter, Depends

from ..deps import current_user
from ..snapshot import snapshot

router = APIRouter()


@router.get("/profiles")
def profiles(user=Depends(current_user)):
    s = snapshot()
    return [
        {
            "id": pid,
            "title": s.short_title(pid),
            "summary": p["summary"],
            "parts": len(p["components"]),
            "maturity": p.get("maturity", "unknown"),
        }
        for pid, p in sorted(s.profiles.items(), key=lambda kv: int(kv[0][1:]))
    ]


@router.get("/examples")
def examples(user=Depends(current_user)):
    return snapshot().examples
