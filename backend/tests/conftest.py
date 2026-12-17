import os
from collections.abc import AsyncGenerator, Callable, Coroutine
from pathlib import Path
from typing import Any
from uuid import uuid4

# Configure isolated test environment before importing application modules
os.environ["APP_ENV"] = "testing"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-at-least-32-chars-long"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.db import session as db_session_module
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models.enums import UserRole
from app.models.user import User
from app.services.sla_service import ensure_default_sla_configs

get_settings.cache_clear()


@pytest.fixture
async def test_session_factory(
    tmp_path: Path,
) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    db_file = tmp_path / "test_resolveai.db"
    test_db_url = f"sqlite+aiosqlite:///{db_file}"

    engine = create_async_engine(test_db_url, echo=False)
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        await ensure_default_sla_configs(session)

    db_session_module._engine = engine
    db_session_module._session_factory = session_factory

    try:
        yield session_factory
    finally:
        await engine.dispose()
        db_session_module._engine = None
        db_session_module._session_factory = None


@pytest.fixture
async def db_session(
    test_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    async with test_session_factory() as session:
        yield session


@pytest.fixture
async def client(
    test_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with test_session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest.fixture
def create_user(
    db_session: AsyncSession,
) -> Callable[..., Coroutine[Any, Any, User]]:
    async def _create_user(
        email: str | None = None,
        full_name: str = "Test User",
        password: str = "StrongPass!123",
        role: UserRole = UserRole.EMPLOYEE,
        is_active: bool = True,
    ) -> User:
        user = User(
            email=email or f"user-{uuid4().hex[:8]}@example.com",
            full_name=full_name,
            hashed_password=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(user)
        return user

    return _create_user


@pytest.fixture
def auth_headers() -> Callable[[User], dict[str, str]]:
    def _auth_headers(user: User) -> dict[str, str]:
        token = create_access_token(subject=user.id, role=user.role.value)
        return {"Authorization": f"Bearer {token}"}

    return _auth_headers
