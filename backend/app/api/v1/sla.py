from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.enums import TicketPriority, UserRole
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.sla import (
    SLAConfigurationRead,
    SLAConfigurationUpsert,
    SLASummaryRead,
    TicketSLARead,
)
from app.services.sla_service import (
    get_sla_summary,
    list_breached_tickets,
    list_sla_configs,
    upsert_sla_config,
)

router = APIRouter(prefix="/sla", tags=["SLA"])


@router.get(
    "/configs",
    response_model=list[SLAConfigurationRead],
    summary="List SLA configurations by priority",
)
async def get_sla_configs(
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SLAConfigurationRead]:
    configs = await list_sla_configs(db)
    return [SLAConfigurationRead.model_validate(cfg) for cfg in configs]


@router.put(
    "/configs/{priority}",
    response_model=SLAConfigurationRead,
    summary="Create or update SLA targets for a priority (Admin and Manager only)",
)
async def put_sla_config(
    priority: TicketPriority,
    payload: SLAConfigurationUpsert,
    _current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
) -> SLAConfigurationRead:
    config = await upsert_sla_config(db, priority, payload)
    return SLAConfigurationRead.model_validate(config)


@router.get(
    "/breached",
    response_model=PaginatedResponse[TicketSLARead],
    summary="List tickets with breached SLAs (Staff only)",
)
async def get_breached_tickets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT)
    ),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[TicketSLARead]:
    return await list_breached_tickets(db, page=page, page_size=page_size)


@router.get(
    "/summary",
    response_model=SLASummaryRead,
    summary="Get aggregate SLA metrics summary (Staff only)",
)
async def get_sla_metrics_summary(
    _current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT)
    ),
    db: AsyncSession = Depends(get_db),
) -> SLASummaryRead:
    return await get_sla_summary(db)
