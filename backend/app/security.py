from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.models import UserSession


hasher = PasswordHasher()

SESSION_TTL = timedelta(hours=24)


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(
    password: str,
    stored_hash: str | None
) -> bool:
    if not stored_hash:
        return False

    try:
        return hasher.verify(stored_hash, password)

    except (VerificationError, InvalidHashError):
        return False


def token_digest(token: str) -> bytes:
    return sha256(token.encode("utf-8")).digest()


def new_session(
    user_id: UUID,
    now: datetime
) -> tuple[str, UserSession]:

    if now.utcoffset() is None:
        raise ValueError("Use a timezone-aware timestamp")

    token = token_urlsafe(32)

    session = UserSession(
        user_id=user_id,
        token_hash=token_digest(token),
        expires_at=now + SESSION_TTL,
    )

    return token, session