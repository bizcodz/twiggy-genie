from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from .catalog_rules import Allergen, Diet, can_eat, eta_minutes, travel_minutes
from .models import Dish, Restaurant, User


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str | None = Field(default=None, min_length=1, max_length=100)
    dish_only: bool = False
    sort_by: Literal["eta", "price", "rating"] = "eta"
    cuisine: str | None = Field(default=None, min_length=1, max_length=60)
    diet: Diet | None = None
    dish_type: Literal["veg", "egg", "nonveg"] | None = Field(
        default=None, description="Exact dish label, intersected with profile and diet restrictions."
    )
    exclude: list[Allergen] = Field(default_factory=list)
    min_rating: float = Field(default=0, ge=0, le=5)
    min_spice: int = Field(default=0, ge=0, le=5)
    max_spice: int = Field(default=5, ge=0, le=5)
    min_price: int = Field(default=0, ge=0, le=21_474_836)
    max_price: int | None = Field(default=None, ge=0, le=21_474_836)
    under: int | None = Field(default=None, ge=0, le=21_474_836)
    max_eta: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def check_spice_range(self):
        if self.min_spice > self.max_spice:
            raise ValueError("Minimum spice exceeds maximum spice")
        return self

    def price_limit(self, user: User) -> int:
        cap = user.budget_paise
        if self.max_price is not None:
            cap = min(cap, self.max_price * 100)
        if self.under is not None:
            cap = min(cap, self.under * 100 - 1)
        return cap


class DishMatch(BaseModel):
    dish_id: str
    name: str
    price: int
    rating: float
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[Allergen]
    spice_level: int
    prep_minutes: int
    eta_minutes: int | None


class RestaurantInfo(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_basis: Literal["profile_coordinates", "city_estimate", "coordinates_required"]
    travel_minutes: int | None


class Menu(RestaurantInfo):
    items: list[DishMatch]


class SearchHit(RestaurantInfo):
    matching_count: int
    best_match: DishMatch


class CatalogError(ValueError):
    pass


def destination(user, restaurants):
    if user.lat is not None and user.lng is not None:
        return (user.lat, user.lng), "profile_coordinates"

    if user.kind == "eval" and restaurants:
        lat = sum(r.lat for r in restaurants) / len(restaurants)
        lng = sum(r.lng for r in restaurants) / len(restaurants)
        return (lat, lng), "city_estimate"

    return None, "coordinates_required"


def _menus(db: Session, user: User, filters: Filters, restaurant_id=None) -> list[Menu]:
    restaurants = db.scalars(
        select(Restaurant)
        .where(Restaurant.city == user.city)
        .options(defer(Restaurant.description, raiseload=True))
    ).all()

    point, basis = destination(user, restaurants)
    if filters.max_eta is not None and point is None:
        raise CatalogError("Add delivery coordinates to filter by ETA")

    menus = {}
    for r in restaurants:
        if restaurant_id is not None and r.id != restaurant_id:
            continue
        if not r.is_open:
            if restaurant_id is not None:
                raise CatalogError("Restaurant is closed")
            continue
        if float(r.rating) < filters.min_rating:
            continue
        if filters.cuisine and r.cuisine.casefold() != filters.cuisine.casefold():
            continue

        travel = travel_minutes((r.lat, r.lng), point) if point is not None else None
        menus[r.id] = Menu(
            restaurant_id=r.id, name=r.name, city=r.city, cuisine=r.cuisine,
            rating=float(r.rating), is_open=r.is_open, eta_basis=basis,
            travel_minutes=travel, items=[],
        )

    if not menus:
        return []

    dishes = db.scalars(
        select(Dish).where(
            Dish.restaurant_id.in_(list(menus)),
            Dish.price_paise >= filters.min_price * 100,
            Dish.price_paise <= filters.price_limit(user),
            Dish.spice_level.between(filters.min_spice, filters.max_spice),
        )
    )

    query = (filters.q or "").casefold()
    for dish in dishes:
        menu = menus[dish.restaurant_id]
        fields = (dish.id, dish.name)
        if not filters.dish_only:
            fields += (menu.restaurant_id, menu.name, menu.cuisine)
        if query and not any(query in value.casefold() for value in fields):
            continue
        if filters.dish_type and dish.veg_type != filters.dish_type:
            continue
        if not can_eat(user, dish, diet=filters.diet, exclude=filters.exclude):
            continue

        travel = menu.travel_minutes
        eta = eta_minutes([dish.prep_minutes], travel) if travel is not None else None
        if filters.max_eta is not None and (eta is None or eta > filters.max_eta):
            continue

        menu.items.append(DishMatch.model_validate({
            "dish_id": dish.id, "name": dish.name, "price": dish.price_paise // 100,
            "rating": float(dish.rating), "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly, "allergens": dish.allergens,
            "spice_level": dish.spice_level, "prep_minutes": dish.prep_minutes,
            "eta_minutes": eta,
        }))

    for menu in menus.values():
        menu.items.sort(key=lambda item: _rank(item, filters.sort_by))
    return list(menus.values())


def _rank(item: DishMatch, sort_by: str = "eta"):
    if sort_by == "price":
        return item.price, *_rank(item)
    if sort_by == "rating":
        return -item.rating, *_rank(item)
    return (item.eta_minutes if item.eta_minutes is not None else float("inf"),
            -item.rating, item.price, item.dish_id)


def search_restaurants(db: Session, user: User, filters: Filters) -> list[SearchHit]:
    hits = []
    for menu in _menus(db, user, filters):
        if menu.items:
            hits.append(SearchHit(
                **menu.model_dump(exclude={"items"}),
                matching_count=len(menu.items),
                best_match=menu.items[0],
            ))
    return sorted(hits, key=lambda hit: _rank(hit.best_match, filters.sort_by))


def get_menu(db: Session, user: User, restaurant_id: str, filters: Filters) -> Menu:
    menus = _menus(db, user, filters, restaurant_id)
    if not menus:
        raise LookupError("No matching restaurant in your city")
    return menus[0]


def picks(db: Session, user: User) -> list[SearchHit]:
    """Offer variety across dishes and restaurants, subject to the same profile filters."""
    menus = _menus(db, user, Filters())
    candidates = sorted(
        ((item, menu) for menu in menus for item in menu.items),
        key=lambda pair: (-pair[0].rating, _rank(pair[0])),
    )
    results = []
    seen = set()
    restaurants = set()
    for theme in ("dosa", "butter masala", "biryani", "noodles", "fried rice", "jamun", ""):
        for item, menu in candidates:
            dish = item.name.split(" (")[0].casefold()
            if theme not in dish or dish in seen or menu.restaurant_id in restaurants:
                continue
            results.append(SearchHit(
                **menu.model_dump(exclude={"items"}), matching_count=len(menu.items), best_match=item,
            ))
            seen.add(dish)
            restaurants.add(menu.restaurant_id)
            if len(results) == 9:
                return results
            if theme:
                break
    return results
