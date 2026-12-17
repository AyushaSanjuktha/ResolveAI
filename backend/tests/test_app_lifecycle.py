import pytest

from app.core.logging import configure_logging
from app.db import session as db_session_module
from app.db.session import check_database_health, dispose_engine, get_db
from app.main import create_app, lifespan


async def test_app_lifespan_and_logging(tmp_path, monkeypatch) -> None:
    configure_logging("DEBUG")
    configure_logging("INFO")

    app = create_app()
    async with lifespan(app):
        assert await check_database_health() is True

    assert db_session_module._engine is None


async def test_get_db_and_health_failure(tmp_path, monkeypatch) -> None:
    db_file = tmp_path / "lifecycle.db"
    engine, session_factory = db_session_module.create_engine_and_sessionmaker(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        echo=False,
    )
    db_session_module._engine = engine
    db_session_module._session_factory = session_factory

    assert await check_database_health() is True

    with pytest.raises(RuntimeError):
        async for _session in get_db():
            raise RuntimeError("Force rollback path")

    await dispose_engine()

    # After disposing and pointing to an unreachable URL, health check returns False
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://invalid:invalid@127.0.0.1:1/none")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        assert await check_database_health() is False
    finally:
        await dispose_engine()
        monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
        get_settings.cache_clear()
