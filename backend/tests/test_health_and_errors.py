from unittest.mock import AsyncMock

from httpx import AsyncClient

from app.api.v1 import health as health_router_module


async def test_health_endpoint(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "ResolveAI"
    assert "version" in data


async def test_readiness_endpoint_ready(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


async def test_readiness_endpoint_not_ready(
    client: AsyncClient,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        health_router_module,
        "check_database_health",
        AsyncMock(return_value=False),
    )
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "disconnected"}


async def test_validation_error_format(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/login", json={"email": "not-an-email"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"] == "Request validation failed"
    assert isinstance(body["error"]["details"], list)


async def test_unknown_route_http_error_format(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "http_404"
