"""Read Twiggy v1 JSON files and try the two-dish delivery example."""

import argparse
import json
from collections import Counter
from pathlib import Path


def load(folder, name):
    path = folder / f"{name}.json"
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Expected a nonempty list in {path.name}")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate IDs in {path.name}")
    return rows


def counts(values):
    return ", ".join(f"{key}={n}" for key, n in sorted(Counter(values).items()))


def explore(restaurants, dishes, intents):
    by_id = {r["id"]: r for r in restaurants}
    menu_sizes = Counter(d["restaurant_id"] for d in dishes)
    missing = set(menu_sizes) - set(by_id)
    if missing:
        raise ValueError(f"{len(missing)} restaurant IDs in dishes have no matching restaurant")

    print("1. Restaurants and menus")
    print(f"Restaurants={len(restaurants)}, dishes={len(dishes)}, intents={len(intents)}")
    print("IDs are unique within each file. All dishes link to a restaurant.")
    print("Cities:", counts(r["city"] for r in restaurants))
    print("Open:", counts(r["is_open"] for r in restaurants))
    print("Hours:", counts(r["open_hours"] for r in restaurants))
    for size, total in sorted(Counter(menu_sizes[rid] for rid in by_id).items()):
        print(f"Menus with {size} dishes: {total}")
    unusual = []
    for r in restaurants:
        usual = f'{r["cuisine"]} favourites in {r["city"]}, cooked fresh.'
        if r["description"] != usual:
            unusual.append(r["id"])
    print("Descriptions outside the usual v1 wording (review only):", ", ".join(unusual))

    print("\n2. Dishes")
    print("Diet tags:", counts(d["veg_type"] for d in dishes))
    print("Jain-friendly:", sum(d["jain_friendly"] for d in dishes))
    print("Spice levels:", counts(d["spice_level"] for d in dishes))
    print("Listed allergens:", counts(a for d in dishes for a in d["allergens"]))
    for field in ("price", "prep_minutes"):
        values = [d[field] for d in dishes]
        print(f"{field} range: {min(values)} to {max(values)}")
    names = Counter((d["restaurant_id"], d["name"]) for d in dishes)
    print("Restaurant and dish-name pairs with multiple IDs:", sum(n > 1 for n in names.values()))

    print("\n3. Sample intents")
    print("Distinct request texts:", len({i["text"] for i in intents}))
    print("Profile diets:", counts(i["profile"]["diet"] for i in intents))
    print("Expected checks:", counts(key for i in intents for key in i["expect"]))


def compare_etas(dishes, travel):
    print("\n4. R019 exercise (assumed travel time, 30-minute limit)")
    for dish in dishes:
        if dish["restaurant_id"] == "R019" and dish["id"] in {"D0452", "D0453"}:
            prep = dish["prep_minutes"]
            eta = prep + travel
            result = "within time" if eta <= 30 else "too late"
            print(f'{dish["id"]} | INR {dish["price"]} | {prep} + {travel} = {eta} min | {result}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Folder containing the extracted JSON files")
    parser.add_argument("--travel", type=int, default=12, help="Travel minutes for R019 only")
    args = parser.parse_args()
    if args.travel < 0:
        parser.error("--travel must be nonnegative")

    folder = args.folder
    if not (folder / "restaurants.json").is_file() and (folder / "twiggy_genie_v1").is_dir():
        folder = folder / "twiggy_genie_v1"
    try:
        restaurants = load(folder, "restaurants")
        dishes = load(folder, "dishes")
        intents = load(folder, "intents")
        explore(restaurants, dishes, intents)
        compare_etas(dishes, args.travel)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Check the extracted Twiggy v1 files. {error}")


if __name__ == "__main__":
    main()
