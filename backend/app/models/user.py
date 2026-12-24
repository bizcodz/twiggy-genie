from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Numeric, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str]
    email: Mapped[str | None]
    password_hash: Mapped[str | None]

    city: Mapped[str]
    address: Mapped[str | None]
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))

    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(
        MutableList.as_mutable(ARRAY(Text))
    )
    budget_paise: Mapped[int]
    profile_version: Mapped[int] = mapped_column(server_default="1")

    __mapper_args__ = {"version_id_col": profile_version}        


    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),

        CheckConstraint(
            "(kind = 'registered' AND email IS NOT NULL AND password_hash IS NOT NULL "
            "AND email = lower(btrim(email)) AND email <> '' AND btrim(password_hash) <> '') "
            "OR (kind = 'eval' AND email IS NULL AND password_hash IS NULL)",
            name="ck_users_identity",
        ),

        CheckConstraint(
            "btrim(city) <> ''",
            name="ck_users_city",
        ),

        CheckConstraint(
            "(lat IS NULL AND lng IS NULL) OR "
            "(lat IS NOT NULL AND lng IS NOT NULL "
            "AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180)",
            name="ck_users_location",
        ),

        CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="ck_users_diet",
        ),

        CheckConstraint(
            "array_position(allergens, NULL) IS NULL",
            name="ck_users_allergens",
        ),

        CheckConstraint(
            "budget_paise >= 0",
            name="ck_users_budget",
        ),

        CheckConstraint(
            "profile_version >= 1",
            name="ck_users_version",
        ),
    )