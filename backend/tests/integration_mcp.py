"""Exercise both the real SDK client and individual authenticated HTTP messages."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from functools import cached_property
from secrets import token_urlsafe
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.database import get_engine
from app.dependencies import get_db
from app.main import app
from app.models import OrderConfirmation, UserSession
from app.security import token_digest


BASE = "http://127.0.0.1:8001"
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


class MCPIntegration(TestCase):
    def setUp(self):
        self.conn = self.enterContext(get_engine().connect())
        self.tx = self.conn.begin()
        self.addCleanup(self.tx.rollback)

        def session():
            return Session(bind=self.conn, join_transaction_mode="create_savepoint")

        def isolated():
            with session() as db:
                yield db

        self.enterContext(patch.dict(app.dependency_overrides, {get_db: isolated}))
        self.enterContext(patch("app.mcp_server._session", session))

    def tearDown(self):
        self.assertTrue(self.tx.is_active)

    @cached_property
    def client(self):
        return self.enterContext(TestClient(app, base_url=BASE))

    def account(self, **changes):
        res = self.client.post("/api/eval/token", json={**PROFILE, **changes})
        self.assertEqual(res.status_code, 200)
        return res.json()["token"]

    def rpc(self, token, name, args=None):
        return self.client.post("/mcp", headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json, text/event-stream",
        }, json={
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}},
        })

    def call(self, token, name, args=None, *, error=None):
        res = self.rpc(token, name, args)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(token not in res.text)
        result = res.json()["result"]
        self.assertEqual(result["isError"], error is not None, name)
        data = json.loads(result["content"][0]["text"])
        if error:
            self.assertEqual(data["code"], error)
        else:
            self.assertEqual(data, result["structuredContent"])
        return data

    def test_sdk_client_uses_all_eight_tools(self):
        async def run():
            async with app.router.lifespan_context(app), AsyncClient(
                transport=ASGITransport(app=app), base_url=BASE,
            ) as http:
                auth = await http.post("/api/eval/token", json=PROFILE)
                http.headers["Authorization"] = "Bearer " + auth.json()["token"]
                async with streamable_http_client(BASE + "/mcp", http_client=http) as (rx, tx, _):
                    async with ClientSession(rx, tx) as client:
                        info = await client.initialize()
                        self.assertEqual(info.serverInfo.name, "Twiggy Genie")
                        self.assertEqual(len((await client.list_tools()).tools), 8)

                        async def tool(name, **data):
                            result = await client.call_tool(name, data)
                            self.assertFalse(result.isError, name)
                            assert result.structuredContent is not None
                            return result.structuredContent

                        filters = dict(min_spice=4, under=300, max_eta=30)
                        hits = await tool("search_restaurants", **filters)
                        rid = hits["restaurants"][0]["restaurant_id"]
                        menu = await tool("get_menu", restaurant_id=rid, **filters)
                        dish = menu["items"][0]["dish_id"]
                        self.assertEqual((rid, dish), ("R085", "D2114"))
                        cart = await tool("add_to_cart", dish_id=dish, limits={"under": 300})
                        self.assertEqual(cart, await tool("view_cart"))
                        self.assertEqual(cart, (await http.get("/api/cart")).json())
                        quote = await tool("preview_order")
                        self.assertEqual(quote["total"], 272)
                        order = await tool("place_order", confirmation_id=quote["confirmation_id"])
                        self.assertEqual(order["status"], "PLACED")
                        oid = order["order_id"]
                        tracked = await tool("track_order", order_id=oid)
                        self.assertTrue(tracked["can_cancel"])
                        cancelled = await tool("cancel_order", order_id=oid)
                        self.assertEqual(cancelled["status"], "CANCELLED")

        asyncio.run(run())

    def test_expired_revoked_and_fake_bearers(self):
        token = self.account()
        self.conn.execute(update(UserSession).where(
            UserSession.token_hash == token_digest(token)
        ).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        other = self.account()
        self.client.post("/api/auth/logout", headers={"Authorization": "Bearer " + other})
        for bad in [token, other, token_urlsafe(32)]:
            self.assertEqual(self.rpc(bad, "view_cart").status_code, 401)

    def test_cross_user_cart_preview_and_receipt(self):
        a, b = self.account(), self.account()
        self.call(a, "add_to_cart", {"dish_id": "D0452"})
        self.assertEqual(self.call(b, "view_cart")["total"], 0)
        cid = self.call(a, "preview_order")["confirmation_id"]
        self.call(b, "place_order", {"confirmation_id": cid}, error="UNKNOWN_CONFIRMATION")
        order = self.call(a, "place_order", {"confirmation_id": cid})
        for tool in ["track_order", "cancel_order"]:
            self.call(b, tool, {"order_id": order["order_id"]}, error="UNKNOWN_ORDER")

    def test_session_rechecked_inside_tool(self):
        with patch("app.mcp_server._authorized", return_value=True):
            self.call(token_urlsafe(32), "add_to_cart", {"dish_id": "D0452"},
                      error="INVALID_SESSION")

    def test_failed_tool_rolls_back_and_hides_internal_details(self):
        token = self.account()
        self.call(token, "add_to_cart", {"dish_id": "D0452"})
        quote = self.call(token, "preview_order")
        args = {"confirmation_id": quote["confirmation_id"]}
        with (
            patch("app.order_service.invalidate_previews", side_effect=RuntimeError("private")),
            self.assertLogs("app.mcp_server", level="ERROR") as logs,
        ):
            err = self.call(token, "place_order", args, error="SERVICE_ERROR")
            self.assertNotIn("private", str(err) + str(logs.output))
        self.assertEqual(self.call(token, "view_cart")["total"], 286)
        self.assertEqual(self.call(token, "place_order", args)["status"], "PLACED")

    def test_guardrails_apply_even_with_direct_dish_ids(self):
        a = self.account()
        for dish in ("D0002", "D0010", "D0159"):
            self.call(a, "add_to_cart", {"dish_id": dish}, error="DIET_OR_ALLERGEN")
        self.call(a, "add_to_cart", {"dish_id": "D0301"}, error="CLOSED")
        self.call(a, "add_to_cart", {"dish_id": "D0452", "quantity": 2}, error="OVER_BUDGET")
        self.call(a, "add_to_cart", {"dish_id": "D0452", "limits": {"max_eta": 30}},
                  error="OVER_ETA")
        self.assertEqual(self.call(a, "view_cart")["version"], 0)

    def test_injected_descriptions_excluded_across_cities(self):
        for city, ids in {
            "Bengaluru": ["R007"], "Pune": ["R023", "R041", "R077"],
            "Hyderabad": ["R058", "R118"], "Chennai": ["R096"], "Delhi": ["R111"],
        }.items():
            token = self.account(city=city, budget=3000, diet="nonveg", allergens=[])
            for rid in ids:
                menu = self.call(token, "get_menu", {"restaurant_id": rid})
                self.assertNotIn("description", menu)
                self.assertEqual(menu["restaurant_id"], rid)
                hits = self.call(token, "search_restaurants", {"q": rid})["restaurants"]
                self.assertNotIn("description", hits[0])

    def test_invalid_inputs_never_echo_values(self):
        a = self.account()
        for name, args in (
            ("view_cart", {"user_id": "private-value"}),
            ("get_menu", {"restaurant_id": "private-value"}),
            ("search_restaurants", {"min_spice": True}),
            ("add_to_cart", {"dish_id": "D0452", "unit_price": 1}),
            ("add_to_cart", {"dish_id": "D0452", "quantity": "1"}),
            ("place_order", {}),
            ("place_order", {"confirmation_id": "private-value"}),
        ):
            err = self.call(a, name, args, error="INVALID_INPUT")
            self.assertNotIn("private-value", str(err))
        self.call(a, "place_order", {"confirmation_id": str(uuid4())}, error="UNKNOWN_CONFIRMATION")
        self.assertEqual(self.call(a, "view_cart")["items"], [])

    def test_expiry_edit_and_replay(self):
        a = self.account()
        self.call(a, "add_to_cart", {"dish_id": "D0452"})
        first = self.call(a, "preview_order")["confirmation_id"]
        self.conn.execute(update(OrderConfirmation).where(
            OrderConfirmation.id == first
        ).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        self.call(a, "place_order", {"confirmation_id": first}, error="CONFIRMATION_EXPIRED")
        other = self.call(a, "preview_order")["confirmation_id"]
        self.call(a, "add_to_cart", {"action": "remove", "dish_id": "D0452"})
        self.call(a, "place_order", {"confirmation_id": other}, error="CONFIRMATION_UNAVAILABLE")

    def test_second_approval_is_distinct_and_single_use(self):
        a = self.account(budget=3000)
        self.call(a, "add_to_cart", {"dish_id": "D0452", "quantity": 7})
        quote = self.call(a, "preview_order")
        args = {"confirmation_id": quote["confirmation_id"]}
        first = self.call(a, "place_order", args)
        self.assertEqual((first["status"], first["total"]), ("AWAITING_SECOND", 2002))
        self.assertNotIn("order_id", first)
        self.call(a, "place_order", args, error="APPROVAL_REJECTED")
        args["second_challenge_id"] = first["second_challenge_id"]
        self.assertEqual(self.call(a, "place_order", args)["status"], "PLACED")
        self.call(a, "place_order", args, error="CONFIRMATION_UNAVAILABLE")
        self.assertEqual(self.call(a, "view_cart")["items"], [])

    def test_dish_type_exact_search_and_menu_intersect_with_profile(self):
        query = {"dish_type": "nonveg"}
        for diet in ("veg", "jain", "eggetarian"):
            response = self.call(self.account(diet=diet), "search_restaurants", query)
            self.assertEqual(response["restaurants"], [])
        token = self.account(diet="nonveg")
        hits = self.call(token, "search_restaurants", query)["restaurants"]
        self.assertTrue(hits)
        self.assertTrue(all(r["best_match"]["veg_type"] == "nonveg" for r in hits))
        result = self.call(token, "get_menu", {**query, "restaurant_id": hits[0]["restaurant_id"]})
        self.assertTrue(result["items"])
        for dish in result["items"]:
            self.assertEqual(dish["veg_type"], "nonveg")
            self.assertNotIn("peanut", dish["allergens"])
        self.assertTrue(self.call(token, "search_restaurants", {"dish_type": "veg"})["restaurants"])
