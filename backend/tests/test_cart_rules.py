from types import SimpleNamespace as Row
from unittest import TestCase

from pydantic import ValidationError

from app.cart_rules import CartChange, CartError, Limits, propose, tighten, validate_cart


class CartRulesTests(TestCase):
    def setUp(self):
        self.user = Row(city="Bengaluru", budget_paise=50_000, diet="veg", allergens=["peanut"])
        self.restaurant = Row(id="R019", city="Bengaluru", is_open=True)
        self.dishes = {
            "D0452": Row(restaurant_id="R019", price_paise=28_600, prep_minutes=15,
                         veg_type="veg", jain_friendly=False, allergens=["soy"]),
            "D0453": Row(restaurant_id="R019", price_paise=22_800, prep_minutes=30,
                         veg_type="veg", jain_friendly=False, allergens=["soy"]),
        }

    def check_cart(self, quantities, travel: int | None = 12, **options):
        return validate_cart(self.user, quantities, self.dishes, self.restaurant, Limits(**options), travel)

    def test_untrusted_fields_and_quantity(self):
        for extra in ({"quantity": 0}, {"quantity": True}, {"price": 1}, {"user_id": "other"},
                      {"action": "set"}, {"action": "replace"}, {"limits": {"exclude": ["unknown"]}}):
            with self.assertRaises(ValidationError):
                CartChange.model_validate({"dish_id": "D0452", **extra})

    def test_add_set_remove_and_clear(self):
        original = {"D0452": 1}
        self.assertEqual(propose(original, CartChange(dish_id="D0452")), {"D0452": 2})
        change = CartChange(action="set", dish_id="D0452", quantity=3)
        self.assertEqual(propose(original, change), {"D0452": 3})
        self.assertEqual(propose(original, CartChange(action="remove", dish_id="D0452")), {})
        self.assertEqual(propose(original, CartChange(action="clear")), {})
        self.assertEqual(original, {"D0452": 1})

    def test_replace_preserves_quantity_and_merges(self):
        change = CartChange(action="replace", dish_id="D0452", replacement_id="D0453")
        self.assertEqual(propose({"D0452": 2, "D0453": 1}, change), {"D0453": 3})
        with self.assertRaises(CartError):
            propose({}, change)

    def test_whole_cart_budget(self):
        self.assertEqual(self.check_cart({"D0453": 2}), (45_600, 42))
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 1, "D0453": 1})
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 2})

    def test_rejected_edit_leaves_original_cart_unchanged(self):
        current = {"D0452": 1}
        edit = CartChange(action="set", dish_id="D0452", quantity=2)
        with self.assertRaises(CartError) as error:
            self.check_cart(propose(current, edit))
        self.assertEqual(error.exception.code, "OVER_BUDGET")
        self.assertEqual(current, {"D0452": 1})

        swap = CartChange(action="replace", dish_id="D0452", replacement_id="D0453")
        cheaper = propose(current, swap)
        make_two = CartChange(action="set", dish_id="D0453", quantity=2)
        add_two = CartChange(action="add", dish_id="D0453", quantity=2)
        self.assertEqual(self.check_cart(propose(cheaper, make_two)), (45_600, 42))
        self.assertEqual(propose(cheaper, add_two), {"D0453": 3})

    def test_cannot_mix_restaurants_even_within_budget(self):
        self.user.budget_paise = 60_000
        self.dishes["D0453"].restaurant_id = "R020"
        with self.assertRaises(CartError) as error:
            self.check_cart({"D0452": 1, "D0453": 1})
        self.assertEqual(error.exception.code, "SWITCH_REQUIRED")

    def test_strict_under_and_inclusive_max(self):
        self.assertEqual(self.check_cart({"D0452": 1}, max_total=286), (28_600, 27))
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 1}, under=286)

    def test_restrictions_persist(self):
        saved = Limits(diet="veg", under=300, exclude=["egg"], max_eta=30)
        added = Limits(diet="nonveg", under=800, exclude=["soy"], max_eta=40)
        result = tighten(saved, added)
        self.assertEqual(result, Limits(diet="veg", under=300, exclude=["egg", "soy"], max_eta=30))

    def test_eligibility_and_unknown_data(self):
        for labels in (None, ["unknown"], ["peanut"]):
            self.dishes["D0452"].allergens = labels
            with self.assertRaises(CartError):
                self.check_cart({"D0452": 1})
        self.dishes["D0452"].allergens = []
        self.dishes["D0452"].veg_type = "egg"
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 1})

    def test_parallel_prep_and_eta(self):
        self.user.budget_paise = 100_000
        items = {"D0452": 1, "D0453": 1}
        self.assertEqual(self.check_cart(items), (51_400, 42))
        for travel in (12, None):
            with self.assertRaises(CartError):
                self.check_cart(items, travel=travel, max_eta=30)

    def test_availability(self):
        self.restaurant.is_open = False
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 1})
        self.restaurant.is_open = True
        self.user.city = "Pune"
        with self.assertRaises(CartError):
            self.check_cart({"D0452": 1})
