"""Endpoints for human review of ticket-changing actions."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.approval import ApprovalDecision, ApprovalRead
from app.services.approval_service import decide, list_requests, to_read

router = APIRouter(prefix="/approvals", tags=["Approvals"])

STAFF_ROLES = (UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT)


@router.get(
    "",
    response_model=list[ApprovalRead],
    summary="List approval requests (Staff only)",
)
async def list_all(
    status: str | None = Query(default=None, description="pending, approved or rejected"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _current_user: User = Depends(require_roles(*STAFF_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ApprovalRead]:
    """List approval requests, newest first, optionally filtered by status."""
    requests, _total = await list_requests(
        db, status=status, page=page, page_size=page_size
    )
    return [to_read(request) for request in requests]


@router.post(
    "/{approval_id}/decision",
    response_model=ApprovalRead,
    summary="Approve or reject an approval request (Admin or Manager only)",
)
async def decide_approval(
    approval_id: UUID,
    payload: ApprovalDecision,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
) -> ApprovalRead:
    """Record a final approval or rejection decision."""
    request = await decide(
        db,
        approval_id=approval_id,
        reviewer=current_user,
        approve=payload.approve,
        decision_note=payload.decision_note,
    )
    return to_read(request)