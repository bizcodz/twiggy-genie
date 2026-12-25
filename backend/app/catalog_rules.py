from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal, get_args


Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
KNOWN_ALLERGENS = frozenset(get_args(Allergen))

ALLOWED_TAGS = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


def matches_diet(dish, diet: str) -> bool:
    if dish.veg_type not in ALLOWED_TAGS.get(diet, set()):
        return False
    return diet != "jain" or dish.jain_friendly is True


def can_eat(user, dish, *, diet=None, exclude=()) -> bool:
    if not matches_diet(dish, user.diet):
        return False
    if diet is not None and not matches_diet(dish, diet):
        return False

    for labels in (user.allergens, dish.allergens, exclude):
        if not isinstance(labels, (list, tuple, set, frozenset)):
            return False
        if not KNOWN_ALLERGENS.issuperset(labels):
            return False

    blocked = set(user.allergens).union(exclude)
    return blocked.isdisjoint(dish.allergens)


def travel_minutes(start, end) -> int:
    lat1, lng1 = map(radians, start)
    lat2, lng2 = map(radians, end)
    a = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    )
    distance_km = 2 * 6371 * asin(sqrt(min(1.0, max(0.0, a))))
    return ceil(distance_km * 60 / 20)


def eta_minutes(prep_times, travel: int) -> int:
    return max(prep_times) + travel
