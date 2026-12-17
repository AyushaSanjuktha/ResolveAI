from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import TicketPriority, TicketStatus
from app.schemas.auth import UserSummary
from app.schemas.sla import TicketSLARead


class TicketCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5, max_length=10000)
    category: str = Field(..., min_length=2, max_length=64)
    priority: TicketPriority = TicketPriority.MEDIUM

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: str) -> str:
        cleaned = value.strip().lower().replace(" ", "_")
        if len(cleaned) < 2:
            raise ValueError("Category must be at least 2 characters long.")
        return cleaned


class TicketUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, min_length=5, max_length=10000)
    category: str | None = Field(default=None, min_length=2, max_length=64)
    priority: TicketPriority | None = None

    @field_validator("title", "description")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("category")
    @classmethod
    def normalize_optional_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower().replace(" ", "_")
        if len(cleaned) < 2:
            raise ValueError("Category must be at least 2 characters long.")
        return cleaned


class TicketAssignRequest(BaseModel):
    assignee_id: UUID | None = None


class TicketStatusUpdate(BaseModel):
    status: TicketStatus
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TicketCommentCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=5000)
    is_internal: bool = False

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment body cannot be empty.")
        return cleaned


class TicketCommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    author: UserSummary
    body: str
    is_internal: bool
    created_at: datetime
    updated_at: datetime


class TicketStatusHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    changed_by: UserSummary
    from_status: TicketStatus | None
    to_status: TicketStatus
    reason: str | None
    created_at: datetime


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_number: str
    title: str
    description: str
    category: str
    priority: TicketPriority
    status: TicketStatus
    created_by_id: UUID
    assignee_id: UUID | None
    creator: UserSummary
    assignee: UserSummary | None
    first_response_due_at: datetime | None
    resolution_due_at: datetime | None
    first_responded_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    rag_context_used: bool
    sla: TicketSLARead
    created_at: datetime
    updated_at: datetime


class TicketDetailRead(TicketRead):
    comments: list[TicketCommentRead] = Field(default_factory=list)
    status_history: list[TicketStatusHistoryRead] = Field(default_factory=list)
