from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .auth import router as auth_router
from .cart_routes import router as cart_router
from .catalog_routes import router as catalog_router
from .database import check_database
from .order_routes import router as order_router
from .simulator import lifespan


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(catalog_router)
app.include_router(order_router)
app.include_router(cart_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": e["loc"],
                    "type": e["type"],
                    "msg": e["msg"]
                }
                for e in exc.errors()
            ]
        },
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def database_health():
    try:
        check_database()

    except (SQLAlchemyError, ValueError, OSError) as exc:
        raise HTTPException(
            503,
            "PostgreSQL unavailable. Check DATABASE_URL."
        ) from exc

    return {"database": "connected"}
