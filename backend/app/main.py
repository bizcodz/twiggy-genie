from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from .auth import router as auth_router
from .cart_routes import router as cart_router
from .catalog_routes import router as catalog_router
from .database import check_database
from .genie.routes import router as genie_router
from .order_routes import router as order_router
from .mcp_server import MCPEndpoint, lifespan
from .web import WEB, router as web_router


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.router.routes.append(Route("/mcp", MCPEndpoint(), methods=["GET", "POST", "DELETE"]))

app.include_router(auth_router)
app.include_router(catalog_router)
app.include_router(order_router)
app.include_router(cart_router)
app.include_router(genie_router)
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=WEB), name="static")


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
