from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class OrderItem(Base):
    __tablename__ = "order_items"

    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.id"),
        primary_key=True
    )

    dish_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("dishes.id"),
        primary_key=True
    )

    dish_name: Mapped[str]

    unit_price_paise: Mapped[int]

    quantity: Mapped[int]

    __table_args__ = (
        CheckConstraint(
            "btrim(dish_name) <> ''",
            name="ck_order_items_name"
        ),

        CheckConstraint(
            "unit_price_paise > 0",
            name="ck_order_items_price"
        ),

        CheckConstraint(
            "quantity > 0",
            name="ck_order_items_quantity"
        ),
    )

    @property
    def subtotal_paise(self) -> int:
        return self.unit_price_paise * self.quantity