"""Rule 4 human decisions. No automated path to print readiness."""

from uuid import UUID

from fastapi import HTTPException

from app.models import Role

STAGES = (
    Role.DESIGN_LEAD,
    Role.BRAND_MANAGER,
    Role.REGULATORY,
    Role.QUALITY,
    Role.PRINT_VENDOR,
)


def advance(state: str, role: Role, actor: UUID, uploader: UUID, approve: bool) -> str:
    if state not in STAGES:
        raise HTTPException(409, "Review closed")
    if role != state or (approve and actor == uploader):
        raise HTTPException(403, "Action unavailable for this reviewer")
    if not approve:
        return "rejected"
    return (*STAGES, "ready")[STAGES.index(role) + 1]
