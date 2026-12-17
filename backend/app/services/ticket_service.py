import math
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.models.enums import TicketPriority, TicketStatus, UserRole
from app.models.ticket import Ticket, TicketComment, TicketStatusHistory
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.ticket import (
    TicketAssignRequest,
    TicketCommentCreate,
    TicketCommentRead,
    TicketCreate,
    TicketDetailRead,
    TicketRead,
    TicketStatusHistoryRead,
    TicketStatusUpdate,
    TicketUpdate,
)
from app.services.sla_service import (
    breached_ticket_sql_filter,
    calculate_sla_deadlines,
    evaluate_ticket_sla,
    get_sla_targets,
)

STAFF_ROLES = {UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT}

ALLOWED_STATUS_TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.OPEN: {
        TicketStatus.IN_PROGRESS,
        TicketStatus.WAITING_ON_CUSTOMER,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.IN_PROGRESS: {
        TicketStatus.OPEN,
        TicketStatus.WAITING_ON_CUSTOMER,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.WAITING_ON_CUSTOMER: {
        TicketStatus.IN_PROGRESS,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.RESOLVED: {
        TicketStatus.CLOSED,
        TicketStatus.IN_PROGRESS,
    },
    TicketStatus.CLOSED: {
        TicketStatus.IN_PROGRESS,
    },
}


def _generate_ticket_number() -> str:
    return f"TKT-{uuid4().hex[:8].upper()}"


def _ensure_ticket_access(ticket: Ticket, current_user: User) -> None:
    if current_user.role == UserRole.EMPLOYEE and ticket.created_by_id != current_user.id:
        raise ForbiddenException("You can only access your own tickets.")


def to_ticket_read(ticket: Ticket, now: datetime | None = None) -> TicketRead:
    return TicketRead(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        description=ticket.description,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        created_by_id=ticket.created_by_id,
        assignee_id=ticket.assignee_id,
        creator=ticket.creator,
        assignee=ticket.assignee,
        first_response_due_at=ticket.first_response_due_at,
        resolution_due_at=ticket.resolution_due_at,
        first_responded_at=ticket.first_responded_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        rag_context_used=ticket.rag_context_used,
        sla=evaluate_ticket_sla(ticket, now=now),
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def to_ticket_detail_read(
    ticket: Ticket,
    viewer: User,
    now: datetime | None = None,
) -> TicketDetailRead:
    visible_comments = [
        TicketCommentRead.model_validate(comment)
        for comment in ticket.comments
        if not comment.is_internal or viewer.role in STAFF_ROLES
    ]
    history = [
        TicketStatusHistoryRead.model_validate(entry) for entry in ticket.status_history
    ]
    base = to_ticket_read(ticket, now=now)
    return TicketDetailRead(
        **base.model_dump(),
        comments=visible_comments,
        status_history=history,
    )


async def _load_ticket(db: AsyncSession, ticket_id: UUID, with_details: bool = False) -> Ticket:
    stmt = select(Ticket).where(Ticket.id == ticket_id)
    if with_details:
        stmt = stmt.options(
            selectinload(Ticket.creator),
            selectinload(Ticket.assignee),
            selectinload(Ticket.comments).selectinload(TicketComment.author),
            selectinload(Ticket.status_history).selectinload(TicketStatusHistory.changed_by),
        )
    else:
        stmt = stmt.options(selectinload(Ticket.creator), selectinload(Ticket.assignee))

    ticket = await db.scalar(stmt)
    if ticket is None:
        raise NotFoundException("Ticket not found.")
    return ticket


async def create_ticket(
    db: AsyncSession,
    payload: TicketCreate,
    current_user: User,
) -> Ticket:
    """Create a support ticket, compute SLA deadlines, and log initial history."""
    now = datetime.now(UTC)
    sla_config, response_mins, resolution_mins = await get_sla_targets(db, payload.priority)
    first_response_due_at, resolution_due_at = calculate_sla_deadlines(
        now, response_mins, resolution_mins
    )

    ticket = Ticket(
        ticket_number=_generate_ticket_number(),
        title=payload.title,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status=TicketStatus.OPEN,
        created_by_id=current_user.id,
        sla_config_id=sla_config.id if sla_config else None,
        first_response_due_at=first_response_due_at,
        resolution_due_at=resolution_due_at,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    await db.flush()

    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            changed_by_id=current_user.id,
            from_status=None,
            to_status=TicketStatus.OPEN,
            reason="Ticket created",
            created_at=now,
        )
    )
    await db.commit()
    return await _load_ticket(db, ticket.id, with_details=False)


async def list_tickets(
    db: AsyncSession,
    current_user: User,
    page: int = 1,
    page_size: int = 20,
    priority: TicketPriority | None = None,
    status: TicketStatus | None = None,
    assignee_id: UUID | None = None,
    category: str | None = None,
    breached: bool | None = None,
    search: str | None = None,
) -> PaginatedResponse[TicketRead]:
    """List tickets with pagination, filters, and role-based visibility."""
    now = datetime.now(UTC)
    filters = []

    if current_user.role == UserRole.EMPLOYEE:
        filters.append(Ticket.created_by_id == current_user.id)

    if priority is not None:
        filters.append(Ticket.priority == priority)
    if status is not None:
        filters.append(Ticket.status == status)
    if assignee_id is not None:
        filters.append(Ticket.assignee_id == assignee_id)
    if category is not None and category.strip():
        filters.append(Ticket.category == category.strip().lower().replace(" ", "_"))
    if search is not None and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(or_(Ticket.title.ilike(pattern), Ticket.ticket_number.ilike(pattern)))
    if breached is True:
        filters.append(breached_ticket_sql_filter(now))
    elif breached is False:
        filters.append(~breached_ticket_sql_filter(now))

    count_stmt = select(func.count()).select_from(Ticket)
    query_stmt = select(Ticket).options(
        selectinload(Ticket.creator),
        selectinload(Ticket.assignee),
    )

    if filters:
        count_stmt = count_stmt.where(*filters)
        query_stmt = query_stmt.where(*filters)

    total = int(await db.scalar(count_stmt) or 0)
    offset = (page - 1) * page_size
    tickets = list(
        (
            await db.scalars(
                query_stmt.order_by(Ticket.created_at.desc()).offset(offset).limit(page_size)
            )
        ).all()
    )

    items = [to_ticket_read(ticket, now=now) for ticket in tickets]
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    return PaginatedResponse[TicketRead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_ticket_detail(
    db: AsyncSession,
    ticket_id: UUID,
    current_user: User,
) -> Ticket:
    """Retrieve full ticket details after verifying access permissions."""
    ticket = await _load_ticket(db, ticket_id, with_details=True)
    _ensure_ticket_access(ticket, current_user)
    return ticket


async def update_ticket(
    db: AsyncSession,
    ticket_id: UUID,
    payload: TicketUpdate,
    current_user: User,
) -> Ticket:
    """Update ticket metadata and recalculate SLA deadlines if priority changes."""
    ticket = await _load_ticket(db, ticket_id, with_details=False)
    _ensure_ticket_access(ticket, current_user)

    if current_user.role == UserRole.EMPLOYEE and ticket.status != TicketStatus.OPEN:
        raise ForbiddenException("Employees can only edit tickets while they are open.")

    if payload.title is not None:
        ticket.title = payload.title
    if payload.description is not None:
        ticket.description = payload.description
    if payload.category is not None:
        ticket.category = payload.category
    if payload.priority is not None and payload.priority != ticket.priority:
        ticket.priority = payload.priority
        sla_config, response_mins, resolution_mins = await get_sla_targets(db, payload.priority)
        first_response_due_at, resolution_due_at = calculate_sla_deadlines(
            ticket.created_at, response_mins, resolution_mins
        )
        ticket.sla_config_id = sla_config.id if sla_config else None
        ticket.first_response_due_at = first_response_due_at
        ticket.resolution_due_at = resolution_due_at

    ticket.updated_at = datetime.now(UTC)
    await db.commit()
    return await _load_ticket(db, ticket.id, with_details=False)


async def assign_ticket(
    db: AsyncSession,
    ticket_id: UUID,
    payload: TicketAssignRequest,
    current_user: User,
) -> Ticket:
    """Assign or unassign a ticket to a support staff member."""
    if current_user.role not in STAFF_ROLES:
        raise ForbiddenException("Only support staff, managers, or admins can assign tickets.")

    ticket = await _load_ticket(db, ticket_id, with_details=False)

    if payload.assignee_id is not None:
        assignee = await db.get(User, payload.assignee_id)
        if assignee is None:
            raise NotFoundException("Assignee user not found.")
        if not assignee.is_active:
            raise BadRequestException("Cannot assign a ticket to an inactive user.")
        if assignee.role not in STAFF_ROLES:
            raise BadRequestException(
                "Tickets can only be assigned to Support Agents, Managers, or Admins."
            )
        ticket.assignee_id = assignee.id
    else:
        ticket.assignee_id = None

    ticket.updated_at = datetime.now(UTC)
    await db.commit()
    return await _load_ticket(db, ticket.id, with_details=False)


async def change_ticket_status(
    db: AsyncSession,
    ticket_id: UUID,
    payload: TicketStatusUpdate,
    current_user: User,
) -> Ticket:
    """Transition ticket status, update SLA milestones, and append audit history."""
    if current_user.role not in STAFF_ROLES:
        raise ForbiddenException(
            "Only support agents, managers, or admins can change ticket status."
        )

    ticket = await _load_ticket(db, ticket_id, with_details=False)
    from_status = ticket.status
    to_status = payload.status

    if from_status == to_status:
        raise BadRequestException(f"Ticket is already in '{to_status.value}' status.")

    allowed = ALLOWED_STATUS_TRANSITIONS.get(from_status, set())
    if to_status not in allowed:
        raise BadRequestException(
            f"Invalid status transition from '{from_status.value}' to '{to_status.value}'."
        )

    now = datetime.now(UTC)
    ticket.status = to_status
    ticket.updated_at = now

    if from_status == TicketStatus.OPEN and ticket.first_responded_at is None:
        ticket.first_responded_at = now

    if to_status == TicketStatus.RESOLVED:
        ticket.resolved_at = now
        ticket.closed_at = None
    elif to_status == TicketStatus.CLOSED:
        if ticket.resolved_at is None:
            ticket.resolved_at = now
        ticket.closed_at = now
    elif from_status in {TicketStatus.RESOLVED, TicketStatus.CLOSED}:
        ticket.resolved_at = None
        ticket.closed_at = None

    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            changed_by_id=current_user.id,
            from_status=from_status,
            to_status=to_status,
            reason=payload.reason,
            created_at=now,
        )
    )
    await db.commit()
    return await _load_ticket(db, ticket.id, with_details=False)


async def add_comment(
    db: AsyncSession,
    ticket_id: UUID,
    payload: TicketCommentCreate,
    current_user: User,
) -> TicketComment:
    """Add a comment to a ticket and record first response for staff public replies."""
    ticket = await _load_ticket(db, ticket_id, with_details=False)
    _ensure_ticket_access(ticket, current_user)

    if payload.is_internal and current_user.role == UserRole.EMPLOYEE:
        raise ForbiddenException("Employees cannot create internal comments.")

    now = datetime.now(UTC)
    comment = TicketComment(
        ticket_id=ticket.id,
        author_id=current_user.id,
        body=payload.body,
        is_internal=payload.is_internal,
        created_at=now,
        updated_at=now,
    )
    db.add(comment)

    if (
        current_user.role in STAFF_ROLES
        and not payload.is_internal
        and ticket.first_responded_at is None
    ):
        ticket.first_responded_at = now

    ticket.updated_at = now
    await db.commit()

    loaded_comment = await db.scalar(
        select(TicketComment)
        .options(selectinload(TicketComment.author))
        .where(TicketComment.id == comment.id)
    )
    assert loaded_comment is not None
    return loaded_comment


async def list_comments(
    db: AsyncSession,
    ticket_id: UUID,
    current_user: User,
) -> list[TicketComment]:
    """List visible comments for a ticket."""
    ticket = await _load_ticket(db, ticket_id, with_details=False)
    _ensure_ticket_access(ticket, current_user)

    stmt = (
        select(TicketComment)
        .options(selectinload(TicketComment.author))
        .where(TicketComment.ticket_id == ticket.id)
        .order_by(TicketComment.created_at.asc())
    )
    if current_user.role == UserRole.EMPLOYEE:
        stmt = stmt.where(TicketComment.is_internal.is_(False))

    return list((await db.scalars(stmt)).all())


async def list_status_history(
    db: AsyncSession,
    ticket_id: UUID,
    current_user: User,
) -> list[TicketStatusHistory]:
    """List chronological status audit history for a ticket."""
    ticket = await _load_ticket(db, ticket_id, with_details=False)
    _ensure_ticket_access(ticket, current_user)

    stmt = (
        select(TicketStatusHistory)
        .options(selectinload(TicketStatusHistory.changed_by))
        .where(TicketStatusHistory.ticket_id == ticket.id)
        .order_by(TicketStatusHistory.created_at.asc())
    )
    return list((await db.scalars(stmt)).all())
