from datetime import UTC, datetime
from decimal import Decimal
from secrets import token_urlsafe

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth_schemas import (
    DeliveryProfile,
    Login,
    Me,
    Profile,
    Signup,
    TokenOut
)
from .cart_service import load_cart
from .dependencies import Current, DB
from .models import User
from .security import (
    hash_password,
    new_session,
    verify_password
)


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/api",
    tags=["Auth"],
    dependencies=[Depends(no_store)]
)

DUMMY_HASH = hash_password(token_urlsafe(32))


def make_user(data: Profile, **fields) -> User:
    return User(
        city=data.city,
        diet=data.diet,
        allergens=data.allergens,
        budget_paise=data.budget * 100,
        **fields,
    )

def issue_token(db: DB, user: User) -> TokenOut:
    db.add(user)

    db.flush()

    token, session = new_session(
        user.id,
        datetime.now(UTC)
    )

    db.add(session)

    db.commit()

    return TokenOut(token=token)
    
@router.post("/auth/signup", status_code=201)
def signup(data: Signup, db: DB) -> TokenOut:

    user = make_user(
        data,
        kind="registered",
        email=data.email.lower(),
        password_hash=hash_password(
            data.password.get_secret_value()
        ),
        address=data.address,
        lat=data.lat,
        lng=data.lng,
    )

    try:
        return issue_token(db, user)

    except IntegrityError as exc:
        db.rollback()

        diag = getattr(exc.orig, "diag", None)

        if getattr(
            diag, "constraint_name", None
        ) == "uq_users_email":
            raise HTTPException(
                409,
                "Email already registered"
            ) from None

        raise


@router.post("/auth/login")
def login(data: Login, db: DB) -> TokenOut:

    user = db.scalar(
        select(User).where(
            User.kind == "registered",
            User.email == data.email.lower(),
        )
    )

    stored = (
        user.password_hash
        if user
        else DUMMY_HASH
    )

    valid = verify_password(
        data.password.get_secret_value(),
        stored
    )

    if user is None or not valid:
        raise HTTPException(
            401,
            "Invalid email or password"
        )

    return issue_token(db, user)



@router.post("/eval/token")
def eval_token(
    data: Profile,
    db: DB
) -> TokenOut:
    return issue_token(
        db,
        make_user(data, kind="eval")
    )




@router.get("/auth/me")
def me(identity: Current) -> Me:

    user, _ = identity

    return Me.model_validate({
        "id": user.id,
        "kind": user.kind,
        "email": user.email,
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "diet": user.diet,
        "allergens": user.allergens,
        "budget": user.budget_paise // 100,
    })


@router.put("/auth/me")
def update_profile(data: DeliveryProfile | Profile, identity: Current, db: DB) -> Me:
    owner, cart = load_cart(db, identity[0], editing=True)
    if cart and cart.items:
        raise HTTPException(409, "Empty your cart before changing preferences.")
    if isinstance(data, DeliveryProfile):
        if owner.kind != "registered":
            raise HTTPException(422, "Use a registered account for a delivery address.")
        owner.address = data.address
        owner.lat = None if data.lat is None else Decimal(str(data.lat))
        owner.lng = None if data.lng is None else Decimal(str(data.lng))
    elif owner.kind == "registered":
        raise HTTPException(422, "Include your delivery address.")
    owner.city = data.city
    owner.diet = data.diet
    owner.allergens = list(data.allergens)
    owner.budget_paise = data.budget * 100
    db.flush()
    result = me((owner, identity[1]))
    db.commit()
    return result


@router.post("/auth/logout")
def logout(identity: Current, db: DB):

    _, session = identity

    session.revoked_at = datetime.now(UTC)

    db.commit()

    return {"ok": True}
