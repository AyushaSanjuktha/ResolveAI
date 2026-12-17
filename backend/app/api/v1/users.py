from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import UserRead, UserRoleUpdate
from app.schemas.common import PaginatedResponse
from app.services.auth_service import get_user_by_id, list_users, update_user_role

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "",
    response_model=PaginatedResponse[UserRead],
    summary="List users (Admin and Manager only)",
)
async def get_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    role: UserRole | None = Query(default=None),
    _current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[UserRead]:
    return await list_users(db, page=page, page_size=page_size, role=role)


@router.get(
    "/{user_id}",
    response_model=UserRead,
    summary="Get user by ID (Admin and Manager only)",
)
async def get_user(
    user_id: UUID,
    _current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    user = await get_user_by_id(db, user_id)
    return UserRead.model_validate(user)


@router.patch(
    "/{user_id}/role",
    response_model=UserRead,
    summary="Update user role (Admin only)",
)
async def patch_user_role(
    user_id: UUID,
    payload: UserRoleUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    user = await update_user_role(
        db,
        target_user_id=user_id,
        new_role=payload.role,
        actor=current_user,
    )
    return UserRead.model_validate(user)
