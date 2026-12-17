from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Integer, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import TicketPriority

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class SLAConfiguration(Base, TimestampMixin):
    """Configurable SLA response and resolution targets by ticket priority."""

    __tablename__ = "sla_configurations"
    __table_args__ = (
        CheckConstraint("response_time_minutes > 0", name="response_time_positive"),
        CheckConstraint(
            "resolution_time_minutes >= response_time_minutes",
            name="resolution_gte_response",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    priority: Mapped[TicketPriority] = mapped_column(
        SAEnum(
            TicketPriority,
            name="ticket_priority",
            values_callable=lambda enum_cls: [e.value for e in enum_cls],
            native_enum=False,
            length=16,
        ),
        unique=True,
        index=True,
        nullable=False,
    )
    response_time_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution_time_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    tickets: Mapped[list["Ticket"]] = relationship(
        "Ticket",
        back_populates="sla_config",
    )
