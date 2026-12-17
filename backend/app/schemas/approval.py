"""Schemas for human approval of ticket-changing actions."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    action: str
    resource_type: str
    resource_id: UUID
    payload_json: str
    reason: str
    status: str
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime
    requested_by: dict[str, Any] | None = None
    reviewed_by: dict[str, Any] | None = None


class ApprovalDecision(BaseModel):
    """A reviewer's decision on a pending approval request."""

    approve: bool
    decision_note: str | None = Field(default=None, max_length=500)

    @field_validator("decision_note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None