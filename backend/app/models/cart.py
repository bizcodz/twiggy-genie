from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
    text
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .cart_item import CartItem
from .dish import Dish



class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id")
    )

    version: Mapped[int] = mapped_column(
        server_default="1"
    )

    constraints: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb")
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart",
        cascade="all, delete-orphan"
    )



    __table_args__ = (
        UniqueConstraint(
            "user_id",
            name="uq_carts_user"
        ),

        UniqueConstraint(
            "id",
            "user_id",
            name="uq_carts_id_user"
        ),

        CheckConstraint(
            "version >= 1",
            name="ck_carts_version"
        ),

        CheckConstraint(
            "jsonb_typeof(constraints) = 'object'",
            name="ck_carts_constraints"
        ),
    )

    __mapper_args__ = {
        "version_id_col": version,
        "version_id_generator": False
    }


    def change_quantity(
        self,
        dish: Dish,
        quantity: int,
        *,
        mode: str
    ) -> bool:

        if mode not in ("set", "add"):
            raise ValueError("Unknown quantity operation")

        if type(quantity) is not int or quantity < 0:
            raise ValueError("Quantity must be a nonnegative integer")

        if mode == "add" and quantity == 0:
            raise ValueError("Add at least one item")

        item = next(
            (i for i in self.items if i.dish_id == dish.id),
            None
        )

        old = item.quantity if item else 0

        new = old + quantity if mode == "add" else quantity

        if new == old:
            return False

        if item is None:
            if self.items and self.items[0].dish.restaurant_id != dish.restaurant_id:
                raise ValueError("Choose dishes from one restaurant")

            self.items.append(
                CartItem(
                    dish_id=dish.id,
                    dish=dish,
                    quantity=new
                )
            )

        elif new == 0:
            self.items.remove(item)

        else:
            item.quantity = new

        self.version = (self.version or 1) + 1

        return True