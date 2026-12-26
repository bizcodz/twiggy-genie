import json
import os
from collections import deque
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.genie import llm
from app.genie.language import parse
from app.main import app


class PlannerTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, GROQ_API_KEY="test-only"))
        self.enterContext(patch.object(llm, "WINDOW", deque()))
        self.prediction = dict(intent="recommend", dish="masala dosa", cuisine="", spice="mild",
                               diet=None, exclude=[], under_rupees=0, max_rupees=0, minutes=0)

    async def predict(self, handler):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(llm, "AsyncClient", return_value=client):
            return await llm.interpret("A crisp savoury crepe")

    def reply(self, **extra):
        data = json.dumps({**self.prediction, **extra})
        return httpx.Response(200, json={"choices": [
            {"message": {"content": data}, "finish_reason": "stop"},
        ]})

    async def test_request_contains_only_prompt_message_and_schema(self):
        def handler(request):
            self.assertEqual(str(request.url), llm.URL)
            body = json.loads(request.content)
            self.assertEqual(body["model"], llm.MODEL)
            self.assertEqual(body["messages"], [
                {"role": "system", "content": llm.PROMPT},
                {"role": "user", "content": "A crisp savoury crepe"},
            ])
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            self.assertEqual(request.headers["authorization"], "Bearer test-only")
            return self.reply()

        answer = await self.predict(handler)
        assert answer
        self.assertEqual(answer.dish, "masala dosa")
        plan = parse("spicy under ₹300")
        llm.refine(plan, answer)
        self.assertEqual(plan.filters, {"min_spice": 4})
        self.assertEqual(plan.limits.under, 300)

    async def test_invalid_output_and_downstream_failures(self):
        def timed_out(request):
            raise httpx.ReadTimeout("timeout")

        for handler in (
            timed_out, lambda _: httpx.Response(429), lambda _: httpx.Response(200, text="invalid"),
            lambda _: self.reply(intent="place_order"), lambda _: self.reply(confirmation_id="invalid"),
            lambda _: self.reply(dish="unlisted"), lambda _: self.reply(minutes=-1),
            lambda _: self.reply(under_rupees=True),
        ):
            self.assertIsNone(await self.predict(handler))

    async def test_capabilities_and_sensitive_input(self):
        client = TestClient(app)
        with patch.object(llm, "AsyncClient") as provider:
            self.assertEqual(client.get("/api/genie/capabilities").json(), {"ai_available": True})
            for message in ["me@example.com", "Bearer sample", "My address is private"]:
                self.assertIsNone(await llm.interpret(message))
            with patch.dict(os.environ, GROQ_API_KEY=""):
                self.assertEqual(client.get("/api/genie/capabilities").json(), {"ai_available": False})
                self.assertIsNone(await llm.interpret("find lunch"))
            provider.assert_not_called()

    async def test_local_request_budget(self):
        with patch.object(llm, "monotonic", return_value=0):
            self.assertTrue(all(llm.capacity() for _ in range(8)))
            self.assertFalse(llm.capacity())
        with patch.object(llm, "monotonic", return_value=61):
            self.assertTrue(llm.capacity())
