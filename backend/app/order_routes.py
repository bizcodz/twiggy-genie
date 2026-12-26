import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from .models import Order
from .simulator import STEPS

from .cart_rules import CartError
from .dependencies import DB, Current
from .order_schemas import OrderView, Placement, Preview, SecondApproval
from .order_service import OrderError, cancel_order, place_order, preview_order, receipt, track_order, utc_now


router = APIRouter(prefix="/api/orders", tags=["Orders"])


@contextmanager
def _transaction(db: DB, response: Response) -> Iterator[None]:
    response.headers["Cache-Control"] = "no-store"
    try:
        yield
        db.commit()
    except (CartError, OrderError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status,
            detail={"code": exc.code, "message": str(exc)},
            headers={"Cache-Control": "no-store"},
        ) from exc
    except Exception:
        db.rollback()
        raise


@router.post("/preview")
def preview(identity: Current, db: DB, response: Response) -> Preview:
    with _transaction(db, response):
        return preview_order(db, *identity)


@router.post("/place")
def place(
    data: Placement, identity: Current, db: DB, response: Response, request: Request,
) -> OrderView | SecondApproval:
    with _transaction(db, response):
        result = place_order(db, *identity, data)
    notify = getattr(request.app.state, "notify_order", None)
    if isinstance(result, OrderView) and notify is not None:
        notify()
    return result


@router.get("/{order_id}")
def track(order_id: UUID, identity: Current, db: DB, response: Response) -> OrderView:
    with _transaction(db, response):
        return track_order(db, identity[0], order_id)


@router.post("/{order_id}/cancel")
def cancel(order_id: UUID, identity: Current, db: DB, response: Response) -> OrderView:
    with _transaction(db, response):
        return cancel_order(db, identity[0], order_id)


@router.get("")
def recent(identity: Current, db: DB, response: Response) -> list[OrderView]:
    response.headers["Cache-Control"] = "no-store"
    orders = db.scalars(
        select(Order).where(Order.user_id == identity[0].id)
        .order_by(Order.placed_at.desc(), Order.id.desc()).limit(20)
        .options(selectinload(Order.items), selectinload(Order.events))
    )
    return [receipt(order) for order in orders]


@router.get("/{order_id}/events", response_class=StreamingResponse)
async def watch(order_id: UUID, identity: Current, db: DB, request: Request):
    """Check ownership before sending headers. Release the connection between snapshots."""
    user, session = identity

    def snapshot():
        with _transaction(db, Response()):
            db.refresh(session)
            if not session.is_active(utc_now()):
                raise HTTPException(401, "Session expired")
            return track_order(db, user, order_id)

    first = await run_in_threadpool(snapshot)

    async def events():
        current = first
        previous = None
        while True:
            if previous != current.status:
                yield f"event: order\ndata: {current.model_dump_json()}\n\n"
                previous = current.status
            else:
                yield ": heartbeat\n\n"
            if current.status not in STEPS:
                return
            await asyncio.sleep(3)
            if await request.is_disconnected():
                return
            try:
                current = await run_in_threadpool(snapshot)
            except HTTPException:
                return

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })
