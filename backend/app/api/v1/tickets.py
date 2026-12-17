from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.enums import TicketPriority, TicketStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.sla import TicketSLARead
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
from app.services.sla_service import evaluate_ticket_sla
from app.services.ticket_service import (
    add_comment,
    assign_ticket,
    change_ticket_status,
    create_ticket,
    get_ticket_detail,
    list_comments,
    list_status_history,
    list_tickets,
    to_ticket_detail_read,
    to_ticket_read,
    update_ticket,
)

router = APIRouter(prefix="/tickets", tags=["Tickets"])


@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new support ticket",
)
async def create_ticket_endpoint(
    payload: TicketCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketRead:
    ticket = await create_ticket(db, payload, current_user)
    return to_ticket_read(ticket)


@router.get(
    "",
    response_model=PaginatedResponse[TicketRead],
    summary="List tickets with pagination and filters",
)
async def list_tickets_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    priority: TicketPriority | None = Query(default=None),
    status_filter: TicketStatus | None = Query(default=None, alias="status"),
    assignee_id: UUID | None = Query(default=None),
    category: str | None = Query(default=None),
    breached: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[TicketRead]:
    return await list_tickets(
        db=db,
        current_user=current_user,
        page=page,
        page_size=page_size,
        priority=priority,
        status=status_filter,
        assignee_id=assignee_id,
        category=category,
        breached=breached,
        search=search,
    )


@router.get(
    "/{ticket_id}",
    response_model=TicketDetailRead,
    summary="Get ticket details including comments, history, and SLA status",
)
async def get_ticket_endpoint(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketDetailRead:
    ticket = await get_ticket_detail(db, ticket_id, current_user)
    return to_ticket_detail_read(ticket, viewer=current_user)


@router.patch(
    "/{ticket_id}",
    response_model=TicketRead,
    summary="Update ticket title, description, category, or priority",
)
async def update_ticket_endpoint(
    ticket_id: UUID,
    payload: TicketUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketRead:
    ticket = await update_ticket(db, ticket_id, payload, current_user)
    return to_ticket_read(ticket)


@router.patch(
    "/{ticket_id}/assign",
    response_model=TicketRead,
    summary="Assign or unassign a ticket (Staff only)",
)
async def assign_ticket_endpoint(
    ticket_id: UUID,
    payload: TicketAssignRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketRead:
    ticket = await assign_ticket(db, ticket_id, payload, current_user)
    return to_ticket_read(ticket)


@router.patch(
    "/{ticket_id}/status",
    response_model=TicketRead,
    summary="Transition ticket status (Staff only)",
)
async def change_ticket_status_endpoint(
    ticket_id: UUID,
    payload: TicketStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketRead:
    ticket = await change_ticket_status(db, ticket_id, payload, current_user)
    return to_ticket_read(ticket)


@router.post(
    "/{ticket_id}/comments",
    response_model=TicketCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a comment to a ticket",
)
async def add_comment_endpoint(
    ticket_id: UUID,
    payload: TicketCommentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketCommentRead:
    comment = await add_comment(db, ticket_id, payload, current_user)
    return TicketCommentRead.model_validate(comment)


@router.get(
    "/{ticket_id}/comments",
    response_model=list[TicketCommentRead],
    summary="List visible comments for a ticket",
)
async def list_comments_endpoint(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TicketCommentRead]:
    comments = await list_comments(db, ticket_id, current_user)
    return [TicketCommentRead.model_validate(c) for c in comments]


@router.get(
    "/{ticket_id}/history",
    response_model=list[TicketStatusHistoryRead],
    summary="View status transition history for a ticket",
)
async def list_history_endpoint(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TicketStatusHistoryRead]:
    history = await list_status_history(db, ticket_id, current_user)
    return [TicketStatusHistoryRead.model_validate(entry) for entry in history]


@router.get(
    "/{ticket_id}/sla",
    response_model=TicketSLARead,
    summary="Get real-time SLA status and deadlines for a ticket",
)
async def get_ticket_sla_endpoint(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TicketSLARead:
    ticket = await get_ticket_detail(db, ticket_id, current_user)
    return evaluate_ticket_sla(ticket)
