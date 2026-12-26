from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .catalog_rules import Allergen, Diet, can_eat, eta_minutes


DishID = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Rupees = Annotated[int, Field(strict=True, ge=0, le=21_474_836)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]


class CartError(ValueError):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code = code
        self.status = status


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None
    exclude: list[Allergen] = Field(default_factory=list)
    under: Rupees | None = None
    max_total: Rupees | None = None
    max_eta: Quantity | None = None


class CartChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["add", "set", "replace", "remove", "clear"] = "add"
    dish_id: DishID | None = None
    replacement_id: DishID | None = None
    quantity: Quantity | None = None
    expected_version: int | None = Field(default=None, ge=0, strict=True)
    limits: Limits | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if (self.action == "clear") != (self.dish_id is None):
            raise ValueError("Supply dish_id for every action except clear")
        if (self.action == "replace") != (self.replacement_id is not None):
            raise ValueError("Only replace takes a required replacement_id")
        if self.action == "replace" and self.dish_id == self.replacement_id:
            raise ValueError("Choose a different replacement dish")
        if self.action == "set" and self.quantity is None:
            raise ValueError("Set needs a quantity")
        if self.action in {"remove", "clear"} and (
            self.quantity is not None or self.limits is not None
        ):
            raise ValueError("Remove and clear do not take quantity or limits")
        return self


def propose(current: dict[str, int], change: CartChange) -> dict[str, int]:
    result = current.copy()
    if change.action == "clear":
        return {}

    key = change.dish_id
    if key is None:
        raise CartError("INVALID_CHANGE", "Missing dish_id", 422)
    if change.action != "add" and key not in current:
        raise CartError("ITEM_MISSING", "That dish is not in this cart", 404)

    if change.action == "add":
        result[key] = result.get(key, 0) + (change.quantity or 1)
    elif change.action == "set":
        if change.quantity is None:
            raise CartError("INVALID_CHANGE", "Missing quantity", 422)
        result[key] = change.quantity
    elif change.action == "remove":
        del result[key]
    else:
        target = change.replacement_id
        if target is None:
            raise CartError("INVALID_CHANGE", "Missing replacement_id", 422)
        old_quantity = result.pop(key)
        result[target] = result.get(target, 0) + (change.quantity or old_quantity)

    return result


def tighten(saved: Limits, extra: Limits | None) -> Limits:
    if extra is None:
        return saved

    def smaller(a, b):
        return min((n for n in (a, b) if n is not None), default=None)

    order: list[Diet] = ["jain", "veg", "eggetarian", "nonveg"]
    diets: list[Diet] = [d for d in (saved.diet, extra.diet) if d is not None]
    return Limits(
        diet=min(diets, key=order.index) if diets else None,
        exclude=sorted(set(saved.exclude).union(extra.exclude)),
        under=smaller(saved.under, extra.under),
        max_total=smaller(saved.max_total, extra.max_total),
        max_eta=smaller(saved.max_eta, extra.max_eta),
    )


def validate_cart(user, quantities, dishes, restaurant, limits, travel):
    if not restaurant.is_open:
        raise CartError("CLOSED", "Restaurant is closed")
    if restaurant.city != user.city:
        raise CartError("WRONG_CITY", "Choose a restaurant in your city")

    total = 0
    prep = []
    for dish_id, count in quantities.items():
        dish = dishes[dish_id]
        if dish.restaurant_id != restaurant.id:
            raise CartError("SWITCH_REQUIRED", "Confirm a restaurant switch before clearing the cart")
        if type(count) is not int or not 1 <= count <= 2_147_483_647:
            raise CartError("BAD_QUANTITY", "Invalid quantity", 422)
        if not can_eat(user, dish, diet=limits.diet, exclude=limits.exclude):
            raise CartError("DIET_OR_ALLERGEN", "A dish conflicts with your dietary restrictions")
        total += dish.price_paise * count
        prep.append(dish.prep_minutes)

    if total > user.budget_paise:
        raise CartError("OVER_BUDGET", "The whole cart exceeds the saved budget")
    if limits.max_total is not None and total > limits.max_total * 100:
        raise CartError("OVER_BUDGET", "The whole cart exceeds the requested maximum")
    if limits.under is not None and total >= limits.under * 100:
        raise CartError("OVER_BUDGET", "The whole cart must be strictly under the requested limit")

    eta = eta_minutes(prep, travel) if travel is not None else None
    if limits.max_eta is not None:
        if eta is None:
            raise CartError("LOCATION_NEEDED", "Add coordinates to enforce a delivery deadline")
        if eta > limits.max_eta:
            raise CartError("OVER_ETA", "The whole cart exceeds the requested ETA")
    return total, eta
