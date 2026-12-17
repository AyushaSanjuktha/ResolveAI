from datetime import timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.config import Settings
from app.core.exceptions import UnauthorizedException
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password_strength,
    verify_password,
)


def test_argon2_hash_and_verify() -> None:
    hashed = hash_password("MySecure!Pass1")
    assert hashed.startswith("$argon2")
    assert verify_password("MySecure!Pass1", hashed) is True
    assert verify_password("WrongPassword!1", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False


@pytest.mark.parametrize(
    "weak_password",
    [
        "Short1!",
        "alllowercase1!",
        "ALLUPPERCASE1!",
        "NoDigitsHere!",
        "NoSpecialChar123",
    ],
)
def test_password_strength_rejects_weak_passwords(weak_password: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(weak_password)


def test_jwt_create_and_decode_errors() -> None:
    uid = uuid4()
    token = create_access_token(subject=uid, role="admin")
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["role"] == "admin"

    expired = create_access_token(subject=uid, role="admin", expires_delta=timedelta(seconds=-5))
    with pytest.raises(UnauthorizedException):
        decode_access_token(expired)

    with pytest.raises(UnauthorizedException):
        decode_access_token("invalid.jwt.token")


def test_settings_cors_parsing_and_production_secret_guard() -> None:
    settings = Settings(
        JWT_SECRET_KEY="a-very-strong-test-secret-key-1234",
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        CORS_ORIGINS="http://localhost:5173, https://app.example.com",
    )
    assert settings.CORS_ORIGINS == ["http://localhost:5173", "https://app.example.com"]

    with pytest.raises(ValueError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="change-me-to-a-long-random-secret",
            DATABASE_URL="sqlite+aiosqlite:///:memory:",
        )


def test_settings_reads_comma_separated_cors_from_env_file(tmp_path) -> None:
    """Regression: comma-separated CORS_ORIGINS in .env must not be JSON-decoded."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=testing\n"
        "JWT_SECRET_KEY=a-very-strong-test-secret-key-1234\n"
        "DATABASE_URL=sqlite+aiosqlite:///:memory:\n"
        "CORS_ORIGINS=http://localhost:5173,http://localhost:3000\n",
        encoding="utf-8",
    )
    loaded = Settings(
        _env_file=str(env_file),
        JWT_SECRET_KEY="a-very-strong-test-secret-key-1234",
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
    )
    assert loaded.CORS_ORIGINS == ["http://localhost:5173", "http://localhost:3000"]


async def test_inactive_or_missing_user_token_rejected(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    inactive_user = await create_user(is_active=False)
    res = await client.get("/api/v1/auth/me", headers=auth_headers(inactive_user))
    assert res.status_code == 403

    missing_token = create_access_token(subject=uuid4(), role="employee")
    res_missing = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {missing_token}"},
    )
    assert res_missing.status_code == 401
