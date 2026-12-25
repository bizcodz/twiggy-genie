from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_engine
from .models import User, UserSession
from .security import token_digest


def get_db():
    with Session(get_engine()) as db:
        yield db


DB = Annotated[Session, Depends(get_db)]

bearer = HTTPBearer(auto_error=False)


def resolve_session(db: Session, token: str):
    stmt = (
        select(User, UserSession)
        .join(
            UserSession,
            UserSession.user_id == User.id
        )
        .where(
            UserSession.token_hash == token_digest(token)
        )
    )

    pair = db.execute(stmt).one_or_none()

    if pair is None or not pair[1].is_active(
        datetime.now(UTC)
    ):
        return None

    return pair[0], pair[1]


def current_identity(
    db: DB,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer)
    ],
):
    pair = (
        resolve_session(db, credentials.credentials)
        if credentials
        else None
    )

    if pair is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return pair


Current = Annotated[
    tuple[User, UserSession],
    Depends(current_identity)
]