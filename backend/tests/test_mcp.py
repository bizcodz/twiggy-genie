from contextlib import nullcontext
from secrets import token_urlsafe
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.dependencies import get_db
from app.main import app


class TransportTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(app.dependency_overrides, {get_db: lambda: None}))
        self.auth = self.enterContext(patch("app.mcp_server._authorized", return_value=True))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8001"))
        self.auth_header = "Bearer " + token_urlsafe(32)
        self.headers = {
            "Authorization": self.auth_header,
            "Accept": "application/json, text/event-stream",
        }
        self.listing = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    def test_auth_before_discovery_and_streams(self):
        for verb in ("POST", "GET", "DELETE"):
            res = self.client.request(verb, "/mcp", json=self.listing)
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res.headers["www-authenticate"], "Bearer")
        duplicate = [("Authorization", self.auth_header)] * 2
        self.assertEqual(self.client.post("/mcp", headers=duplicate).status_code, 401)
        self.auth.assert_not_called()

    def test_untrusted_origin_and_host(self):
        for key, value, status in (
            ("Origin", "https://shop.invalid", 403),
            ("Origin", "null", 403),
            ("Host", "shop.invalid", 421),
        ):
            log = self.assertLogs("mcp.server.transport_security") if key == "Host" else nullcontext()
            with log:
                res = self.client.post("/mcp", headers={**self.headers, key: value}, json=self.listing)
            self.assertEqual(res.status_code, status)

    def test_eight_typed_tools_at_exact_path(self):
        res = self.client.post("/mcp", json=self.listing, headers=self.headers, follow_redirects=False)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["cache-control"], "no-store")
        self.assertNotIn("mcp-session-id", res.headers)
        tools = res.json()["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], [
            "search_restaurants", "get_menu", "add_to_cart", "view_cart",
            "preview_order", "place_order", "track_order", "cancel_order",
        ])
        for tool in tools:
            for key in ("inputSchema", "outputSchema"):
                self.assertEqual(tool[key]["type"], "object")
                Draft202012Validator.check_schema(tool[key])
            self.assertFalse(tool["inputSchema"]["additionalProperties"])
            self.assertTrue({"user_id", "token"}.isdisjoint(tool["inputSchema"]["properties"]))
        self.assertIn("confirmation_id", tools[5]["inputSchema"]["required"])

    def test_notification_and_optional_get_stream(self):
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        res = self.client.post("/mcp", json=note, headers=self.headers)
        self.assertEqual(res.status_code, 202)
        res = self.client.get("/mcp", headers=self.headers)
        self.assertEqual((res.status_code, res.headers["allow"]), (405, "POST"))

    def test_reject_oversized_requests(self):
        res = self.client.post("/mcp", json={**self.listing, "padding": "a" * 65536},
                               headers=self.headers)
        self.assertEqual(res.status_code, 413)

    def test_database_failure_is_private(self):
        self.auth.side_effect = RuntimeError("private database detail")
        with self.assertLogs("app.mcp_server", level="ERROR") as logs:
            res = self.client.post("/mcp", json=self.listing, headers=self.headers)
        self.assertEqual(res.status_code, 503)
        self.assertNotIn("private", res.text)
        self.assertNotIn("private", str(logs.output))
