from copy import deepcopy
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .order_item import OrderItem
from .order_status_event import (
    OrderStatusEvent,
    STATUS_CHECK,
    TRANSITIONS,
)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[UUID] = mapped_column(primary_key=True)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id")
    )

    restaurant_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("restaurants.id")
    )

    confirmation_id: Mapped[UUID]

    status: Mapped[str] = mapped_column()

    total_paise: Mapped[int]

    address_snapshot: Mapped[dict] = mapped_column(JSONB)

    eta_minutes: Mapped[int]

    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    items: Mapped[list[OrderItem]] = relationship()

    events: Mapped[list[OrderStatusEvent]] = relationship(
        order_by=OrderStatusEvent.sequence
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            [
                "order_confirmations.id",
                "order_confirmations.user_id"
            ],
            name="fk_orders_confirmation_owner"
        ),

        UniqueConstraint(
            "confirmation_id",
            name="uq_orders_confirmation"
        ),

        CheckConstraint(
            STATUS_CHECK,
            name="ck_orders_status"
        ),

        CheckConstraint(
            "total_paise > 0",
            name="ck_orders_total"
        ),

        CheckConstraint(
            "eta_minutes > 0",
            name="ck_orders_eta"
        ),

        CheckConstraint(
            "updated_at >= placed_at",
            name="ck_orders_time"
        ),

        Index(
            "ix_orders_user_placed",
            "user_id",
            "placed_at"
        ),
    )

    __mapper_args__ = {
        "version_id_col": status,
        "version_id_generator": False
    }


    @classmethod
    def from_confirmation(cls, confirmation):
        when = confirmation.consumed_at

        if confirmation.state != "CONSUMED" or when is None:
            raise ValueError("Final approval required")

        q = confirmation.quote

        items = [
            OrderItem(
                dish_id=row["dish_id"],
                dish_name=row["name"],
                unit_price_paise=row["unit_price_paise"],
                quantity=row["quantity"]
            )
            for row in q["items"]
        ]

        if not items or len({i.dish_id for i in items}) != len(items):
            raise ValueError("Empty order or duplicate dish")

        total = sum(i.subtotal_paise for i in items)

        if total != q["total_paise"] or total != confirmation.total_paise:
            raise ValueError("Receipt total mismatch")

        return cls(
            id=uuid4(),
            user_id=confirmation.user_id,
            restaurant_id=q["restaurant_id"],
            confirmation_id=confirmation.id,
            status="PLACED",
            total_paise=total,
            address_snapshot=deepcopy(q["address"]),
            eta_minutes=q["eta_minutes"],
            placed_at=when,
            updated_at=when,
            items=items,
            events=[
                OrderStatusEvent(
                    sequence=1,
                    status="PLACED",
                    occurred_at=when
                )
            ]
        )

    def transition_to(self, target: str, now: datetime) -> None:
        if target not in TRANSITIONS[self.status]:
            raise ValueError(
                f"Invalid transition {self.status} -> {target}"
            )

        if now < self.updated_at:
            raise ValueError("Event time moved backwards")

        event = OrderStatusEvent(
            sequence=self.events[-1].sequence + 1,
            status=target,
            occurred_at=now
        )

        self.events.append(event)

        self.status = target
        self.updated_at = now