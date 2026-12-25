from types import SimpleNamespace as Row
from unittest import TestCase

from app.catalog_rules import can_eat, eta_minutes, travel_minutes


class CatalogueRuleTests(TestCase):
    def setUp(self):
        self.user = Row(diet="veg", allergens=["peanut"])
        self.dish = Row(veg_type="veg", jain_friendly=False, allergens=["soy"])

    def test_diet_matrix(self):
        for diet, expected in {
            "veg": [True, False, False],
            "jain": [False, False, False],
            "eggetarian": [True, True, False],
            "nonveg": [True, True, True],
        }.items():
            self.user.diet = diet
            for tag, allowed in zip(["veg", "egg", "nonveg"], expected):
                self.dish.veg_type = tag
                self.assertEqual(can_eat(self.user, self.dish), allowed, (diet, tag))
        self.user.diet = "jain"
        self.dish.veg_type = "veg"
        self.dish.jain_friendly = True
        self.assertTrue(can_eat(self.user, self.dish))

    def test_request_cannot_weaken_profile(self):
        self.dish.veg_type = "nonveg"
        self.assertFalse(can_eat(self.user, self.dish, diet="nonveg"))
        self.user.diet = "nonveg"
        self.assertFalse(can_eat(self.user, self.dish, diet="veg"))

    def test_allergens(self):
        self.assertTrue(can_eat(self.user, self.dish))
        self.assertFalse(can_eat(self.user, self.dish, exclude=["soy"]))
        self.dish.allergens = ["peanut"]
        self.assertFalse(can_eat(self.user, self.dish, exclude=["soy"]))
        self.dish.allergens = ["tree_nut"]
        self.assertTrue(can_eat(self.user, self.dish))

    def test_missing_and_unknown_labels(self):
        for bad in (None, [None], ["unknown"]):
            self.dish.allergens = bad
            self.assertFalse(can_eat(self.user, self.dish))
        self.dish.allergens = []
        self.assertTrue(can_eat(self.user, self.dish))

    def test_travel_rounds_up(self):
        self.assertEqual(travel_minutes((0, 0), (0, 0)), 0)
        self.assertEqual(travel_minutes((0, 0), (0, 0.01)), 4)

    def test_parallel_prep(self):
        self.assertEqual(eta_minutes([15], 12), 27)
        self.assertEqual(eta_minutes([30], 12), 42)
        self.assertEqual(eta_minutes([15, 30], 12), 42)
