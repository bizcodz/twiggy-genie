import argparse
import json

from collections import Counter
from datetime import time
from decimal import Decimal
from pathlib import Path
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app.database import get_engine

from app.models import Dish, Restaurant


def load(folder, name, expected):
    path = folder / f"{name}.json"

    rows = json.loads(
        path.read_text(encoding="utf-8-sig"),
        parse_float=Decimal
    )

    if not isinstance(rows, list) or len(rows) != expected:
        raise ValueError(
            f"Expected {expected} records in {path.name}"
        )

    if len({row["id"] for row in rows}) != expected:
        raise ValueError(
            f"Duplicate IDs in {path.name}"
        )

    return rows

def restaurant_row(raw):
    row = raw.copy()

    opens, closes = row.pop("open_hours").split("-")

    row["opens_at"] = time.fromisoformat(opens)
    row["closes_at"] = time.fromisoformat(closes)

    return row


def dish_row(raw):
    row = raw.copy()

    price = row.pop("price")

    if type(price) is not int or price <= 0:
        raise ValueError(
            f"Invalid v1 price for {row['id']}"
        )

    row["price_paise"] = price * 100

    return row


def prepare(folder):
    if not (folder / "restaurants.json").is_file():
        folder = folder / "twiggy_genie_v1"

    restaurants = [
        restaurant_row(r)
        for r in load(folder, "restaurants", 120)
    ]

    dishes = [
        dish_row(d)
        for d in load(folder, "dishes", 3000)
    ]

    for model, rows in [
        (Restaurant, restaurants),
        (Dish, dishes)
    ]:
        columns = set(model.__table__.columns.keys())

        for row in rows:
            if set(row) != columns:
                raise ValueError(
                    f"Unexpected fields for {row['id']}"
                )

    expected = {
        r["id"]: 25
        for r in restaurants
    }

    if Counter(d["restaurant_id"] for d in dishes) != expected:
        raise ValueError(
            "Check restaurant IDs and menu sizes"
        )

    return restaurants, dishes

def upsert(conn, model, rows):
    table = model.__table__

    changed = 0

    for start in range(0, len(rows), 500):
        batch = rows[start:start + 500]

        stmt = insert(table).values(batch)

        updates = {
            c.name: stmt.excluded[c.name]
            for c in table.columns
            if not c.primary_key
        }

        different = or_(*(
            table.c[name].is_distinct_from(value)
            for name, value in updates.items()
        ))

        stmt = stmt.on_conflict_do_update(
            index_elements=[table.c.id],
            set_=updates,
            where=different
        ).returning(table.c.id)

        changed += len(
            conn.execute(stmt).scalars().all()
        )

    return changed

def verify(conn, model, rows):
    table = model.__table__

    expected = {
        row["id"]: row
        for row in rows
    }

    actual = {
        row["id"]: dict(row)
        for row in conn.execute(
            select(table)
        ).mappings()
    }

    if actual != expected:
        raise ValueError(
            f"Verification failed for {table.name}"
        )

def seed(restaurants, dishes):
    with get_engine().begin() as conn:

        restaurant_changes = upsert(
            conn,
            Restaurant,
            restaurants
        )

        dish_changes = upsert(
            conn,
            Dish,
            dishes
        )

        verify(conn, Restaurant, restaurants)
        verify(conn, Dish, dishes)

    print(
        "Restaurants inserted or updated:",
        restaurant_changes
    )

    print(
        "Dishes inserted or updated:",
        dish_changes
    )

    print("Catalogue verified and committed.")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "folder",
        type=Path
    )

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    args = parser.parse_args()

    restaurants, dishes = prepare(args.folder)

    print("Restaurants:", len(restaurants))
    print("Dishes:", len(dishes))

    print(
        "Closed:",
        sum(not r["is_open"] for r in restaurants)
    )

    print(
        "Overnight:",
        sum(
            r["opens_at"] > r["closes_at"]
            for r in restaurants
        )
    )

    print(
        "Spice level zero:",
        sum(d["spice_level"] == 0 for d in dishes)
    )

    for d in dishes:
        if d["id"] in {"D0452", "D0453"}:
            print(d["id"], d["price_paise"], "paise")

    if args.apply:
        seed(restaurants, dishes)
    else:
        print("Dry run complete. No database changes.")


if __name__ == "__main__":
    main()