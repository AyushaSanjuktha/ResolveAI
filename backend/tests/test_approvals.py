"""Tests for the approval workflow API and its RBAC."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from httpx import AsyncClient

from app.models.conversation import ApprovalRequest
from app.models.enums import UserRole


def make_request(actor_id, action="ticket.close", resource_id=None) -> ApprovalRequest:
    now = datetime.now(UTC)
    return ApprovalRequest(
        id=uuid4(),
        action=action,
        resource_type="ticket",
        resource_id=resource_id or uuid4(),
        payload_json='{"status": "closed"}',
        reason="Employee requested closure",
        requested_by_id=actor_id,
        status="pending",
        created_at=now - timedelta(minutes=5),
        updated_at=now - timedelta(minutes=5),
    )


async def test_approval_list_requires_staff_role(
    client: AsyncClient, create_user, auth_headers
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    denied = await client.get("/api/v1/approvals", headers=auth_headers(employee))
    assert denied.status_code == 403

    unauthenticated = await client.get("/api/v1/approvals")
    assert unauthenticated.status_code == 401

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    allowed = await client.get("/api/v1/approvals", headers=auth_headers(agent))
    assert allowed.status_code == 200


async def test_list_requests_returns_real_records(
    client: AsyncClient, db_session, create_user, auth_headers
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    request = make_request(employee.id)
    db_session.add(request)
    await db_session.commit()

    manager = await create_user(role=UserRole.MANAGER)
    response = await client.get(
        "/api/v1/approvals", params={"status": "pending"}, headers=auth_headers(manager)
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    entry = body[0]
    assert entry["id"] == str(request.id)
    assert entry["status"] == "pending"
    assert entry["action"] == "ticket.close"
    assert entry["resource_type"] == "ticket"
    assert entry["requested_by"]["full_name"] == employee.full_name
    # The payload is the stored record, never invented.
    assert "closed" in entry["payload_json"]


async def test_decision_requires_manager_or_admin(
    client: AsyncClient, db_session, create_user, auth_headers
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    request = make_request(employee.id)
    db_session.add(request)
    await db_session.commit()

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    denied = await client.post(
        f"/api/v1/approvals/{request.id}/decision",
        json={"approve": True},
        headers=auth_headers(agent),
    )
    assert denied.status_code == 403

    admin = await create_user(role=UserRole.ADMIN)
    approved = await client.post(
        f"/api/v1/approvals/{request.id}/decision",
        json={"approve": True, "decision_note": "Verified with employee"},
        headers=auth_headers(admin),
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["decision_note"] == "Verified with employee"
    assert body["reviewed_by"]["full_name"] == admin.full_name


async def test_decision_is_final_and_cannot_be_re_decided(
    client: AsyncClient, db_session, create_user, auth_headers
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    request = make_request(employee.id)
    db_session.add(request)
    await db_session.commit()

    admin = await create_user(role=UserRole.ADMIN)
    first = await client.post(
        f"/api/v1/approvals/{request.id}/decision",
        json={"approve": False, "decision_note": "Insufficient evidence"},
        headers=auth_headers(admin),
    )
    assert first.status_code == 200
    assert first.json()["status"] == "rejected"

    second = await client.post(
        f"/api/v1/approvals/{request.id}/decision",
        json={"approve": True},
        headers=auth_headers(admin),
    )
    assert second.status_code == 400
    assert "already" in second.json()["error"]["message"].lower()


async def test_unknown_approval_is_not_found(
    client: AsyncClient, create_user, auth_headers
) -> None:
    admin = await create_user(role=UserRole.ADMIN)
    response = await client.post(
        f"/api/v1/approvals/{uuid4()}/decision",
        json={"approve": True},
        headers=auth_headers(admin),
    )
    assert response.status_code == 404