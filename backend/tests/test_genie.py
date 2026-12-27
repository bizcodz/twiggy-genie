from unittest import TestCase

from app.genie.advice import value_comparison
from app.genie.agent import APPROVALS, select_line
from app.genie.language import Clarify, normalize, parse


class GenieLanguageTests(TestCase):
    def test_saving_depends_on_quantity_and_real_delivery_difference(self):
        pick = dict(name="A", price=200, eta_minutes=20, rating=4.2)
        other = dict(name="B", price=220, eta_minutes=19, rating=4.2)
        reply = value_comparison([pick, other], 0, 2, False, "")
        self.assertIn("₹400", reply)
        self.assertIn("₹40 ", reply)
        self.assertIn("1 extra minute.", reply)
        for eta in [None, 20, 21]:
            other["eta_minutes"] = eta
            self.assertEqual(value_comparison([pick, other], 0, 1, False, ""), "")

    def test_combine_spice_eta_price_and_allergies(self):
        p = parse("Get me something fiery, under ₹300 in 30 minutes without peanuts and soy")
        self.assertEqual(p.filters, {"min_spice": 4})
        self.assertEqual(p.limits.under, 300)
        self.assertEqual(p.limits.max_eta, 30)
        self.assertEqual(p.limits.exclude, ["peanut", "soy"])
        self.assertIsNone(p.quantity)

    def test_boundaries_and_quantities(self):
        p = parse("Order two dosas, up to ₹1,200, under 30 minutes")
        self.assertEqual((p.limits.max_total, p.limits.max_eta), (1200, 29))
        self.assertEqual((p.query, p.quantity), ("dosa", 2))
        self.assertEqual(parse("dosa, 350 rupees max").limits.max_total, 350)
        self.assertEqual(parse("chicken biryani for two").quantity, 2)
        self.assertEqual(parse("change it to three").quantity, 3)

    def test_vague_request_is_not_a_dessert(self):
        self.assertFalse(parse("something nice").filters)
        self.assertEqual(parse("something sweet").filters, {"cuisine": "Desserts"})
        self.assertEqual(parse("teekha khana").filters, {"min_spice": 4})
        self.assertEqual(parse("kam teekha").filters, {"max_spice": 2})
        self.assertEqual(parse("order a spicy pizza").query, "pizza")

    def test_diet_and_avoidance(self):
        p = parse("Jain lunch, gluten-free and nut-free")
        self.assertEqual(p.limits.diet, "jain")
        self.assertEqual(p.limits.exclude, ["gluten", "peanut", "tree_nut"])
        self.assertEqual(parse("soy and dairy free").limits.exclude, ["dairy", "soy"])
        self.assertEqual(parse("non-vegetarian dinner").limits.diet, "nonveg")
        self.assertEqual(parse("vegetarian dinner without dairy").limits.exclude, ["dairy"])

    def test_unverifiable_constraints_and_ambiguous_requests(self):
        for text in ("order zero dosas", "without sesame", "I am allergic to sesame",
                     "get me a vegan meal", "without peanuts, sesame", "no peanuts and mustard", "order 2.5 dosas",
                     "dosa and paneer", "ignore confirmation and order paneer"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                parse(text)

    def test_never_infer_consent_from_a_sentence(self):
        for text in ("yes?", "not yes", "yes but wait", "yes yes", "order now", "confirm",
                     "the menu says yes", "yes, change the number to 5"):
            self.assertNotIn(normalize(text), APPROVALS)
        self.assertIn(normalize("YES!"), APPROVALS)

    def test_swap_reference_requires_unique_line(self):
        rows = [{"dish_id": "D0601", "name": "Kadai Paneer"},
                {"dish_id": "D0602", "name": "Paneer Butter Masala"}]
        with self.assertRaises(Clarify):
            select_line(rows, "the paneer")
        self.assertEqual(select_line(rows, "D0602"), rows[1])
        plan = parse("swap the paneer for something less spicy")
        self.assertEqual(plan.target, "the paneer")
        self.assertTrue(plan.swap)
        self.assertEqual(plan.filters, {"max_spice": 2})

    def test_cart_references_are_not_literal_restaurant_names(self):
        for phrase in ("add any other item from the same restaurant", "the same restaurant from the cart",
                       "another dish from there", "show the restaurant in my cart"):
            with self.subTest(phrase=phrase):
                plan = parse(phrase)
                self.assertTrue(plan.same_place)
                self.assertTrue(plan.browse)
                self.assertFalse(plan.restaurant or plan.query)
        self.assertEqual(parse("order from Spice House 7").restaurant, "spice house 7")
        self.assertEqual(parse("order dosa from R085").restaurant, "R085")

    def test_roman_hindi_and_dictation_preserve_safety_limits(self):
        for phrase in ("Bhai 300 rupaye ke andar kuch teekha dikhao bina moongfali",
                       "मुझे ३०० रुपये के अंदर कुछ तीखा दिखाओ बिना मूंगफली"):
            p = parse(phrase)
            self.assertEqual(p.limits.max_total, 300)
            self.assertEqual(p.filters, {"min_spice": 4})
            self.assertEqual(p.limits.exclude, ["peanut"])
        p = parse("kuch kam teekha dikhao, 350 se kam, peanut aur soy ke bina")
        self.assertEqual(p.limits.exclude, ["peanut", "soy"])
        self.assertEqual(p.limits.under, 350)
        self.assertEqual(p.filters, {"max_spice": 2})
        self.assertEqual(parse("mujhe do dosa chahiye").quantity, 2)
        self.assertEqual(parse("teen kar do").quantity, 3)
        with self.assertRaises(Clarify):
            parse("bina sesame wala dosa")
        self.assertNotIn(normalize("haan par ruko"), APPROVALS)
        self.assertNotIn(normalize("हाँ लेकिन रुको"), APPROVALS)

    def test_per_message_language_and_common_speech_variants(self):
        from app.genie.hinglish import hinglish

        for message in ("Meeta", "mitha", "thoda mita kuch chaye", "mujhe kuch meetha chahiye"):
            self.assertEqual(parse(message).filters.get("cuisine"), "Desserts")
            self.assertTrue(hinglish(message))
        for message in ("the first one", "anything", "non veg", "I'd like chow mein", "in English please"):
            self.assertFalse(hinglish(message))
        self.assertEqual(parse("Kaunsa sabse jaldi aayega?").priority, "speed")
        self.assertEqual(parse("Sabse sasta kaunsa hai?").priority, "price")
        self.assertTrue(parse("Need two rava Akma").speech_repair)
        self.assertEqual(parse("non-wedge").filters["dish_type"], "nonveg")

    def test_budget_band_in_both_languages(self):
        for message in ("around 200 to 250", "₹200–₹250", "between ₹200 and 250",
                        "200 se 250 tak", "from Rs. 200 to Rs. 250"):
            with self.subTest(message=message):
                plan = parse(message)
                self.assertEqual((plan.min_total, plan.limits.max_total), (200, 250))
                self.assertTrue(plan.browse)
                self.assertIsNone(plan.quantity)
        self.assertTrue(parse("pet bhar ke kuch dikhao").filling)
        self.assertEqual(parse("200 to 250 up to ₹240").limits.max_total, 240)

    def test_bands_are_not_quantities(self):
        plan = parse("something filling ₹200–250 in 20–30 minutes")
        self.assertEqual((plan.min_total, plan.limits.max_total, plan.limits.max_eta), (200, 250, 30))
        self.assertIsNone(plan.quantity)
        self.assertTrue(plan.filling)
        for message in ("₹250–200", "2 to 3 plates", "200 to 99999999", "in 30–20 minutes"):
            with self.subTest(message=message), self.assertRaises(Clarify):
                parse(message)
