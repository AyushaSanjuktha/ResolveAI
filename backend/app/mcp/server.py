"""FastMCP server exposing ResolveAI's read-only knowledge tools.

The server reuses the same service layer as the REST API. MCP has no built-in
authentication, so each tool requires the caller to identify itself: requests
carry ``actor_id``, and the tool layer resolves it to an active user and
enforces role-based access control exactly as the HTTP endpoints do.

Run with::

    uv run python -m app.mcp.server
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.ai.approvals import ApprovalRequiredException
from app.core.config import get_settings
from app.core.exceptions import ForbiddenException, NotFoundException
from app.db.session import get_session_factory
from app.mcp.tools import TOOL_SPECS, describe_tools
from app.models.user import User

logger = logging.getLogger("resolveai.mcp.server")

MAX_ARGUMENT_CHARS = 2000


def _text_result(payload: dict[str, Any]) -> dict[str, Any]:
    """MCP tools return text content blocks."""
    import json

    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, indent=2, default=str),
            }
        ],
        "structuredContent": payload,
    }


def _error_result(message: str, code: str = "tool_error") -> dict[str, Any]:
    return {
        "isError": True,
        "content": [{"type": "text", "text": message}],
        "structuredContent": {"error": {"code": code, "message": message}},
    }


async def _resolve_actor(actor_id: str) -> tuple[User, Any]:
    """Resolve an actor ID to an active user and open a database session."""
    try:
        parsed = UUID(actor_id)
    except ValueError as exc:
        raise ValueError(f"actor_id is not a valid UUID: {actor_id}") from exc

    factory = get_session_factory()
    session = factory()
    user = await session.get(User, parsed)
    if user is None:
        await session.close()
        raise ForbiddenException("Unknown actor_id.")
    if not user.is_active:
        await session.close()
        raise ForbiddenException("Actor account is inactive.")
    return user, session


def build_server():
    """Construct the FastMCP server with the registered read-only tools."""
    from mcp.server.fastmcp import FastMCP

    settings = get_settings()
    server = FastMCP(
        name=settings.MCP_SERVER_NAME,
        instructions=(
            "ResolveAI knowledge tools. All tools are read-only. Provide actor_id "
            "(a ResolveAI user UUID) so role-based permissions can be enforced."
        ),
    )

    for spec in TOOL_SPECS:
        _register(server, spec)

    @server.tool(name="list_tools", description="List available tools and their permissions.")
    async def list_tools() -> dict[str, Any]:
        """Discovery helper so clients can inspect roles and schemas."""
        return _text_result({"tools": describe_tools()})

    return server


def _register(server, spec) -> None:
    """Register one tool spec on the FastMCP server."""

    async def handler(**arguments: Any) -> dict[str, Any]:
        from app.mcp.tools import execute_tool

        actor_id = str(arguments.pop("actor_id", ""))
        if not actor_id:
            return _error_result("actor_id is required for every tool call.", "unauthorized")

        try:
            actor, session = await _resolve_actor(actor_id)
        except (ValueError, ForbiddenException) as exc:
            return _error_result(str(exc), "forbidden")

        try:
            payload = await execute_tool(
                spec.name,
                arguments,
                db=session,
                actor=actor,
            )
            return _text_result(payload)
        except ApprovalRequiredException as exc:
            return _error_result(str(exc.message), "approval_required")
        except ForbiddenException as exc:
            return _error_result(str(exc.message), "forbidden")
        except NotFoundException as exc:
            return _error_result(str(exc.message), "not_found")
        except ValueError as exc:
            return _error_result(str(exc), "invalid_arguments")
        except Exception as exc:  # noqa: BLE001 - report, never crash the server
            logger.exception("MCP tool %s failed", spec.name)
            return _error_result(f"Tool execution failed: {exc}", "internal_error")
        finally:
            await session.close()

    handler.__name__ = spec.name
    handler.__doc__ = spec.description
    server.tool(name=spec.name, description=spec.description)(handler)


def main() -> None:
    """Entry point for ``python -m app.mcp.server``."""
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    if not settings.MCP_ENABLED:
        raise SystemExit("MCP_ENABLED is false; set it to true to run the MCP server.")

    server = build_server()
    logger.info("Starting MCP server '%s' over stdio", settings.MCP_SERVER_NAME)
    server.run()


if __name__ == "__main__":
    main()