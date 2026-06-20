from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.soul import public_disclosure
from app.models.user import User

router = APIRouter(prefix="/soul", tags=["soul"])


@router.get("/disclosure")
async def soul_disclosure(_: User = Depends(get_current_user)) -> dict:
    """Honest disclosure about the hidden soul prompt.

    We disclose its existence, that the user cannot edit it, a non-reversible
    fingerprint, and its behavioural guarantees — but never the prompt text itself.
    """
    return public_disclosure()
