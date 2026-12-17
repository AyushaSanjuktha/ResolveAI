from uuid import uuid4

from httpx import AsyncClient

from app.models.enums import UserRole


async def test_ticket_crud_filtering_and_pagination(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    emp1 = await create_user(role=UserRole.EMPLOYEE, full_name="Employee One")
    emp2 = await create_user(role=UserRole.EMPLOYEE, full_name="Employee Two")
    agent = await create_user(role=UserRole.SUPPORT_AGENT, full_name="Support Agent")

    # Employee 1 creates two tickets, Employee 2 creates one
    t1 = await client.post(
        "/api/v1/tickets",
        json={
            "title": "VPN disconnects frequently",
            "description": "Corporate VPN drops every 15 minutes on Windows 11.",
            "category": "IT Support",
            "priority": "high",
        },
        headers=auth_headers(emp1),
    )
    assert t1.status_code == 201
    t1_data = t1.json()
    assert t1_data["ticket_number"].startswith("TKT-")
    assert t1_data["category"] == "it_support"
    assert t1_data["status"] == "open"
    assert t1_data["first_response_due_at"] is not None
    assert t1_data["resolution_due_at"] is not None

    t2 = await client.post(
        "/api/v1/tickets",
        json={
            "title": "Need payroll slip copy",
            "description": "Requesting PDF copy of last month payroll statement.",
            "category": "HR",
            "priority": "low",
        },
        headers=auth_headers(emp1),
    )
    assert t2.status_code == 201

    t3 = await client.post(
        "/api/v1/tickets",
        json={
            "title": "Badge access expired",
            "description": "Office building access card stopped working at main gate.",
            "category": "Facilities",
            "priority": "critical",
        },
        headers=auth_headers(emp2),
    )
    assert t3.status_code == 201
    t3_id = t3.json()["id"]

    # Employee 1 only sees own 2 tickets; cannot inspect Employee 2's ticket
    emp1_list = await client.get("/api/v1/tickets", headers=auth_headers(emp1))
    assert emp1_list.status_code == 200
    assert emp1_list.json()["total"] == 2

    forbidden_detail = await client.get(f"/api/v1/tickets/{t3_id}", headers=auth_headers(emp1))
    assert forbidden_detail.status_code == 403

    # Support agent sees all 3 tickets and can paginate & filter
    page1 = await client.get(
        "/api/v1/tickets?page=1&page_size=2",
        headers=auth_headers(agent),
    )
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert page1.json()["total_pages"] == 2
    assert len(page1.json()["items"]) == 2

    filter_priority = await client.get(
        "/api/v1/tickets?priority=critical",
        headers=auth_headers(agent),
    )
    assert filter_priority.json()["total"] == 1
    assert filter_priority.json()["items"][0]["id"] == t3_id

    filter_category = await client.get(
        "/api/v1/tickets?category=it_support&search=VPN",
        headers=auth_headers(agent),
    )
    assert filter_category.json()["total"] == 1
    assert filter_category.json()["items"][0]["id"] == t1_data["id"]

    # Update priority recalculates SLA deadlines
    old_res_due = t1_data["resolution_due_at"]
    updated = await client.patch(
        f"/api/v1/tickets/{t1_data['id']}",
        json={"priority": "critical", "title": "VPN disconnects every 5 minutes"},
        headers=auth_headers(emp1),
    )
    assert updated.status_code == 200
    assert updated.json()["priority"] == "critical"
    assert updated.json()["resolution_due_at"] != old_res_due


async def test_ticket_assignment_status_transitions_comments_and_history(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    emp = await create_user(role=UserRole.EMPLOYEE, full_name="Requester")
    agent = await create_user(role=UserRole.SUPPORT_AGENT, full_name="Agent Alpha")
    manager = await create_user(role=UserRole.MANAGER, full_name="Manager Beta")

    created = await client.post(
        "/api/v1/tickets",
        json={
            "title": "Laptop battery drains rapidly",
            "description": "Battery drops from 100% to 10% in 30 minutes.",
            "category": "it_support",
            "priority": "medium",
        },
        headers=auth_headers(emp),
    )
    ticket_id = created.json()["id"]

    # Employee cannot assign or change status
    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/assign",
            json={"assignee_id": str(agent.id)},
            headers=auth_headers(emp),
        )
    ).status_code == 403

    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": "in_progress"},
            headers=auth_headers(emp),
        )
    ).status_code == 403

    # Cannot assign ticket to an employee or non-existent user
    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/assign",
            json={"assignee_id": str(emp.id)},
            headers=auth_headers(manager),
        )
    ).status_code == 400

    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/assign",
            json={"assignee_id": str(uuid4())},
            headers=auth_headers(manager),
        )
    ).status_code == 404

    # Assign to agent and filter by assignee
    assigned = await client.patch(
        f"/api/v1/tickets/{ticket_id}/assign",
        json={"assignee_id": str(agent.id)},
        headers=auth_headers(manager),
    )
    assert assigned.status_code == 200
    assert assigned.json()["assignee_id"] == str(agent.id)

    assigned_list = await client.get(
        f"/api/v1/tickets?assignee_id={agent.id}",
        headers=auth_headers(agent),
    )
    assert assigned_list.json()["total"] == 1

    # Add public and internal comments
    emp_comment = await client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"body": "Please let me know if a replacement battery is available."},
        headers=auth_headers(emp),
    )
    assert emp_comment.status_code == 201

    # Employee cannot post internal comments
    assert (
        await client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            json={"body": "Secret note", "is_internal": True},
            headers=auth_headers(emp),
        )
    ).status_code == 403

    # Agent posts internal note and public reply (public reply sets first_responded_at)
    internal_note = await client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"body": "Checking hardware warranty status.", "is_internal": True},
        headers=auth_headers(agent),
    )
    assert internal_note.status_code == 201

    public_reply = await client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"body": "We have ordered a replacement battery.", "is_internal": False},
        headers=auth_headers(agent),
    )
    assert public_reply.status_code == 201

    # Employee sees only 2 public comments; agent sees all 3
    emp_comments = await client.get(
        f"/api/v1/tickets/{ticket_id}/comments",
        headers=auth_headers(emp),
    )
    assert len(emp_comments.json()) == 2

    agent_detail = await client.get(
        f"/api/v1/tickets/{ticket_id}",
        headers=auth_headers(agent),
    )
    assert len(agent_detail.json()["comments"]) == 3
    assert agent_detail.json()["first_responded_at"] is not None

    # Status transitions
    in_prog = await client.patch(
        f"/api/v1/tickets/{ticket_id}/status",
        json={"status": "in_progress", "reason": "Started diagnostics"},
        headers=auth_headers(agent),
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "in_progress"

    # Employee cannot edit ticket once it is no longer open
    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={"title": "Edited after start"},
            headers=auth_headers(emp),
        )
    ).status_code == 403

    # Same-status transition rejected
    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": "in_progress"},
            headers=auth_headers(agent),
        )
    ).status_code == 400

    resolved = await client.patch(
        f"/api/v1/tickets/{ticket_id}/status",
        json={"status": "resolved", "reason": "Battery replaced"},
        headers=auth_headers(agent),
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolved_at"] is not None

    closed = await client.patch(
        f"/api/v1/tickets/{ticket_id}/status",
        json={"status": "closed", "reason": "Confirmed with user"},
        headers=auth_headers(agent),
    )
    assert closed.status_code == 200
    assert closed.json()["closed_at"] is not None

    # Invalid transition from closed -> resolved
    assert (
        await client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": "resolved"},
            headers=auth_headers(agent),
        )
    ).status_code == 400

    # History contains 4 entries: creation -> in_progress -> resolved -> closed
    history_res = await client.get(
        f"/api/v1/tickets/{ticket_id}/history",
        headers=auth_headers(emp),
    )
    assert history_res.status_code == 200
    history = history_res.json()
    assert [item["to_status"] for item in history] == [
        "open",
        "in_progress",
        "resolved",
        "closed",
    ]


async def test_ticket_creator_and_assignee_email_validation(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    user = await create_user(
        email="manager.user@resolveai.com",
        role=UserRole.MANAGER,
        full_name="Valid TLD Manager",
    )

    res = await client.post(
        "/api/v1/tickets",
        json={
            "title": "Valid email test ticket",
            "description": "Testing ticket response serialization with valid email domain.",
            "category": "it_support",
            "priority": "medium",
        },
        headers=auth_headers(user),
    )
    assert res.status_code == 201
    data = res.json()
    assert data["creator"]["email"] == "manager.user@resolveai.com"
