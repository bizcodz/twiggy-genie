from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_engine
from app.dependencies import current_identity, get_db
from app.main import app
from app.models import User


def read_only_db():
    with Session(get_engine()) as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        yield db


class CatalogueIntegration(TestCase):
    def setUp(self):
        self.user = User(
            kind="eval", diet="veg", allergens=["peanut"],
            city="Bengaluru", budget_paise=50_000,
        )
        self.enterContext(patch.dict(app.dependency_overrides, {get_db: read_only_db}))
        self.client = self.enterContext(TestClient(app))

    def get(self, path="", status=200, **params):
        def identity():
            return self.user, None

        with patch.dict(app.dependency_overrides, {current_identity: identity}):
            response = self.client.get("/api/restaurants" + path, params=params)
        self.assertEqual(response.status_code, status, path)
        self.assertNotIn('"description":', response.text)
        return response.json()

    def test_auth_required(self):
        for path in ("", "/R019/menu"):
            response = self.client.get("/api/restaurants" + path)
            self.assertEqual(response.status_code, 401)

    def test_price_floor_applies_before_selecting_menu_matches(self):
        self.get(min_price=-1, status=422)
        exact = dict(q="D0452", min_price=286, max_price=286)
        hit = self.get(**exact)[0]["best_match"]
        self.assertEqual(hit["price"], 286)
        self.assertEqual(self.get("/R019/menu", **exact)["items"], [hit])
        self.assertEqual(self.get(q="D0452", min_price=287), [])
        self.user.budget_paise = 28_500
        self.assertEqual(self.get(**exact), [])

    def test_estimated_travel_and_same_name(self):
        menu = self.get("/R019/menu")
        self.assertEqual(menu["eta_basis"], "city_estimate")
        self.assertEqual(menu["travel_minutes"], 26)
        by_id = {item["dish_id"]: item for item in menu["items"]}
        self.assertEqual(by_id["D0452"]["name"], by_id["D0453"]["name"])
        self.assertEqual(by_id["D0452"]["eta_minutes"], 41)
        self.assertEqual(by_id["D0453"]["eta_minutes"], 56)
        print("R019 ETA check passed")

    def test_combined_search_and_menu(self):
        hits = self.get(q="D0452", cuisine="Chinese", min_rating=4.4,
                        under=300, min_spice=4, max_eta=41)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["restaurant_id"], "R019")
        best = hits[0]["best_match"]
        self.assertEqual(best["price"], 286)
        menu = self.get("/R019/menu", q="D0452", max_price=286)
        self.assertEqual(menu["items"], [best])
        self.assertEqual(self.get(q="D0452", max_eta=40), [])
        self.assertEqual(self.get(q="D0452", under=286), [])
        self.assertEqual(self.get(q="D0452", min_rating=4.5), [])
        self.assertEqual(self.get(q="D0452", exclude=["dairy", "soy"]), [])
        self.user.budget_paise = 28_500
        self.assertEqual(self.get(q="D0452", max_price=500), [])

    def test_access_and_filters(self):
        self.get("/R013/menu", status=422)
        self.get("/R023/menu", status=404)
        self.get("/R007/menu")
        self.get(status=422, exclude="unknown")
        self.get(status=422, min_spice=5, max_spice=1)
        self.user.diet = "jain"
        self.assertEqual(self.get(q="D0001", diet="nonveg"), [])
        self.user.city, self.user.diet = "Pune", "nonveg"
        self.user.allergens = ["egg"]
        self.assertEqual(self.get(q="D0114"), [])

    def test_coordinates_and_missing_location(self):
        self.user.kind = "registered"
        self.get(status=422, max_eta=30)
        self.user.lat, self.user.lng = Decimal("12.94113"), Decimal("77.65974")
        menu = self.get("/R019/menu", q="D0452", max_eta=15)
        self.assertEqual(menu["eta_basis"], "profile_coordinates")
        self.assertEqual(menu["items"][0]["eta_minutes"], 15)

    def test_spicy_vegetarian_example(self):
        hits = self.get(diet="veg", min_spice=4, under=300, max_eta=30)
        self.assertEqual(len(hits), 4)
        best = hits[0]["best_match"]
        self.assertEqual(best["dish_id"], "D2114")
        self.assertEqual((best["price"], best["eta_minutes"]), (272, 19))
        for hit in hits:
            item = hit["best_match"]
            self.assertEqual(item["veg_type"], "veg")
            self.assertNotIn("peanut", item["allergens"])
            self.assertLess(item["price"], 300)
            self.assertLessEqual(item["eta_minutes"], 30)
            self.assertGreaterEqual(item["spice_level"], 4)
        print("Spicy vegetarian example:", len(hits), "restaurants,", best["dish_id"],
              "INR", best["price"], best["eta_minutes"], "min")
