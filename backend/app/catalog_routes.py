from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from .catalog import CatalogError, Filters, Menu, SearchHit, get_menu, picks, search_restaurants
from .dependencies import Current, DB


router = APIRouter(prefix="/api/restaurants", tags=["Catalogue"])
FilterQuery = Annotated[Filters, Query()]


@router.get("")
def search(identity: Current, db: DB, filters: FilterQuery) -> list[SearchHit]:
    user, _ = identity
    try:
        return search_restaurants(db, user, filters)
    except CatalogError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{restaurant_id}/menu")
def menu(
    restaurant_id: Annotated[str, Path(pattern=r"^R[0-9]{3}$")],
    identity: Current,
    db: DB,
    filters: FilterQuery,
) -> Menu:
    user, _ = identity
    try:
        return get_menu(db, user, restaurant_id, filters)
    except LookupError as exc:
        raise HTTPException(404, "No matching restaurant in your city") from exc
    except CatalogError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/picks")
def recommendations(identity: Current, db: DB) -> list[SearchHit]:
    return picks(db, identity[0])
