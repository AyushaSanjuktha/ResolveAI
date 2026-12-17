from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import SLAStatus, TicketPriority


class SLAConfigurationUpsert(BaseModel):
    response_time_minutes: int = Field(..., ge=1, le=43200)
    resolution_time_minutes: int = Field(..., ge=1, le=129600)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_targets(self) -> "SLAConfigurationUpsert":
        if self.resolution_time_minutes < self.response_time_minutes:
            raise ValueError(
                "resolution_time_minutes must be greater than or equal to response_time_minutes."
            )
        return self


class SLAConfigurationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    priority: TicketPriority
    response_time_minutes: int
    resolution_time_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TicketSLARead(BaseModel):
    ticket_id: UUID
    priority: TicketPriority
    first_response_due_at: datetime | None
    resolution_due_at: datetime | None
    first_responded_at: datetime | None
    resolved_at: datetime | None
    is_response_breached: bool
    is_resolution_breached: bool
    is_breached: bool
    sla_status: SLAStatus
    response_remaining_seconds: int | None
    resolution_remaining_seconds: int | None


class SLASummaryRead(BaseModel):
    total_tickets: int
    on_track: int
    at_risk: int
    breached: int
    met: int
