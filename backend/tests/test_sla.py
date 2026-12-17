from datetime import UTC, datetime, timedelta
from uuid import uuid4

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SLAStatus, TicketPriority, TicketStatus, UserRole
from app.models.ticket import Ticket
from app.services.sla_service import calculate_sla_deadlines, evaluate_ticket_sla


def test_sla_deadline_and_status_calculations() -> None:
    created_at = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    resp_due, res_due = calculate_sla_deadlines(created_at, 60, 480)
    assert resp_due == datetime(2026, 12, 16, 11, 0, tzinfo=UTC)
    assert res_due == datetime(2026, 12, 16, 18, 0, tzinfo=UTC)

    base_ticket = Ticket(
        id=uuid4(),
        ticket_number="TKT-UNIT0001",
        title="SLA test",
        description="Testing SLA calculation states",
        category="it_support",
        priority=TicketPriority.HIGH,
        status=TicketStatus.OPEN,
        created_by_id=uuid4(),
        first_response_due_at=resp_due,
        resolution_due_at=res_due,
        created_at=created_at,
        updated_at=created_at,
    )

    # On track 10 minutes after creation
    on_track = evaluate_ticket_sla(base_ticket, now=created_at + timedelta(minutes=10))
    assert on_track.sla_status == SLAStatus.ON_TRACK
    assert on_track.is_breached is False
    assert on_track.response_remaining_seconds == 50 * 60

    # At risk 50 minutes after creation (10 minutes left <= 25% of 60m)
    at_risk = evaluate_ticket_sla(base_ticket, now=created_at + timedelta(minutes=50))
    assert at_risk.sla_status == SLAStatus.AT_RISK
    assert at_risk.is_breached is False

    # Breached response 70 minutes after creation with no response
    breached_resp = evaluate_ticket_sla(base_ticket, now=created_at + timedelta(minutes=70))
    assert breached_resp.sla_status == SLAStatus.BREACHED
    assert breached_resp.is_response_breached is True
    assert breached_resp.is_resolution_breached is False
    assert breached_resp.response_remaining_seconds == -600

    # Met when responded and resolved within SLA
    base_ticket.first_responded_at = created_at + timedelta(minutes=20)
    base_ticket.resolved_at = created_at + timedelta(minutes=120)
    base_ticket.status = TicketStatus.RESOLVED
    met = evaluate_ticket_sla(base_ticket, now=created_at + timedelta(hours=10))
    assert met.sla_status == SLAStatus.MET
    assert met.is_breached is False


async def test_sla_config_endpoints_and_breach_detection(
    client: AsyncClient,
    db_session: AsyncSession,
    create_user,
    auth_headers,
) -> None:
    emp = await create_user(role=UserRole.EMPLOYEE)
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    manager = await create_user(role=UserRole.MANAGER)

    # Anyone authenticated can list configs (4 seeded priorities)
    configs_res = await client.get("/api/v1/sla/configs", headers=auth_headers(emp))
    assert configs_res.status_code == 200
    assert len(configs_res.json()) == 4

    # Employee & Support Agent cannot modify SLA targets
    assert (
        await client.put(
            "/api/v1/sla/configs/high",
            json={"response_time_minutes": 30, "resolution_time_minutes": 240},
            headers=auth_headers(agent),
        )
    ).status_code == 403

    # Manager can update SLA target; invalid resolution < response rejected
    bad_sla = await client.put(
        "/api/v1/sla/configs/high",
        json={"response_time_minutes": 120, "resolution_time_minutes": 60},
        headers=auth_headers(manager),
    )
    assert bad_sla.status_code == 422

    updated_sla = await client.put(
        "/api/v1/sla/configs/high",
        json={"response_time_minutes": 30, "resolution_time_minutes": 240, "is_active": True},
        headers=auth_headers(manager),
    )
    assert updated_sla.status_code == 200
    assert updated_sla.json()["response_time_minutes"] == 30

    # Create an overdue ticket directly in DB to verify breach detection APIs
    past = datetime.now(UTC) - timedelta(hours=6)
    overdue_ticket = Ticket(
        ticket_number="TKT-BREACH01",
        title="Overdue production outage",
        description="Service unavailable and past SLA deadline.",
        category="it_support",
        priority=TicketPriority.CRITICAL,
        status=TicketStatus.OPEN,
        created_by_id=emp.id,
        first_response_due_at=past + timedelta(minutes=15),
        resolution_due_at=past + timedelta(hours=4),
        created_at=past,
        updated_at=past,
    )
    db_session.add(overdue_ticket)
    await db_session.commit()
    await db_session.refresh(overdue_ticket)

    # Create an on-track ticket via API
    fresh_res = await client.post(
        "/api/v1/tickets",
        json={
            "title": "New question",
            "description": "General inquiry within SLA window.",
            "category": "general",
            "priority": "low",
        },
        headers=auth_headers(emp),
    )
    assert fresh_res.status_code == 201

    ticket_sla_res = await client.get(
        f"/api/v1/tickets/{overdue_ticket.id}/sla",
        headers=auth_headers(emp),
    )
    assert ticket_sla_res.status_code == 200
    assert ticket_sla_res.json()["is_breached"] is True
    assert ticket_sla_res.json()["sla_status"] == "breached"

    # Employee cannot query org-wide breached tickets or SLA summary
    assert (
        await client.get("/api/v1/sla/breached", headers=auth_headers(emp))
    ).status_code == 403
    assert (
        await client.get("/api/v1/sla/summary", headers=auth_headers(emp))
    ).status_code == 403

    breached_res = await client.get("/api/v1/sla/breached", headers=auth_headers(agent))
    assert breached_res.status_code == 200
    assert breached_res.json()["total"] == 1
    assert breached_res.json()["items"][0]["ticket_id"] == str(overdue_ticket.id)

    summary_res = await client.get("/api/v1/sla/summary", headers=auth_headers(agent))
    assert summary_res.status_code == 200
    assert summary_res.json() == {
        "total_tickets": 2,
        "on_track": 1,
        "at_risk": 0,
        "breached": 1,
        "met": 0,
    }

    # Filter tickets by breached=true and breached=false
    only_breached = await client.get(
        "/api/v1/tickets?breached=true",
        headers=auth_headers(agent),
    )
    assert only_breached.json()["total"] == 1

    not_breached = await client.get(
        "/api/v1/tickets?breached=false",
        headers=auth_headers(agent),
    )
    assert not_breached.json()["total"] == 1
