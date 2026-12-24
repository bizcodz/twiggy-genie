from datetime import datetime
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
from .order_confirmation import OrderConfirmation


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4
    )

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("sessions.id"),
        index=True
    )

    context: Mapped[dict] = mapped_column(
        JSONB,
        default=dict
    )

    pending_confirmation_id: Mapped[UUID | None]

    last_turn_id: Mapped[int] = mapped_column(
        default=0
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["pending_confirmation_id", "session_id"],
            [
                "order_confirmations.id",
                "order_confirmations.session_id"
            ],
            name="fk_conversations_confirmation_session"
        ),

        UniqueConstraint(
            "pending_confirmation_id",
            name="uq_conversations_pending"
        ),

        CheckConstraint(
            "last_turn_id >= 0",
            name="ck_conversations_turn"
        ),

        CheckConstraint(
            "jsonb_typeof(context) = 'object'",
            name="ck_conversations_context"
        ),
    )

    @classmethod
    def start(cls, session_id: UUID, now: datetime):
        return cls(
            id=uuid4(),
            session_id=session_id,
            context={},
            last_turn_id=0,
            updated_at=now
        )

    def check_turn(self, turn_id: int) -> None:
        if turn_id != self.last_turn_id + 1:
            raise ValueError(
                "Duplicate or out-of-order turn"
            )

    def remember(
        self,
        turn_id: int,
        now: datetime,
        *,
        dish_ids: list[str],
        question: str | None = None,
        confirmation: OrderConfirmation | None = None,
    ) -> None:

        self.check_turn(turn_id)

        if confirmation is not None:

            if confirmation.session_id != self.session_id:
                raise ValueError(
                    "Preview belongs to another session"
                )

            if confirmation.state not in {
                "PENDING",
                "AWAITING_SECOND"
            }:
                raise ValueError(
                    "Preview is no longer pending"
                )

            if now >= confirmation.expires_at:
                raise ValueError("Preview expired")

            if question is not None:
                raise ValueError(
                    "Resolve the clarification before checkout"
                )

            question = (
                "confirm_again"
                if confirmation.state == "AWAITING_SECOND"
                else "confirm_order"
            )

        self.context = {
            "dish_ids": list(dish_ids),
            "pending_question": question,
        }

        self.pending_confirmation_id = (
            confirmation.id if confirmation else None
        )

        self.last_turn_id = turn_id
        self.updated_at = now