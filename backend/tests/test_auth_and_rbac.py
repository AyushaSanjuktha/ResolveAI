from uuid import uuid4

from httpx import AsyncClient

from app.models.enums import UserRole


async def test_register_and_login_flow(client: AsyncClient) -> None:
    register_payload = {
        "email": "Alice@Example.com",
        "full_name": "Alice Capstone",
        "password": "StrongPassword!1",
    }
    reg_res = await client.post("/api/v1/auth/register", json=register_payload)
    assert reg_res.status_code == 201
    user_data = reg_res.json()
    assert user_data["email"] == "alice@example.com"
    assert user_data["role"] == "employee"
    assert "hashed_password" not in user_data

    dup_res = await client.post("/api/v1/auth/register", json=register_payload)
    assert dup_res.status_code == 409

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword!1"},
    )
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["access_token"]
    assert "hashed_password" not in token_data["user"]

    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"


async def test_invalid_login_and_unauthenticated_access(
    client: AsyncClient,
    create_user,
) -> None:
    user = await create_user(email="bob@example.com", password="ValidPass!123")

    wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "WrongPass!123"},
    )
    assert wrong_pw.status_code == 401

    unknown_email = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "ValidPass!123"},
    )
    assert unknown_email.status_code == 401

    inactive = await create_user(
        email="disabled@example.com",
        password="ValidPass!123",
        is_active=False,
    )
    inactive_login = await client.post(
        "/api/v1/auth/login",
        json={"email": inactive.email, "password": "ValidPass!123"},
    )
    assert inactive_login.status_code == 403

    unauth_me = await client.get("/api/v1/auth/me")
    assert unauth_me.status_code == 401

    unauth_tickets = await client.get("/api/v1/tickets")
    assert unauth_tickets.status_code == 401


async def test_rbac_user_management_permissions(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    admin = await create_user(role=UserRole.ADMIN)
    manager = await create_user(role=UserRole.MANAGER)
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    employee = await create_user(role=UserRole.EMPLOYEE)

    # Employee & Support Agent cannot list users
    assert (await client.get("/api/v1/users", headers=auth_headers(employee))).status_code == 403
    assert (await client.get("/api/v1/users", headers=auth_headers(agent))).status_code == 403

    # Manager can list and view users, but cannot update roles
    mgr_list = await client.get("/api/v1/users", headers=auth_headers(manager))
    assert mgr_list.status_code == 200
    assert mgr_list.json()["total"] == 4

    mgr_get = await client.get(f"/api/v1/users/{employee.id}", headers=auth_headers(manager))
    assert mgr_get.status_code == 200

    mgr_patch = await client.patch(
        f"/api/v1/users/{employee.id}/role",
        json={"role": "support_agent"},
        headers=auth_headers(manager),
    )
    assert mgr_patch.status_code == 403

    # Admin can promote employee and cannot self-demote
    admin_patch = await client.patch(
        f"/api/v1/users/{employee.id}/role",
        json={"role": "support_agent"},
        headers=auth_headers(admin),
    )
    assert admin_patch.status_code == 200
    assert admin_patch.json()["role"] == "support_agent"

    self_demote = await client.patch(
        f"/api/v1/users/{admin.id}/role",
        json={"role": "employee"},
        headers=auth_headers(admin),
    )
    assert self_demote.status_code == 400

    missing_user = await client.get(f"/api/v1/users/{uuid4()}", headers=auth_headers(admin))
    assert missing_user.status_code == 404
