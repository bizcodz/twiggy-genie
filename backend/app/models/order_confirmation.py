from copy import deepcopy
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


PREVIEW_TTL = timedelta(minutes=5)
EXTRA_APPROVAL_PAISE = 200_000


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id: Mapped[UUID] = mapped_column(primary_key=True)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id")
    )

    cart_id: Mapped[UUID]
    session_id: Mapped[UUID]

    cart_version: Mapped[int]
    profile_version: Mapped[int]

    quote: Mapped[dict] = mapped_column(JSONB)

    total_paise: Mapped[int]

    state: Mapped[str]

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    second_challenge_id: Mapped[UUID | None]

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "user_id"],
            ["carts.id", "carts.user_id"],
            name="fk_confirmation_cart_owner",
        ),

        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["sessions.id", "sessions.user_id"],
            name="fk_confirmation_session_owner",
        ),

        UniqueConstraint(
            "id",
            "user_id",
            name="uq_confirmation_owner",
        ),

        UniqueConstraint(
            "id",
            "session_id",
            name="uq_confirmation_session",
        ),

        CheckConstraint(
            "cart_version >= 1 AND profile_version >= 1",
            name="ck_confirmation_versions",
        ),

        CheckConstraint(
            "total_paise > 0 AND quote @> jsonb_build_object('total_paise', total_paise)",
            name="ck_confirmation_total",
        ),

        CheckConstraint(
            "state IN ('PENDING', 'AWAITING_SECOND', 'CONSUMED', 'INVALIDATED')",
            name="ck_confirmation_state",
        ),

        CheckConstraint(
            "(state = 'CONSUMED') = (consumed_at IS NOT NULL)",
            name="ck_confirmation_consumed",
        ),

        CheckConstraint(
            "(state = 'AWAITING_SECOND') = (second_challenge_id IS NOT NULL) "
            f"AND (state <> 'AWAITING_SECOND' OR total_paise > {EXTRA_APPROVAL_PAISE})",
            name="ck_confirmation_challenge",
        ),
    )


    @classmethod
    def from_preview(cls, user, cart, session, quote, now):
        if not (
            user.id == cart.user_id == session.user_id
            and session.is_active(now)
        ):
            raise ValueError("Invalid session or cart owner")

        total = quote["total_paise"]

        if (
            not quote["items"]
            or type(total) is not int
            or not 0 < total <= user.budget_paise
        ):
            raise ValueError("Invalid total or over budget")

        return cls(
            id=uuid4(),
            user_id=user.id,
            cart_id=cart.id,
            session_id=session.id,
            cart_version=cart.version,
            profile_version=user.profile_version,
            quote=deepcopy(quote),
            total_paise=total,
            state="PENDING",
            expires_at=now + PREVIEW_TTL,
        )

    def approve(
        self,
        user,
        cart,
        session,
        current_quote,
        now,
        *,
        challenge_id=None
    ) -> bool:

        if not (
            self.user_id == user.id == cart.user_id == session.user_id
        ):
            raise ValueError("Wrong owner")

        if self.session_id != session.id or not session.is_active(now):
            raise ValueError("Invalid session")

        if self.state not in ("PENDING", "AWAITING_SECOND"):
            raise ValueError("Confirmation unavailable")

        if now >= self.expires_at:
            raise ValueError("Confirmation expired")

        if self.cart_id != cart.id or self.cart_version != cart.version:
            raise ValueError("Cart changed")

        if self.profile_version != user.profile_version:
            raise ValueError("Profile changed")

        if self.quote != current_quote or self.total_paise > user.budget_paise:
            raise ValueError("Quote or budget changed")

        if self.state == "PENDING":
            if challenge_id is not None:
                raise ValueError("Unexpected challenge")

            if self.total_paise > EXTRA_APPROVAL_PAISE:
                self.second_challenge_id = uuid4()
                self.state = "AWAITING_SECOND"
                return False

        elif challenge_id is None or challenge_id != self.second_challenge_id:
            raise ValueError("Second approval required")

        self.state = "CONSUMED"
        self.consumed_at = now
        self.second_challenge_id = None

        return True