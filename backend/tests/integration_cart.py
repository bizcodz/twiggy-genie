from datetime import UTC, datetime, timedelta
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from app.database import get_engine
from app.cart_service import add_to_cart
from app.dependencies import get_db
from app.main import app
from app.models import Cart, CartItem, Conversation, OrderConfirmation, User, UserSession
from app.security import token_digest


class CartIntegration(TestCase):
    def setUp(self):
        self.user_ids: set[UUID] = set()
        self.addCleanup(self.verify_cleanup)
        self.conn = self.enterContext(get_engine().connect())
        self.tx = self.conn.begin()
        self.addCleanup(self.tx.rollback)

        def test_db():
            with Session(bind=self.conn, join_transaction_mode="create_savepoint") as db:
                yield db

        self.enterContext(patch.dict(app.dependency_overrides, {get_db: test_db}))
        self.enterContext(patch("app.dependencies.get_engine", side_effect=AssertionError("Unexpected connection")))
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))

    def tearDown(self):
        self.assertTrue(self.tx.is_active)

    def verify_cleanup(self):
        with get_engine().connect() as check:
            for key in (User.id, UserSession.user_id, Cart.user_id, OrderConfirmation.user_id):
                self.assertIsNone(check.scalar(select(key).where(key.in_(self.user_ids))))

    def profile(self, **overrides):
        data = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}
        response = self.client.post("/api/eval/token", json={**data, **overrides})
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        session = self.conn.execute(
            select(UserSession.id, UserSession.user_id)
            .where(UserSession.token_hash == token_digest(token))
        ).one()
        self.user_ids.add(session.user_id)
        return {"Authorization": "Bearer " + token}, session

    def view(self, headers):
        res = self.client.get("/api/cart", headers=headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "no-store")
        return res.json()

    def edit(self, headers, error=None, status=200, **data):
        res = self.client.post("/api/cart/items", headers=headers, json=data)
        self.assertEqual(res.status_code, status, error)
        if error:
            self.assertEqual(res.json()["detail"]["code"], error)
        return res.json()

    def test_auth_and_untrusted_fields(self):
        self.assertEqual(self.client.get("/api/cart").status_code, 401)
        self.assertEqual(self.client.post("/api/cart/items", json={"dish_id": "D0452"}).status_code, 401)
        a, _ = self.profile()
        self.edit(a, status=422, dish_id="D0452", quantity=0)
        self.edit(a, status=422, dish_id="D0452", user_id=str(uuid4()))
        self.edit(a, status=422, dish_id="D0452", price=1)
        self.assertEqual(self.view(a)["version"], 0)
        self.client.post("/api/auth/logout", headers=a)
        self.assertEqual(self.client.get("/api/cart", headers=a).status_code, 401)

    def test_ownership_and_versions(self):
        a, _ = self.profile()
        b, _ = self.profile()
        first = self.edit(a, dish_id="D0452", expected_version=0)
        self.assertEqual((first["total"], first["version"], first["eta_minutes"]), (286, 1, 41))
        self.assertEqual(self.view(b)["items"], [])
        self.edit(a, "STALE_CART", 409, dish_id="D0452", expected_version=0)
        self.edit(a, "OVER_BUDGET", 409, action="set", dish_id="D0452", quantity=2)
        self.edit(a, "OVER_BUDGET", 409, dish_id="D0453")
        self.edit(a, "SWITCH_REQUIRED", 409, dish_id="D0001")
        self.edit(a, "SWITCH_REQUIRED", 409, action="replace", dish_id="D0452", replacement_id="D0001")
        self.edit(a, "DIET_OR_ALLERGEN", 409, action="replace", dish_id="D0452", replacement_id="D0454")
        self.assertEqual(self.view(a), first)
        swap = self.edit(a, action="replace", dish_id="D0452", replacement_id="D0453")
        self.assertEqual((swap["total"], swap["version"]), (228, 2))
        pair = self.edit(a, action="set", dish_id="D0453", quantity=2)
        self.assertEqual((pair["total"], pair["version"]), (456, 3))
        self.assertEqual(self.edit(a, action="set", dish_id="D0453", quantity=2), pair)
        self.assertEqual(self.edit(a, action="remove", dish_id="D0453")["items"], [])
        self.assertEqual(self.view(a)["version"], 4)

    def test_availability_and_eta(self):
        a, session = self.profile()
        self.edit(a, "UNKNOWN_DISH", 404, dish_id="D9999")
        self.edit(a, "CLOSED", 409, dish_id="D0301")
        self.edit(a, "WRONG_CITY", 409, dish_id="D0559")
        self.edit(a, "DIET_OR_ALLERGEN", 409, dish_id="D0464")
        self.edit(a, "OVER_ETA", 409, dish_id="D0452", limits={"max_eta": 30})
        self.assertIsNone(self.conn.scalar(select(Cart.id).where(Cart.user_id == session.user_id)))
        result = self.edit(a, dish_id="D2114", limits={"max_eta": 30, "under": 300})
        self.assertEqual((result["total"], result["eta_minutes"]), (272, 19))

    def test_restrictions_and_cart_reuse(self):
        a, session = self.profile()
        cart_id = select(Cart.id).where(Cart.user_id == session.user_id)
        self.edit(a, dish_id="D0453", limits={"under": 300})
        original = self.conn.scalar(cart_id)
        self.assertIsNotNone(original)
        self.edit(a, "OVER_BUDGET", 409, dish_id="D0453", limits={"under": 800})
        self.assertEqual(self.view(a)["limits"]["under"], 300)
        empty = self.edit(a, action="clear")
        self.assertIsNone(empty["limits"]["under"])
        self.assertEqual(self.edit(a, action="clear"), empty)
        self.assertEqual(self.edit(a, dish_id="D0001")["total"], 343)
        self.assertEqual(self.conn.scalar(cart_id), original)

    def test_saved_and_extra_exclusions(self):
        a, _ = self.profile(diet="nonveg")
        self.edit(a, "DIET_OR_ALLERGEN", 409, dish_id="D0454")
        self.edit(a, "DIET_OR_ALLERGEN", 409, dish_id="D0452", limits={"exclude": ["soy"]})
        self.assertEqual(self.view(a)["version"], 0)
        jain, _ = self.profile(diet="jain")
        self.edit(jain, "DIET_OR_ALLERGEN", 409, dish_id="D0001", limits={"diet": "nonveg"})
        egg, _ = self.profile(diet="eggetarian")
        self.assertEqual(self.edit(egg, dish_id="D0464")["total"], 286)

    def test_tightening_a_limit_changes_version_once(self):
        a, _ = self.profile()
        self.edit(a, dish_id="D0452")
        same_line = {"action": "set", "dish_id": "D0452", "quantity": 1}
        tight = self.edit(a, **same_line, limits={"under": 300})
        self.assertEqual(tight["version"], 2)
        self.assertEqual(self.edit(a, **same_line, limits={"under": 400}), tight)
        self.edit(a, "OVER_ETA", 409, **same_line, limits={"max_eta": 30})
        self.assertEqual(self.view(a), tight)

    def test_failed_transaction_rolls_back_flushed_items(self):
        headers, _ = self.profile()
        before = self.edit(headers, dish_id="D0452")

        def fail_after_flush(db, user, change):
            add_to_cart(db, user, change)
            raise RuntimeError("Simulated failure before commit")

        with patch("app.cart_routes.add_to_cart", side_effect=fail_after_flush):
            res = self.client.post("/api/cart/items", headers=headers, json={"action": "clear"})
            self.assertEqual(res.status_code, 500)
        self.assertEqual(self.view(headers), before)

    def test_existing_lines_rechecked_after_profile_change(self):
        a, session = self.profile(budget=1000)
        self.edit(a, dish_id="D0458")
        self.conn.execute(update(User).where(User.id == session.user_id).values(allergens=["dairy"]))
        self.edit(a, "DIET_OR_ALLERGEN", 409, dish_id="D0452")
        cleared = self.edit(a, action="clear", expected_version=1)
        self.assertEqual(cleared["items"], [])

    def test_approval_boundary(self):
        pune, _ = self.profile(city="Pune", budget=3000)
        boundary = self.edit(pune, dish_id="D0559", quantity=20)
        self.assertEqual(boundary["total"], 2000)
        self.assertFalse(boundary["requires_second_approval"])
        self.assertNotIn("description", str(boundary))
        rich, _ = self.profile(budget=3000)
        high = self.edit(rich, dish_id="D0452", quantity=7)
        self.assertEqual(high["total"], 2002)
        self.assertTrue(high["requires_second_approval"])

    def test_preview_lifetime(self):
        headers, session = self.profile(budget=3000)
        high = self.edit(headers, dish_id="D0452", quantity=7)
        cart_id = self.conn.scalar(select(Cart.id).where(Cart.user_id == session.user_id))
        self.assertIsNotNone(cart_id)
        now = datetime.now(UTC)
        preview_id, chat_id = uuid4(), uuid4()
        self.conn.execute(insert(OrderConfirmation).values(
            id=preview_id, user_id=session.user_id, session_id=session.id, cart_id=cart_id,
            cart_version=high["version"], profile_version=1, total_paise=200200,
            quote={"total_paise": 200200}, state="AWAITING_SECOND", second_challenge_id=uuid4(),
            expires_at=now + timedelta(minutes=5),
        ))
        self.conn.execute(insert(Conversation).values(
            id=chat_id, session_id=session.id, pending_confirmation_id=preview_id,
            context={"pending_question": "confirm_again", "dish_ids": ["D0452"]},
            last_turn_id=1, updated_at=now,
        ))
        self.edit(headers, "OVER_BUDGET", 409, action="set", dish_id="D0452", quantity=20)
        self.assertEqual(self.edit(headers, action="set", dish_id="D0452", quantity=7), high)
        state = select(OrderConfirmation.state).where(OrderConfirmation.id == preview_id)
        self.assertEqual(self.conn.scalar(state), "AWAITING_SECOND")
        self.edit(headers, action="set", dish_id="D0452", quantity=1)
        self.assertEqual(self.conn.scalar(state), "INVALIDATED")
        chat = self.conn.execute(
            select(Conversation.pending_confirmation_id, Conversation.context)
            .where(Conversation.id == chat_id)
        ).one()
        self.assertIsNone(chat.pending_confirmation_id)
        self.assertIsNone(chat.context["pending_question"])
        self.assertEqual(self.conn.scalar(select(CartItem.quantity).where(CartItem.cart_id == cart_id)), 1)
