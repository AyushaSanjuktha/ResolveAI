import math
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)
from app.core.security import hash_password, verify_password
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserRead
from app.schemas.common import PaginatedResponse


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    """Register a new employee user account."""
    existing = await db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise ConflictException("An account with this email already exists.")

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=UserRole.EMPLOYEE,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> User:
    """Authenticate a user by email and password."""
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedException("Invalid email or password.")

    if not user.is_active:
        raise ForbiddenException("User account is inactive.")

    return user


async def get_user_by_id(db: AsyncSession, user_id: UUID) -> User:
    """Fetch a user by UUID or raise NotFoundException."""
    user = await db.get(User, user_id)
    if user is None:
        raise NotFoundException("User not found.")
    return user


async def list_users(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
    role: UserRole | None = None,
) -> PaginatedResponse[UserRead]:
    """Return paginated users filtered optionally by role."""
    stmt = select(User)
    count_stmt = select(func.count()).select_from(User)

    if role is not None:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)

    total = int(await db.scalar(count_stmt) or 0)
    offset = (page - 1) * page_size
    result = await db.scalars(
        stmt.order_by(User.created_at.desc()).offset(offset).limit(page_size)
    )
    users = list(result.all())
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    return PaginatedResponse[UserRead](
        items=[UserRead.model_validate(u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def update_user_role(
    db: AsyncSession,
    target_user_id: UUID,
    new_role: UserRole,
    actor: User,
) -> User:
    """Update a user's RBAC role (Admin only)."""
    user = await get_user_by_id(db, target_user_id)
    if user.id == actor.id and new_role != UserRole.ADMIN:
        raise BadRequestException("Administrators cannot remove their own Admin role.")

    user.role = new_role
    await db.commit()
    await db.refresh(user)
    return user
