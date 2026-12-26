from fastapi import APIRouter, HTTPException, Response

from .cart_rules import CartChange, CartError
from .cart_service import CartView, add_to_cart, view_cart
from .dependencies import Current, DB


router = APIRouter(prefix="/api/cart", tags=["Cart"])


def _run(db: DB, identity: Current, response: Response, change: CartChange | None = None) -> CartView:
    user, _ = identity
    response.headers["Cache-Control"] = "no-store"
    try:
        if change is None:
            result = view_cart(db, user)
        else:
            result = add_to_cart(db, user, change)
        db.commit()
        return result
    except CartError as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status,
            detail={"code": exc.code, "message": str(exc)},
            headers={"Cache-Control": "no-store"},
        ) from exc
    except Exception:
        db.rollback()
        raise


@router.get("")
def read_cart(identity: Current, db: DB, response: Response) -> CartView:
    return _run(db, identity, response)


@router.post("/items")
def edit_cart(change: CartChange, identity: Current, db: DB, response: Response) -> CartView:
    return _run(db, identity, response, change)
