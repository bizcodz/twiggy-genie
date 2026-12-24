from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


TRANSITIONS = {
    "PLACED": {"ACCEPTED", "CANCELLED"},
    "ACCEPTED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"OUT_FOR_DELIVERY"},
    "OUT_FOR_DELIVERY": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


STATUS_CHECK = (
    "status IN ('PLACED', 'ACCEPTED', 'PREPARING', "
    "'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')"
)


class OrderStatusEvent(Base):
    __tablename__ = "order_status_events"

    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.id"),
        primary_key=True
    )

    sequence: Mapped[int] = mapped_column(
        primary_key=True
    )

    status: Mapped[str]

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    __table_args__ = (
        CheckConstraint(
            "sequence > 0",
            name="ck_events_sequence"
        ),

        CheckConstraint(
            STATUS_CHECK,
            name="ck_events_status"
        ),
    )