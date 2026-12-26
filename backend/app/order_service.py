from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .cart_rules import Limits
from .cart_service import CartView, invalidate_previews, load_cart, price_cart
from .models import Cart, Order, OrderConfirmation, User, UserSession
from .order_schemas import OrderView, Placement, Preview, ReceiptLine, SecondApproval, StatusEvent
from .simulator import advance_order


class OrderError(ValueError):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code = code
        self.status = status


def utc_now() -> datetime:
    return datetime.now(UTC)


def _live_quote(db: Session, user: User, cart: Cart, session: UserSession) -> tuple[CartView, dict]:
    if not cart.items:
        raise OrderError("EMPTY_CART", "Add a dish before requesting checkout")
    if user.kind == "registered" and not (user.address and user.address.strip()):
        raise OrderError("LOCATION_NEEDED", "Add a delivery address before checkout")

    view = price_cart(
        db, user, {item.dish_id: item.quantity for item in cart.items},
        Limits.model_validate(cart.constraints), cart.version,
    )
    if view.eta_minutes is None:
        raise OrderError("LOCATION_NEEDED", "Add delivery coordinates before checkout")

    # The session may have expired or been revoked while waiting for row locks.
    db.refresh(session, with_for_update={"read": True})
    if session.user_id != user.id or not session.is_active(utc_now()):
        raise OrderError("INVALID_SESSION", "Invalid or expired session", 401)

    address = {"city": user.city, "basis": view.eta_basis}
    if user.kind == "registered":
        address.update(address=user.address, lat=str(user.lat), lng=str(user.lng))

    quote = {
        "restaurant_id": view.restaurant_id,
        "restaurant_name": view.restaurant_name,
        "address": address,
        "eta_minutes": view.eta_minutes,
        "limits": view.limits.model_dump(mode="json"),
        "items": [
            {
                "dish_id": line.dish_id, "name": line.name, "quantity": line.quantity,
                "unit_price_paise": line.unit_price * 100, "allergens": line.allergens,
                "spice_level": line.spice_level,
            }
            for line in view.items
        ],
        "total_paise": view.total * 100,
    }
    return view, quote


def preview_order(db: Session, user: User, session: UserSession) -> Preview:
    owner, cart = load_cart(db, user, editing=True)
    if cart is None:
        raise OrderError("EMPTY_CART", "Add a dish before requesting checkout")
    view, quote = _live_quote(db, owner, cart, session)
    preview = OrderConfirmation.from_preview(owner, cart, session, quote, utc_now())
    db.add(preview)
    db.flush()
    return Preview(
        **view.model_dump(), confirmation_id=preview.id, expires_at=preview.expires_at,
        city=owner.city,
    )


def place_order(
    db: Session, user: User, session: UserSession, request: Placement,
) -> OrderView | SecondApproval:
    owner, cart = load_cart(db, user, editing=True)
    preview = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == request.confirmation_id,
            OrderConfirmation.user_id == owner.id,
            OrderConfirmation.session_id == session.id,
        ).with_for_update().execution_options(populate_existing=True)
    )
    if preview is None or cart is None or preview.cart_id != cart.id:
        raise OrderError("UNKNOWN_CONFIRMATION", "Preview not found for this session", 404)
    if preview.state not in ("PENDING", "AWAITING_SECOND"):
        raise OrderError("CONFIRMATION_UNAVAILABLE", "Request a new preview to continue")

    view, quote = _live_quote(db, owner, cart, session)
    now = utc_now()
    if now >= preview.expires_at:
        raise OrderError("CONFIRMATION_EXPIRED", "This preview expired. Review the cart again")
    if preview.profile_version != owner.profile_version or preview.cart_version != cart.version:
        raise OrderError("STALE_PREVIEW", "The cart or profile changed. Review it again")
    if preview.quote != quote:
        raise OrderError("STALE_PREVIEW", "The quote changed. Review it again")

    try:
        approved = preview.approve(
            owner, cart, session, quote, now, challenge_id=request.second_challenge_id,
        )
    except ValueError as exc:
        raise OrderError("APPROVAL_REJECTED", str(exc)) from exc

    if not approved:
        if preview.second_challenge_id is None:
            raise RuntimeError("Missing approval challenge")
        db.flush()
        return SecondApproval(
            confirmation_id=preview.id, second_challenge_id=preview.second_challenge_id,
            expires_at=preview.expires_at, total=view.total,
        )

    order = Order.from_confirmation(preview)
    db.add(order)
    db.flush()
    invalidate_previews(db, cart.id, now, consumed_id=preview.id)
    cart.items.clear()
    cart.constraints = {}
    cart.version += 1
    cart.updated_at = now
    db.flush()
    return receipt(order)


def receipt(order: Order) -> OrderView:
    return OrderView.model_validate({
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "total": order.total_paise // 100,
        "eta_minutes": order.eta_minutes,
        "placed_at": order.placed_at,
        "can_cancel": order.status in {"PLACED", "ACCEPTED"},
        "items": [
            ReceiptLine(
                dish_id=line.dish_id, name=line.dish_name, unit_price=line.unit_price_paise // 100,
                quantity=line.quantity, subtotal=line.subtotal_paise // 100,
            )
            for line in sorted(order.items, key=lambda item: item.dish_id)
        ],
        "events": [StatusEvent.model_validate(event, from_attributes=True) for event in order.events],
    })


def _locked_order(db: Session, user: User, order_id: UUID) -> Order:
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
        .with_for_update().execution_options(populate_existing=True)
    )
    if order is None:
        raise OrderError("UNKNOWN_ORDER", "Order not found", 404)
    return order


def track_order(db: Session, user: User, order_id: UUID) -> OrderView:
    order = _locked_order(db, user, order_id)
    advance_order(order, utc_now())
    return receipt(order)


def cancel_order(db: Session, user: User, order_id: UUID) -> OrderView:
    order = _locked_order(db, user, order_id)
    now = utc_now()
    advance_order(order, now)
    if order.status == "CANCELLED":
        return receipt(order)
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise OrderError("TOO_LATE_TO_CANCEL", "The kitchen has already started this order")
    order.transition_to("CANCELLED", now)
    return receipt(order)
