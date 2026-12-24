from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .dish import Dish

if TYPE_CHECKING:
    from .cart import Cart


class CartItem(Base):
    __tablename__ = "cart_items"

    cart_id: Mapped[UUID] = mapped_column(
        ForeignKey("carts.id"),
        primary_key=True
    )

    dish_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("dishes.id"),
        primary_key=True
    )

    quantity: Mapped[int]

    cart: Mapped["Cart"] = relationship(
        back_populates="items"
    )

    dish: Mapped[Dish] = relationship()

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_cart_items_quantity"
        ),
    )