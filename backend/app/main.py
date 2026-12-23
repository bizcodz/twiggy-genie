from fastapi import FastAPI, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from .database import check_database

app = FastAPI(title="Twiggy Genie")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def database_health():
    try:
        check_database()
    except (SQLAlchemyError, ValueError, OSError) as exc:
        raise HTTPException(503, "PostgreSQL unavailable. Check DATABASE_URL.") from exc
    return {"database": "connected"}
