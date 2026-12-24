from datetime import time
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Numeric, SmallInteger, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
if TYPE_CHECKING:
    from .dish import Dish




class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str] = mapped_column(Text)

    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))

    opens_at: Mapped[time] = mapped_column(Time)
    closes_at: Mapped[time] = mapped_column(Time)
    is_open: Mapped[bool]
    price_band: Mapped[int] = mapped_column(SmallInteger)

    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant"
    )


    __table_args__ = (
        CheckConstraint(
            "id ~ '^R[0-9]{3}$'",
            name="ck_restaurants_id"
        ),

        CheckConstraint(
            "btrim(name) <> ''",
            name="ck_restaurants_name"
        ),

        CheckConstraint(
            "btrim(city) <> ''",
            name="ck_restaurants_city"
        ),

        CheckConstraint(
            "btrim(cuisine) <> ''",
            name="ck_restaurants_cuisine"
        ),

        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_restaurants_lat"
        ),

        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_restaurants_lng"
        ),

        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_restaurants_rating"
        ),

        CheckConstraint(
            "opens_at <> closes_at",
            name="ck_restaurants_hours"
        ),

        CheckConstraint(
            "price_band BETWEEN 1 AND 4",
            name="ck_restaurants_price_band"
        ),
    )