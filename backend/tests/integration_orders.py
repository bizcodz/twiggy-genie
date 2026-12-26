from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.database import get_engine
from app.dependencies import get_db
from app.main import app
from app.models import (
    Cart, Conversation, Dish, Order, OrderConfirmation, Restaurant, User, UserSession,
)
from app.security import token_digest
from app.simulator import run_tick


class OrderIntegration(TestCase):
    def setUp(self):
        self.conn = self.enterContext(get_engine().connect())
        self.tx = self.conn.begin()
        self.addCleanup(self.tx.rollback)

        def isolated():
            with Session(bind=self.conn, join_transaction_mode="create_savepoint") as db:
                yield db

        self.enterContext(patch.dict(app.dependency_overrides, {get_db: isolated}))
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))
        self.start = datetime.now(UTC)
        self.clock = self.enterContext(patch("app.order_service.utc_now", return_value=self.start))
        self.headers = self.account()

    def tearDown(self):
        self.assertTrue(self.tx.is_active)

    def account(self, **values):
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=3000)
        token = self.client.post("/api/eval/token", json={**profile, **values}).json()["token"]
        return {"Authorization": "Bearer " + token}

    def call(self, path, data=None, *, headers=None, status=200, code=None):
        auth = self.headers if headers is None else headers
        if data is None:
            response = self.client.get("/api/" + path, headers=auth)
        else:
            response = self.client.post("/api/" + path, headers=auth, json=data)
        self.assertEqual(response.status_code, status, path)
        if status == 500:
            return {}
        result = response.json()
        if code:
            self.assertEqual(result["detail"]["code"], code)
        if status == 200 and path.startswith("orders"):
            self.assertEqual(response.headers.get("cache-control"), "no-store")
        return result

    def add(self, dish="D0452", quantity=1, **extra):
        return self.call("cart/items", dict(dish_id=dish, quantity=quantity, **extra))

    def preview(self):
        return self.call("orders/preview", {})

    def place(self, preview, challenge=None, **expected):
        body = {"confirmation_id": preview["confirmation_id"]}
        if challenge is not None:
            body["second_challenge_id"] = challenge
        return self.call("orders/place", body, **expected)

    def count_orders(self, preview):
        return self.conn.scalar(
            select(func.count()).select_from(Order)
            .where(Order.confirmation_id == UUID(preview["confirmation_id"]))
        )

    def test_empty_missing_and_fake_confirmation(self):
        self.call("orders/preview", {}, headers={}, status=401)
        self.call("orders/preview", {}, status=409, code="EMPTY_CART")
        self.add()
        self.call("orders/place", {}, status=422)
        self.call("orders/place", {"confirmation_id": "bad"}, status=422)
        self.call("orders/place", {"confirmation_id": str(uuid4())}, status=404)
        self.call("orders/place", {**self.preview(), "total": 1}, status=422)
        self.assertEqual(self.call("cart")["version"], 1)

    def test_placement_is_single_use_and_clears_cart(self):
        self.add(limits={"under": 300})
        p = self.preview()
        self.assertEqual(self.count_orders(p), 0)
        self.assertEqual(p["total"], 286)
        self.assertEqual(datetime.fromisoformat(p["expires_at"]), self.start + timedelta(minutes=5))
        order = self.place(p)
        self.assertEqual(order["status"], "PLACED")
        self.assertEqual(order["items"][0]["subtotal"], 286)
        self.assertEqual(self.count_orders(p), 1)
        self.place(p, status=409, code="CONFIRMATION_UNAVAILABLE")
        self.assertEqual(self.count_orders(p), 1)
        cart = self.call("cart")
        self.assertEqual((cart["items"], cart["version"], cart["limits"]["under"]), ([], 2, None))

    def test_busy_simulator_advances_the_next_batch(self):
        ids = []
        for _ in range(2):
            self.add()
            ids.append(UUID(self.place(self.preview())["order_id"]))
        statuses = select(Order.status).where(Order.id.in_(ids))
        due = self.start + timedelta(seconds=15)
        with Session(bind=self.conn, join_transaction_mode="create_savepoint") as db, db.begin():
            self.assertTrue(run_tick(db, self.start, batch_size=1))
            self.assertCountEqual(db.scalars(statuses), ["PLACED", "PLACED"])
            self.assertTrue(run_tick(db, due, batch_size=1))
            self.assertCountEqual(db.scalars(statuses), ["PLACED", "ACCEPTED"])
            self.assertTrue(run_tick(db, due, batch_size=1))
            self.assertCountEqual(db.scalars(statuses), ["ACCEPTED", "ACCEPTED"])

    def test_preview_expires_at_five_minutes(self):
        self.add()
        p = self.preview()
        self.clock.return_value = self.start + timedelta(seconds=300)
        self.place(p, status=409, code="CONFIRMATION_EXPIRED")
        self.assertEqual(self.count_orders(p), 0)
        self.assertEqual(self.call("cart")["total"], 286)

    def test_exactly_two_thousand_needs_one_approval(self):
        self.headers = self.account(city="Pune")
        self.add("D0559", 20)
        p = self.preview()
        self.assertNotIn("description", str(p))
        self.assertNotIn("address", p)
        self.assertFalse(p["requires_second_approval"])
        order = self.place(p)
        self.assertEqual((order["status"], order["total"]), ("PLACED", 2000))

    def test_second_approval_and_bad_retries(self):
        self.add(quantity=7)
        p = self.preview()
        self.place(p, str(uuid4()), status=409, code="APPROVAL_REJECTED")
        first = self.place(p)
        self.assertEqual((first["status"], first["total"]), ("AWAITING_SECOND", 2002))
        self.assertNotIn("order_id", first)
        self.assertEqual(first["expires_at"], p["expires_at"])
        self.place(p, status=409, code="APPROVAL_REJECTED")
        self.place(p, str(uuid4()), status=409, code="APPROVAL_REJECTED")
        self.assertEqual(self.count_orders(p), 0)
        order = self.place(p, first["second_challenge_id"])
        self.assertEqual(order["total"], 2002)
        self.place(p, first["second_challenge_id"], status=409, code="CONFIRMATION_UNAVAILABLE")
        self.assertEqual(self.count_orders(p), 1)

    def test_second_challenge_cannot_extend_expiry(self):
        self.add(quantity=7)
        p = self.preview()
        self.clock.return_value = self.start + timedelta(seconds=299)
        first = self.place(p)
        self.clock.return_value = self.start + timedelta(seconds=301)
        self.place(p, first["second_challenge_id"], status=409, code="CONFIRMATION_EXPIRED")
        self.assertEqual(self.count_orders(p), 0)

    def test_cart_edit_revokes_challenge(self):
        self.add(quantity=7)
        p = self.preview()
        first = self.place(p)
        self.add(action="set", quantity=1)
        self.place(p, first["second_challenge_id"], status=409, code="CONFIRMATION_UNAVAILABLE")
        self.assertEqual(self.count_orders(p), 0)

    def test_cross_user_operations_are_hidden(self):
        other = self.account()
        self.add()
        p = self.preview()
        self.place(p, headers=other, status=404, code="UNKNOWN_CONFIRMATION")
        path = "orders/" + self.place(p)["order_id"]
        self.call(path, headers=other, status=404, code="UNKNOWN_ORDER")
        self.call(path + "/cancel", {}, headers=other, status=404, code="UNKNOWN_ORDER")
        self.assertEqual(self.call(path)["status"], "PLACED")

    def test_registered_session_binding_and_address_privacy(self):
        login = {"email": f"{uuid4().hex}@example.com", "password": token_urlsafe(22)}
        data = dict(city="Bengaluru", diet="veg", allergens=[], address="Test residence", **login)
        t1 = self.call("auth/signup", data, status=201)["token"]
        self.headers = {"Authorization": "Bearer " + t1}
        self.add()
        self.call("orders/preview", {}, status=409, code="LOCATION_NEEDED")
        owner = select(UserSession.user_id).where(UserSession.token_hash == token_digest(t1))
        self.conn.execute(update(User).where(User.id == owner.scalar_subquery()).values(lat=12.9, lng=77.6))
        p = self.preview()
        self.assertNotIn("Test residence", str(p))
        t2 = self.call("auth/login", login)["token"]
        self.place(p, headers={"Authorization": "Bearer " + t2}, status=404, code="UNKNOWN_CONFIRMATION")
        self.conn.execute(update(User).where(User.id == owner.scalar_subquery()).values(address="New address"))
        self.place(p, status=409, code="STALE_PREVIEW")
        self.assertEqual(self.count_orders(p), 0)

    def test_price_and_restaurant_rechecked(self):
        self.add()
        p = self.preview()
        self.conn.execute(update(Dish).where(Dish.id == "D0452").values(price_paise=28601))
        self.place(p, status=409, code="PRICE_UNAVAILABLE")
        self.conn.execute(update(Dish).where(Dish.id == "D0452").values(price_paise=29500))
        self.place(p, status=409, code="STALE_PREVIEW")
        self.conn.execute(update(Restaurant).where(Restaurant.id == "R019").values(is_open=False))
        self.place(p, status=409, code="CLOSED")
        self.assertEqual(self.count_orders(p), 0)

    def test_new_allergen_or_profile_change_blocks_placement(self):
        self.add()
        p = self.preview()
        token = self.headers["Authorization"].split(" ")[1]
        owner = select(UserSession.user_id).where(UserSession.token_hash == token_digest(token))
        self.conn.execute(update(User).where(User.id == owner.scalar_subquery()).values(profile_version=2))
        self.place(p, status=409, code="STALE_PREVIEW")
        self.conn.execute(update(User).where(User.id == owner.scalar_subquery()).values(allergens=["soy"]))
        self.place(p, status=409, code="DIET_OR_ALLERGEN")
        self.assertEqual(self.count_orders(p), 0)

    def test_competing_previews_and_pending_chat(self):
        self.add()
        p, other = self.preview(), self.preview()
        session = self.conn.scalar(
            select(OrderConfirmation.session_id).where(OrderConfirmation.id == UUID(p["confirmation_id"]))
        )
        chat_id = uuid4()
        self.conn.execute(insert(Conversation).values(
            id=chat_id, session_id=session, pending_confirmation_id=UUID(p["confirmation_id"]),
            context={"pending_question": "confirm_order", "dish_ids": ["D0452"]},
            last_turn_id=1, updated_at=self.start,
        ))
        self.place(p)
        self.place(other, status=409, code="CONFIRMATION_UNAVAILABLE")
        self.assertEqual(self.count_orders(other), 0)
        chat = self.conn.execute(
            select(Conversation.context, Conversation.pending_confirmation_id).where(Conversation.id == chat_id)
        ).one()
        self.assertIsNone(chat.pending_confirmation_id)
        self.assertIsNone(chat.context["pending_question"])

    def test_receipt_and_history_survive_menu_changes(self):
        self.add()
        p = self.preview()
        order = self.place(p)
        self.conn.execute(update(Dish).where(Dish.id == "D0452").values(name="New name", price_paise=49900))
        self.clock.return_value = self.start + timedelta(seconds=106)
        path = "orders/" + order["order_id"]
        delivered = self.call(path)
        self.assertEqual(delivered["items"], order["items"])
        self.assertEqual(delivered["total"], 286)
        self.assertEqual([e["status"] for e in delivered["events"]],
                         ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"])
        self.assertEqual(self.call(path), delivered)
        self.call(path + "/cancel", {}, status=409, code="TOO_LATE_TO_CANCEL")

    def test_cancel_early_and_retry(self):
        for seconds in (1, 30):
            self.clock.return_value = self.start
            self.add()
            path = "orders/" + self.place(self.preview())["order_id"]
            self.clock.return_value = self.start + timedelta(seconds=seconds)
            cancelled = self.call(path + "/cancel", {})
            self.assertEqual(cancelled["status"], "CANCELLED")
            self.assertFalse(cancelled["can_cancel"])
            self.clock.return_value = self.start + timedelta(minutes=10)
            self.assertEqual(self.call(path + "/cancel", {}), cancelled)
            self.assertEqual(self.call(path), cancelled)

    def test_no_late_cancellation_even_if_worker_is_down(self):
        self.add()
        path = "orders/" + self.place(self.preview())["order_id"]
        self.clock.return_value = self.start + timedelta(seconds=45)
        self.call(path + "/cancel", {}, status=409, code="TOO_LATE_TO_CANCEL")
        self.assertEqual(self.call(path)["status"], "PREPARING")

    def test_failure_after_order_insert_rolls_back_everything(self):
        cart = self.add()
        p = self.preview()
        with patch("app.order_service.invalidate_previews", side_effect=RuntimeError("Simulated failure")):
            self.place(p, status=500)
        self.assertEqual(self.count_orders(p), 0)
        self.assertEqual(self.call("cart"), cart)
        self.assertEqual(self.place(p)["status"], "PLACED")

    def test_history_and_event_stream_are_private(self):
        self.add()
        placed = self.place(self.preview())
        path = f"orders/{placed['order_id']}"
        other = self.account()
        self.assertEqual(self.call("orders", headers=other), [])
        self.assertEqual(self.call("orders")[0]["order_id"], placed["order_id"])
        self.call(path + "/events", headers=other, status=404)
        self.call(path + "/cancel", {})
        response = self.client.get("/api/" + path + "/events", headers=self.headers)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("event: order", response.text)
        self.assertIn('"status":"CANCELLED"', response.text)
        self.assertNotIn("confirmation_id", response.text)

    def test_profile_edits_preserve_cart_constraints_and_ownership(self):
        other = self.account()
        data = {"city": "Mumbai", "diet": "jain", "budget": 150, "allergens": ["milk"]}
        self.add()
        edit = self.client.put("/api/auth/me", headers=self.headers, json=data)
        self.assertEqual(edit.status_code, 409)
        self.assertEqual(self.call("cart")["items"][0]["dish_id"], "D0452")
        changed = self.client.put("/api/auth/me", headers=other, json=data)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["allergens"], ["dairy"])
        self.assertEqual(self.call("auth/me")["city"], "Bengaluru")
        self.assertEqual(self.call("restaurants/picks", headers=other), [])
        data["budget"] = 300
        self.assertEqual(self.client.put("/api/auth/me", headers=other, json=data).status_code, 200)
        picks = self.call("restaurants/picks", headers=other)
        self.assertTrue(picks)
        for hit in picks:
            item = hit["best_match"]
            self.assertEqual(hit["city"], "Mumbai")
            self.assertTrue(item["jain_friendly"])
            self.assertLessEqual(item["price"], 300)
            self.assertNotIn("dairy", item["allergens"])
