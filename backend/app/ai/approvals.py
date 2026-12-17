"""Approval gate for ticket-changing actions.

The AI and MCP layers are read-only by construction. Any future action that
mutates a ticket must be registered here with ``requires_approval=True`` and
supplied with a human-approved :class:`~app.models.conversation.ApprovalRequest`
identifier. Without one, execution is refused.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.core.exceptions import ForbiddenException

logger = logging.getLogger("resolveai.ai.approvals")


class ApprovalRequiredException(ForbiddenException):
    """Raised when a mutating action is attempted without human approval."""

    def __init__(self, action: str) -> None:
        super().__init__(
            message=(
                f"Action '{action}' changes ticket data and requires explicit human "
                "approval. Create an approval request and retry with its ID."
            ),
            details={"action": action, "approval_required": True},
        )


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Declarative metadata for one MCP tool."""

    name: str
    description: str
    required_roles: tuple[str, ...]
    mutating: bool = False
    requires_approval: bool = False
    schema: dict[str, Any] | None = None


def register_tool(spec: ToolSpec) -> ToolSpec:
    """Validate a tool declaration before it can be registered.

    Guarantees the safety invariant at registration time: a mutating tool that
    does not require approval is a configuration error, not a runtime decision.
    """
    if spec.mutating and not spec.requires_approval:
        raise ValueError(
            f"Tool '{spec.name}' mutates data and must set requires_approval=True. "
            "Read-only and approved-mutation tools are the only supported kinds."
        )
    return spec


def assert_approved(action: str, approval_id: UUID | None) -> UUID:
    """Require an approval id for a mutating action."""
    if approval_id is None:
        raise ApprovalRequiredException(action)
    return approval_id


def can_execute(spec: ToolSpec, actor_role: str) -> bool:
    """Report whether a role may invoke a tool at all."""
    return actor_role in spec.required_roles