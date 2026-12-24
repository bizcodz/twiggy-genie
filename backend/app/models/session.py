from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base



class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"),
        index=True
    )

    token_hash: Mapped[bytes] = mapped_column(
        LargeBinary
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


    __table_args__ = (
        UniqueConstraint(
            "token_hash",
            name="uq_sessions_token_hash"
        ),

        UniqueConstraint(
            "id",
            "user_id",
            name="uq_sessions_id_user"
        ),

        CheckConstraint(
            "octet_length(token_hash) = 32",
            name="ck_sessions_hash_size"
        ),
    )

    def is_active(self, now: datetime) -> bool:
        return self.revoked_at is None and now < self.expires_at