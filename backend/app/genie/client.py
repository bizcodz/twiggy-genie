"""Genie's only commerce interface is the authenticated MCP endpoint."""

import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent


Emit = Callable[[str, dict], None]


class ToolFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def summary(name: str, data: dict) -> str:
    if name == "search_restaurants":
        count = len(data["restaurants"])
        return f"{count} matching restaurant{'s' if count != 1 else ''}"
    if name == "get_menu":
        count = len(data["items"])
        return f"{count} eligible dish{'es' if count != 1 else ''}"
    if "status" in data:
        return data["status"].replace("_", " ").title()
    count = sum(i["quantity"] for i in data["items"])
    if not count:
        return "Empty cart"
    return f"{count} portion{'s' if count != 1 else ''} · ₹{data['total']:,}"


class Tools:
    def __init__(self, session: ClientSession, emit: Emit):
        self.session = session
        self.emit = emit
        self.trace: list[dict] = []

    async def call(self, name: str, **arguments) -> dict:
        self.emit("tool_start", {"tool": name})
        start = perf_counter()
        result = await self.session.call_tool(name, arguments)
        data = result.structuredContent
        if result.isError or data is None:
            content = result.content[0] if result.content else None
            code = "SERVICE_ERROR"
            if isinstance(content, TextContent):
                try:
                    code = json.loads(content.text)["code"]
                except (KeyError, ValueError, TypeError):
                    pass
            description = code
        else:
            description = summary(name, data)
        event = {
            "tool": name, "ok": not result.isError and data is not None,
            "summary": description, "ms": round((perf_counter() - start) * 1000),
        }
        self.trace.append(event)
        self.emit("tool_end", event)
        if result.isError or data is None:
            raise ToolFailure(description)
        return data


@asynccontextmanager
async def connect(app: FastAPI, authorization: str, emit: Emit):
    # Always route in-process to this app. Never forward a bearer to a client-supplied URL.
    url = "http://127.0.0.1:8001/mcp"
    async with AsyncClient(
        transport=ASGITransport(app=app), headers={"Authorization": authorization},
        trust_env=False,
    ) as http:
        async with streamable_http_client(url, http_client=http) as (rx, tx, _):
            async with ClientSession(rx, tx) as session:
                await session.initialize()
                yield Tools(session, emit)
