import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.models.enums import SLAStatus, TicketPriority, TicketStatus
from app.models.sla import SLAConfiguration
from app.models.ticket import Ticket
from app.schemas.common import PaginatedResponse
from app.schemas.sla import SLAConfigurationUpsert, SLASummaryRead, TicketSLARead

DEFAULT_SLA_TARGETS: dict[TicketPriority, tuple[int, int]] = {
    TicketPriority.CRITICAL: (15, 240),
    TicketPriority.HIGH: (60, 480),
    TicketPriority.MEDIUM: (240, 1440),
    TicketPriority.LOW: (480, 4320),
}

PRIORITY_ORDER: dict[TicketPriority, int] = {
    TicketPriority.CRITICAL: 0,
    TicketPriority.HIGH: 1,
    TicketPriority.MEDIUM: 2,
    TicketPriority.LOW: 3,
}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


async def ensure_default_sla_configs(db: AsyncSession) -> None:
    """Seed default SLA configurations for any missing priority levels."""
    existing_priorities = set((await db.scalars(select(SLAConfiguration.priority))).all())
    created = False
    for priority, (response_mins, resolution_mins) in DEFAULT_SLA_TARGETS.items():
        if priority not in existing_priorities:
            db.add(
                SLAConfiguration(
                    priority=priority,
                    response_time_minutes=response_mins,
                    resolution_time_minutes=resolution_mins,
                    is_active=True,
                )
            )
            created = True
    if created:
        await db.commit()


async def list_sla_configs(db: AsyncSession) -> list[SLAConfiguration]:
    """Return all configured SLA policies ordered by priority."""
    configs = list((await db.scalars(select(SLAConfiguration))).all())
    configs.sort(key=lambda cfg: PRIORITY_ORDER.get(cfg.priority, 99))
    return configs


async def upsert_sla_config(
    db: AsyncSession,
    priority: TicketPriority,
    payload: SLAConfigurationUpsert,
) -> SLAConfiguration:
    """Create or update SLA configuration for a given ticket priority."""
    config = await db.scalar(
        select(SLAConfiguration).where(SLAConfiguration.priority == priority)
    )
    if config is None:
        config = SLAConfiguration(
            priority=priority,
            response_time_minutes=payload.response_time_minutes,
            resolution_time_minutes=payload.resolution_time_minutes,
            is_active=payload.is_active,
        )
        db.add(config)
    else:
        config.response_time_minutes = payload.response_time_minutes
        config.resolution_time_minutes = payload.resolution_time_minutes
        config.is_active = payload.is_active

    await db.commit()
    await db.refresh(config)
    return config


async def get_sla_targets(
    db: AsyncSession,
    priority: TicketPriority,
) -> tuple[SLAConfiguration | None, int, int]:
    """Fetch active SLA configuration for priority or fall back to defaults."""
    config = await db.scalar(
        select(SLAConfiguration).where(
            SLAConfiguration.priority == priority,
            SLAConfiguration.is_active.is_(True),
        )
    )
    if config is not None:
        return config, config.response_time_minutes, config.resolution_time_minutes

    default_resp, default_res = DEFAULT_SLA_TARGETS[priority]
    return None, default_resp, default_res


def calculate_sla_deadlines(
    created_at: datetime,
    response_time_minutes: int,
    resolution_time_minutes: int,
) -> tuple[datetime, datetime]:
    """Calculate UTC first-response and resolution deadlines from creation time."""
    base_utc = _ensure_utc(created_at) or datetime.now(UTC)
    return (
        base_utc + timedelta(minutes=response_time_minutes),
        base_utc + timedelta(minutes=resolution_time_minutes),
    )


def evaluate_ticket_sla(ticket: Ticket, now: datetime | None = None) -> TicketSLARead:
    """Compute SLA status, breach flags, and remaining time in UTC for a ticket."""
    current_time = _ensure_utc(now) or datetime.now(UTC)
    created_at = _ensure_utc(ticket.created_at) or current_time
    first_response_due = _ensure_utc(ticket.first_response_due_at)
    resolution_due = _ensure_utc(ticket.resolution_due_at)
    first_responded = _ensure_utc(ticket.first_responded_at)
    resolved_at = _ensure_utc(ticket.resolved_at)
    closed_at = _ensure_utc(ticket.closed_at)
    updated_at = _ensure_utc(ticket.updated_at) or current_time

    is_terminal = ticket.status in {TicketStatus.RESOLVED, TicketStatus.CLOSED}

    if first_response_due is None:
        is_response_breached = False
        response_remaining: int | None = None
    elif first_responded is not None:
        is_response_breached = first_responded > first_response_due
        response_remaining = None
    else:
        is_response_breached = current_time > first_response_due
        response_remaining = int((first_response_due - current_time).total_seconds())

    if resolution_due is None:
        is_resolution_breached = False
        resolution_remaining: int | None = None
    elif resolved_at is not None:
        is_resolution_breached = resolved_at > resolution_due
        resolution_remaining = None
    elif is_terminal:
        completion_time = closed_at or updated_at
        is_resolution_breached = completion_time > resolution_due
        resolution_remaining = None
    else:
        is_resolution_breached = current_time > resolution_due
        resolution_remaining = int((resolution_due - current_time).total_seconds())

    is_breached = is_response_breached or is_resolution_breached

    if is_breached:
        sla_status = SLAStatus.BREACHED
    elif is_terminal:
        sla_status = SLAStatus.MET
    else:
        sla_status = SLAStatus.ON_TRACK
        if (
            first_responded is None
            and first_response_due is not None
            and response_remaining is not None
        ):
            total_window = max((first_response_due - created_at).total_seconds(), 1.0)
            if response_remaining <= min(1800, total_window * 0.25):
                sla_status = SLAStatus.AT_RISK
        if resolution_due is not None and resolution_remaining is not None:
            total_res_window = max((resolution_due - created_at).total_seconds(), 1.0)
            if resolution_remaining <= min(1800, total_res_window * 0.25):
                sla_status = SLAStatus.AT_RISK

    return TicketSLARead(
        ticket_id=ticket.id,
        priority=ticket.priority,
        first_response_due_at=first_response_due,
        resolution_due_at=resolution_due,
        first_responded_at=first_responded,
        resolved_at=resolved_at,
        is_response_breached=is_response_breached,
        is_resolution_breached=is_resolution_breached,
        is_breached=is_breached,
        sla_status=sla_status,
        response_remaining_seconds=response_remaining,
        resolution_remaining_seconds=resolution_remaining,
    )


def breached_ticket_sql_filter(now: datetime | None = None) -> ColumnElement[bool]:
    """Build SQLAlchemy filter expression matching tickets with a breached SLA."""
    current_time = _ensure_utc(now) or datetime.now(UTC)
    terminal_statuses = [TicketStatus.RESOLVED, TicketStatus.CLOSED]

    return or_(
        and_(
            Ticket.first_response_due_at.is_not(None),
            Ticket.first_responded_at.is_not(None),
            Ticket.first_responded_at > Ticket.first_response_due_at,
        ),
        and_(
            Ticket.first_response_due_at.is_not(None),
            Ticket.first_responded_at.is_(None),
            Ticket.first_response_due_at < current_time,
        ),
        and_(
            Ticket.resolution_due_at.is_not(None),
            Ticket.resolved_at.is_not(None),
            Ticket.resolved_at > Ticket.resolution_due_at,
        ),
        and_(
            Ticket.resolution_due_at.is_not(None),
            Ticket.resolved_at.is_(None),
            Ticket.status.in_(terminal_statuses),
            func.coalesce(Ticket.closed_at, Ticket.updated_at) > Ticket.resolution_due_at,
        ),
        and_(
            Ticket.resolution_due_at.is_not(None),
            Ticket.resolved_at.is_(None),
            Ticket.status.not_in(terminal_statuses),
            Ticket.resolution_due_at < current_time,
        ),
    )


async def list_breached_tickets(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
    now: datetime | None = None,
) -> PaginatedResponse[TicketSLARead]:
    """Return paginated SLA evaluations for all breached tickets."""
    current_time = _ensure_utc(now) or datetime.now(UTC)
    condition = breached_ticket_sql_filter(current_time)

    total = int(await db.scalar(select(func.count()).select_from(Ticket).where(condition)) or 0)
    offset = (page - 1) * page_size
    tickets = list(
        (
            await db.scalars(
                select(Ticket)
                .options(selectinload(Ticket.creator), selectinload(Ticket.assignee))
                .where(condition)
                .order_by(Ticket.resolution_due_at.asc(), Ticket.created_at.asc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()
    )

    items = [evaluate_ticket_sla(ticket, now=current_time) for ticket in tickets]
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    return PaginatedResponse[TicketSLARead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_sla_summary(
    db: AsyncSession,
    now: datetime | None = None,
) -> SLASummaryRead:
    """Compute aggregate SLA status counts across all tickets."""
    current_time = _ensure_utc(now) or datetime.now(UTC)
    tickets = list((await db.scalars(select(Ticket))).all())

    counts = {
        SLAStatus.ON_TRACK: 0,
        SLAStatus.AT_RISK: 0,
        SLAStatus.BREACHED: 0,
        SLAStatus.MET: 0,
    }
    for ticket in tickets:
        evaluation = evaluate_ticket_sla(ticket, now=current_time)
        counts[evaluation.sla_status] += 1

    return SLASummaryRead(
        total_tickets=len(tickets),
        on_track=counts[SLAStatus.ON_TRACK],
        at_risk=counts[SLAStatus.AT_RISK],
        breached=counts[SLAStatus.BREACHED],
        met=counts[SLAStatus.MET],
    )
