from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response

from .cart_rules import CartError
from .dependencies import DB, Current
from .order_schemas import OrderView, Placement, Preview, SecondApproval
from .order_service import OrderError, cancel_order, place_order, preview_order, track_order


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
