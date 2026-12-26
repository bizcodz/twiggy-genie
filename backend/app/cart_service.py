from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer, selectinload

from .cart_rules import CartChange, CartError, Limits, propose, tighten, validate_cart
from .catalog import destination
from .catalog_rules import travel_minutes
from .models import Cart, CartItem, Conversation, Dish, OrderConfirmation, Restaurant, User
from .models.order_confirmation import EXTRA_APPROVAL_PAISE


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    subtotal: int
    spice_level: int
    allergens: list[str]


class CartView(BaseModel):
    version: int
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine]
    total: int = 0
    currency: str = "INR"
    eta_minutes: int | None = None
    eta_basis: str | None = None
    limits: Limits
    requires_second_approval: bool = False


def load_cart(db: Session, user: User, *, editing: bool = False) -> tuple[User, Cart | None]:
    """Lock the owner first so even two first edits serialize before a cart exists."""
    owner = db.scalars(
        select(User).where(User.id == user.id).with_for_update(read=not editing)
        .execution_options(populate_existing=True)
    ).one()
    cart = db.scalar(
        select(Cart).where(Cart.user_id == owner.id)
        .options(selectinload(Cart.items))
        .with_for_update(read=not editing)
        .execution_options(populate_existing=True)
    )
    return owner, cart


def _quantities(cart: Cart | None) -> dict[str, int]:
    return {item.dish_id: item.quantity for item in cart.items} if cart else {}


def price_cart(
    db: Session, user: User, quantities: dict[str, int], limits: Limits,
    version: int, *, previous: set[str] | None = None,
) -> CartView:
    """Price a proposed cart using locked catalogue rows, including any replaced dish."""
    if not quantities:
        return CartView(version=version, items=[], limits=Limits())

    ids = set(quantities).union(previous or ())
    rows = db.scalars(
        select(Dish).where(Dish.id.in_(ids)).order_by(Dish.id)
        .with_for_update(read=True).execution_options(populate_existing=True)
    )
    dishes = {dish.id: dish for dish in rows}
    if dishes.keys() != ids:
        raise CartError("UNKNOWN_DISH", "Unknown dish ID", 404)
    if any(dishes[key].price_paise % 100 for key in quantities):
        raise CartError("PRICE_UNAVAILABLE", "This price cannot be quoted in whole rupees")

    restaurants = {dish.restaurant_id for dish in dishes.values()}
    if len(restaurants) != 1:
        raise CartError("SWITCH_REQUIRED", "Confirm a restaurant switch before clearing the cart")

    restaurant = db.scalars(
        select(Restaurant).where(Restaurant.id == next(iter(restaurants)))
        .options(defer(Restaurant.description, raiseload=True))
        .with_for_update(read=True).execution_options(populate_existing=True)
    ).one()
    coords = ()
    if user.kind == "eval" and user.lat is None:
        coords = db.execute(
            select(Restaurant.lat, Restaurant.lng).where(Restaurant.city == user.city)
        ).all()
    point, basis = destination(user, coords)
    travel = travel_minutes((restaurant.lat, restaurant.lng), point) if point else None
    total, eta = validate_cart(user, quantities, dishes, restaurant, limits, travel)
    items = []
    for key, count in sorted(quantities.items()):
        dish = dishes[key]
        items.append(CartLine(
            dish_id=key, name=dish.name, quantity=count,
            unit_price=dish.price_paise // 100, subtotal=dish.price_paise * count // 100,
            spice_level=dish.spice_level, allergens=dish.allergens,
        ))
    return CartView(
        version=version, restaurant_id=restaurant.id, restaurant_name=restaurant.name,
        items=items, total=total // 100, eta_minutes=eta, eta_basis=basis,
        limits=limits, requires_second_approval=total > EXTRA_APPROVAL_PAISE,
    )


def view_cart(db: Session, user: User) -> CartView:
    owner, cart = load_cart(db, user)
    if cart is None:
        return CartView(version=0, items=[], limits=Limits())
    return price_cart(db, owner, _quantities(cart), Limits.model_validate(cart.constraints), cart.version)


def invalidate_previews(
    db: Session, cart_id: UUID, now: datetime, *, consumed_id: UUID | None = None,
) -> None:
    ids = db.scalars(
        update(OrderConfirmation)
        .where(OrderConfirmation.cart_id == cart_id,
               OrderConfirmation.state.in_(("PENDING", "AWAITING_SECOND")))
        .values(state="INVALIDATED", second_challenge_id=None)
        .returning(OrderConfirmation.id)
    ).all()
    cleared = set(ids)
    if consumed_id is not None:
        cleared.add(consumed_id)
    if not cleared:
        return

    chats = db.scalars(
        select(Conversation).where(Conversation.pending_confirmation_id.in_(cleared))
        .with_for_update().execution_options(populate_existing=True)
    )
    for chat in chats:
        chat.context = {**chat.context, "pending_question": None, "dish_ids": []}
        chat.pending_confirmation_id = None
        chat.updated_at = now


def add_to_cart(db: Session, user: User, change: CartChange) -> CartView:
    """Apply one edit inside the caller's transaction. Failed validation writes nothing."""
    owner, cart = load_cart(db, user, editing=True)
    version = cart.version if cart else 0
    if change.expected_version is not None and change.expected_version != version:
        raise CartError("STALE_CART", "Refresh the cart before editing it")

    current = _quantities(cart)
    proposed = propose(current, change)
    saved = Limits.model_validate(cart.constraints) if cart else Limits()
    limits = tighten(saved, change.limits) if proposed else Limits()
    changed = proposed != current or limits != saved
    result = price_cart(db, owner, proposed, limits, version + int(changed), previous=set(current))
    if not changed:
        return result

    now = datetime.now(UTC)
    if cart is None:
        cart = Cart(user_id=owner.id, items=[])
        db.add(cart)
    else:
        invalidate_previews(db, cart.id, now)

    cart.version = result.version
    cart.constraints = limits.model_dump(mode="json")
    cart.updated_at = now
    for item in list(cart.items):
        if item.dish_id in proposed:
            item.quantity = proposed[item.dish_id]
        else:
            cart.items.remove(item)
    for key in proposed.keys() - current.keys():
        cart.items.append(CartItem(dish_id=key, quantity=proposed[key]))
    db.flush()
    return result
