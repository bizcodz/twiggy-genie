from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .restaurant import Restaurant


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(Text, primary_key=True)

    restaurant_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("restaurants.id"),
        index=True
    )

    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]

    spice_level: Mapped[int] = mapped_column(SmallInteger)

    allergens: Mapped[list[str]] = mapped_column(
        MutableList.as_mutable(ARRAY(Text))
    )

    price_paise: Mapped[int]
    prep_minutes: Mapped[int]

    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))

    restaurant: Mapped["Restaurant"] = relationship(
        back_populates="dishes"
    )


    __table_args__ = (
        CheckConstraint(
            "id ~ '^D[0-9]{4}$'",
            name="ck_dishes_id"
        ),

        CheckConstraint(
            "btrim(name) <> ''",
            name="ck_dishes_name"
        ),

        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')",
            name="ck_dishes_veg_type"
        ),

        CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'",
            name="ck_dishes_jain"
        ),

        CheckConstraint(
            "spice_level BETWEEN 0 AND 5",
            name="ck_dishes_spice"
        ),

        CheckConstraint(
            "array_position(allergens, NULL) IS NULL",
            name="ck_dishes_allergens"
        ),

        CheckConstraint(
            "veg_type <> 'egg' OR 'egg' = ANY(allergens)",
            name="ck_dishes_egg"
        ),

        CheckConstraint(
            "price_paise > 0",
            name="ck_dishes_price"
        ),

        CheckConstraint(
            "prep_minutes > 0",
            name="ck_dishes_prep"
        ),

        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_dishes_rating"
        ),
    )