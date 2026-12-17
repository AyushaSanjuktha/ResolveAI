"""Service layer for human approval of ticket-changing actions.

Every mutating action taken on behalf of a user must pass through here: a
request is created, a manager or admin reviews it, and only an approved request
may be executed. Nothing in this service performs the underlying action itself,
so the approval record is always the authoritative gate.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BadRequestException, NotFoundException
from app.models.conversation import ApprovalRequest
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.approval import ApprovalRead

logger = logging.getLogger("resolveai.approvals")

REVIEWER_ROLES = {UserRole.ADMIN, UserRole.MANAGER}
PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"


async def create_request(
    db: AsyncSession,
    *,
    actor: User,
    action: str,
    resource_type: str,
    resource_id: UUID,
    payload: dict,
    reason: str,
) -> ApprovalRequest:
    """Record a pending approval request for a mutating action."""
    import json

    request = ApprovalRequest(
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        payload_json=json.dumps(payload, default=str),
        reason=reason.strip() or f"Requested action: {action}",
        requested_by_id=actor.id,
        status=PENDING,
    )
    db.add(request)
    await db.commit()
    await db.refresh(request)
    logger.info(
        "Approval requested id=%s action=%s by=%s", request.id, action, actor.id
    )
    return request


async def list_requests(
    db: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[ApprovalRequest], int]:
    """List approval requests newest-first, optionally filtered by status."""
    query = select(ApprovalRequest).options(
        selectinload(ApprovalRequest.requested_by),
        selectinload(ApprovalRequest.reviewed_by),
    )
    count_query = select(func.count()).select_from(ApprovalRequest)

    if status:
        query = query.where(ApprovalRequest.status == status)
        count_query = count_query.where(ApprovalRequest.status == status)

    total = await db.scalar(count_query) or 0
    requests = list(
        (
            await db.scalars(
                query.order_by(ApprovalRequest.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    return requests, total


async def decide(
    db: AsyncSession,
    *,
    approval_id: UUID,
    reviewer: User,
    approve: bool,
    decision_note: str | None,
) -> ApprovalRequest:
    """Approve or reject a pending request. A decision is final."""
    if reviewer.role not in REVIEWER_ROLES:
        raise BadRequestException("Only admins and managers may decide approvals.")

    request = await db.scalar(
        select(ApprovalRequest)
        .options(
            selectinload(ApprovalRequest.requested_by),
            selectinload(ApprovalRequest.reviewed_by),
        )
        .where(ApprovalRequest.id == approval_id)
    )
    if request is None:
        raise NotFoundException("Approval request not found.")
    if request.status != PENDING:
        raise BadRequestException(f"Request is already '{request.status}'.")

    request.status = APPROVED if approve else REJECTED
    request.reviewed_by_id = reviewer.id
    request.decision_note = decision_note
    request.decided_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(request)
    logger.info(
        "Approval %s decided=%s by=%s", request.id, request.status, reviewer.id
    )
    return request


def to_read(request: ApprovalRequest) -> ApprovalRead:
    """Convert an approval request into its API representation."""

    def _summary(user: User | None) -> dict | None:
        if user is None:
            return None
        return {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role.value,
        }

    return ApprovalRead(
        id=request.id,
        action=request.action,
        resource_type=request.resource_type,
        resource_id=request.resource_id,
        payload_json=request.payload_json,
        reason=request.reason,
        status=request.status,
        decision_note=request.decision_note,
        decided_at=request.decided_at,
        created_at=request.created_at,
        updated_at=request.updated_at,
        requested_by=_summary(request.requested_by),
        reviewed_by=_summary(request.reviewed_by),
    )