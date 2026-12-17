"""Read-only MCP tool implementations over existing application services.

Tools delegate to the same service functions the REST API uses, so MCP
clients and HTTP clients observe identical behaviour and permissions.

Every tool declaration is validated by :func:`register_tool` at import time.
A tool that mutates data must set ``requires_approval=True``; registering a
mutating tool without an approval requirement is a configuration error, so
the read-only guarantee holds by construction.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.ai.approvals import ApprovalRequiredException, ToolSpec, assert_approved, register_tool
from app.core.exceptions import ForbiddenException
from app.models.enums import UserRole

logger = logging.getLogger("resolveai.mcp.tools")

STAFF_ROLES = (UserRole.ADMIN.value, UserRole.MANAGER.value, UserRole.SUPPORT_AGENT.value)
ALL_ROLES = tuple(role.value for role in UserRole)


async def search_knowledge_base(
    *,
    db,
    actor,
    query: str,
    top_k: int = 5,
    category: str | None = None,
) -> dict[str, Any]:
    """Search the knowledge base with the hybrid RAG pipeline."""
    from app.ai.schemas import ChatRequest
    from app.rag.service import search_knowledge

    cleaned = query.strip()
    if not cleaned:
        raise ValueError("query must not be empty.")
    if not 1 <= top_k <= 10:
        raise ValueError("top_k must be between 1 and 10.")

    request = ChatRequest(
        question=cleaned,
        category=category,
        top_k=top_k,
        use_reranker=True,
    )
    response = await search_knowledge(db, request.question, actor, top_k=top_k, category=category)
    return {
        "query": cleaned,
        "total_hits": response.total_hits,
        "retrieval_mode": response.retrieval_mode,
        "results": [result.model_dump(mode="json") for result in response.results],
    }


async def get_document_details(*, db, actor, document_id: str) -> dict[str, Any]:
    """Fetch document metadata and chunk count by identifier."""
    from app.rag.service import get_document

    try:
        parsed = UUID(document_id)
    except ValueError as exc:
        raise ValueError(f"document_id is not a valid UUID: {document_id}") from exc

    document = await get_document(db, parsed, actor)
    return document.model_dump(mode="json")


async def search_historical_tickets(
    *,
    db,
    actor,
    query: str,
    top_k: int = 10,
    status_filter: str | None = None,
) -> dict[str, Any]:
    """Search tickets by keyword, returning only fields that exist.

    Ticket rows are returned with their stored title, description, category,
    priority, and status. No resolution or other absent field is inferred.
    """
    from sqlalchemy import func, or_, select

    from app.models.ticket import Ticket

    cleaned = query.strip()
    if not cleaned:
        raise ValueError("query must not be empty.")
    if not 1 <= top_k <= 50:
        raise ValueError("top_k must be between 1 and 50.")

    # Employees may only see their own tickets, matching REST behaviour.
    statement = select(Ticket)
    if actor.role == UserRole.EMPLOYEE:
        statement = statement.where(Ticket.created_by_id == actor.id)

    pattern = f"%{cleaned}%"
    statement = statement.where(
        or_(
            Ticket.title.ilike(pattern),
            Ticket.description.ilike(pattern),
            Ticket.ticket_number.ilike(pattern),
            Ticket.category.ilike(pattern),
        )
    )

    total = await db.scalar(
        select(func.count()).select_from(statement.subquery())
    ) or 0
    tickets = list((await db.scalars(statement.limit(top_k))).all())

    return {
        "query": cleaned,
        "total_matches": total,
        "tickets": [
            {
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "title": ticket.title,
                "description": ticket.description,
                "category": ticket.category,
                "priority": ticket.priority.value,
                "status": ticket.status.value,
                "created_at": ticket.created_at.isoformat(),
                "assignee_id": str(ticket.assignee_id) if ticket.assignee_id else None,
            }
            for ticket in tickets
        ],
    }


async def get_ticket_details(*, db, actor, ticket_id: str) -> dict[str, Any]:
    """Fetch a single ticket with comments and audit history.

    Only fields stored on the ticket are returned; an absent resolution is
    reported as absent rather than inferred.
    """
    from app.services.ticket_service import get_ticket_detail, to_ticket_detail_read

    try:
        parsed = UUID(ticket_id)
    except ValueError as exc:
        raise ValueError(f"ticket_id is not a valid UUID: {ticket_id}") from exc

    ticket = await get_ticket_detail(db, parsed, actor)
    detail = to_ticket_detail_read(ticket, viewer=actor).model_dump(mode="json")

    comments = [
        {
            "comment_id": str(comment.id),
            "author": comment.author.full_name,
            "body": comment.body,
            "is_internal": comment.is_internal,
            "created_at": comment.created_at.isoformat(),
        }
        for comment in ticket.comments
        if not comment.is_internal
        or actor.role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT)
    ]
    history = [
        {
            "from_status": entry.from_status.value if entry.from_status else None,
            "to_status": entry.to_status.value,
            "reason": entry.reason,
            "changed_by": entry.changed_by.full_name,
            "created_at": entry.created_at.isoformat(),
        }
        for entry in ticket.status_history
    ]

    detail["comments"] = comments
    detail["status_history"] = history
    detail["resolution_note"] = (
        "No stored resolution is recorded for this ticket."
        if ticket.status.value not in {"resolved", "closed"}
        else "This ticket is marked resolved or closed; see status history for transitions."
    )
    return detail


TOOL_SPECS: list[ToolSpec] = [
    register_tool(
        ToolSpec(
            name="search_knowledge_base",
            description=(
                "Search the knowledge base for relevant document passages using "
                "hybrid BM25 + dense retrieval with reranking. Returns ranked "
                "chunks with source metadata and relevance scores."
            ),
            required_roles=ALL_ROLES,
            mutating=False,
            schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 500},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                    "category": {"type": "string", "maxLength": 64},
                },
                "required": ["query"],
            },
        )
    ),
    register_tool(
        ToolSpec(
            name="get_document_details",
            description="Fetch metadata for an ingested document by its UUID, "
            "including ingestion status and chunk count.",
            required_roles=ALL_ROLES,
            mutating=False,
            schema={
                "type": "object",
                "properties": {"document_id": {"type": "string", "format": "uuid"}},
                "required": ["document_id"],
            },
        )
    ),
    register_tool(
        ToolSpec(
            name="search_historical_tickets",
            description=(
                "Search support tickets by keyword across title, description, "
                "number, and category. Returns only fields stored on the ticket; "
                "resolutions or other absent data are never inferred."
            ),
            required_roles=ALL_ROLES,
            mutating=False,
            schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 500},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                    "status_filter": {"type": "string", "maxLength": 32},
                },
                "required": ["query"],
            },
        )
    ),
    register_tool(
        ToolSpec(
            name="get_ticket_details",
            description=(
                "Fetch a single ticket with its status, priority, comments, and "
                "audit history. Employees may only access their own tickets."
            ),
            required_roles=ALL_ROLES,
            mutating=False,
            schema={
                "type": "object",
                "properties": {"ticket_id": {"type": "string", "format": "uuid"}},
                "required": ["ticket_id"],
            },
        )
    ),
]

_HANDLERS = {
    "search_knowledge_base": search_knowledge_base,
    "get_document_details": get_document_details,
    "search_historical_tickets": search_historical_tickets,
    "get_ticket_details": get_ticket_details,
}


def describe_tools() -> list[dict[str, Any]]:
    """Return tool metadata for discovery endpoints and documentation."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.schema,
            "required_roles": list(spec.required_roles),
            "read_only": not spec.mutating,
            "requires_approval": spec.requires_approval,
        }
        for spec in TOOL_SPECS
    ]


def get_spec(name: str) -> ToolSpec | None:
    """Return the specification for a tool name, or ``None``."""
    for spec in TOOL_SPECS:
        if spec.name == name:
            return spec
    return None


async def execute_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    db,
    actor,
) -> dict[str, Any]:
    """Validate arguments and permissions, then invoke a read-only tool.

    Raises :class:`ApprovalRequiredException` for any mutating action that has
    not been approved by a human, and :class:`PermissionError` when the actor
    lacks the required role.
    """
    spec = get_spec(name)
    if spec is None:
        raise KeyError(f"Unknown tool: {name}")

    if actor.role.value not in spec.required_roles:
        raise ForbiddenException(f"Role '{actor.role.value}' may not invoke '{name}'.")

    if spec.mutating:
        # Defence in depth: registration already rejects unapproved mutating
        # tools, so this branch also blocks any tool added later by mistake.
        assert_approved(name, arguments.get("approval_id"))
        raise ApprovalRequiredException(name)

    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object.")

    handler = _HANDLERS.get(name)
    if handler is None:  # pragma: no cover - guarded by TOOL_SPECS parity
        raise NotImplementedError(f"Tool '{name}' has no handler.")

    return await handler(db=db, actor=actor, **arguments)