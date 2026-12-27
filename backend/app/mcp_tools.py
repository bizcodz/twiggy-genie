"""Typed MCP contracts over the existing synchronous commerce services."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from mcp.types import Tool, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from .cart_rules import CartChange
from .cart_service import CartView, add_to_cart, view_cart
from .catalog import Filters, Menu, SearchHit, get_menu, search_restaurants
from .models import User, UserSession
from .order_schemas import OrderView, Placement, Preview, SecondApproval
from .order_service import cancel_order, place_order, preview_order, track_order


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MenuQuery(Filters):
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")


class OrderQuery(NoArguments):
    order_id: UUID


class SearchResults(BaseModel):
    restaurants: list[SearchHit]


@dataclass(frozen=True)
class Operation:
    tool: Tool
    invoke: Callable[[Session, User, UserSession, dict[str, Any]], BaseModel]


class InvalidArguments(ValueError):
    pass


def operation[T: BaseModel](
    name: str,
    description: str,
    inputs: type[T],
    outputs: Any,
    handler: Callable[[Session, User, UserSession, T], BaseModel],
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
) -> Operation:
    adapter: TypeAdapter[Any] = TypeAdapter(outputs)
    # Both branches of place_order are objects. MCP requires an object root.
    schema = {"type": "object", **adapter.json_schema(mode="serialization")}
    tool = Tool(
        name=name, description=description,
        inputSchema=inputs.model_json_schema(), outputSchema=schema,
        annotations=ToolAnnotations(
            readOnlyHint=read_only, destructiveHint=destructive,
            idempotentHint=read_only or idempotent, openWorldHint=False,
        ),
    )

    def invoke(db: Session, user: User, session: UserSession, data: dict[str, Any]) -> BaseModel:
        try:
            # Strict JSON permits UUID strings but rejects booleans and strings as numbers.
            args = inputs.model_validate_json(json.dumps(data), strict=True)
        except ValidationError as exc:
            error = exc.errors(include_input=False, include_context=False)[0]
            field = next(iter(error["loc"]), None)
            label = field if field in inputs.model_fields else "arguments"
            raise InvalidArguments(f"Check {label} against the {name} input schema") from None

        value = handler(db, user, session, args)
        return adapter.validate_python(value, strict=True)

    return Operation(tool, invoke)


FILTERS = (
    "Apply the signed-in profile and city. q matches names, IDs or cuisine. "
    "Use dish_type for an exact veg, egg or nonveg request. Diet sets permitted foods. "
    "Set dish_only for dish names or IDs. sort_by accepts eta, price or rating. "
    "Use under for a strict INR limit, min_price and max_price for inclusive per-dish INR bounds, "
    "max_eta in minutes and exclude for additional allergens."
)

OPERATIONS = (
    operation(
        "search_restaurants", "Find open restaurants ranked by matching dish ETA. " + FILTERS,
        Filters, SearchResults,
        lambda db, u, s, q: SearchResults(restaurants=search_restaurants(db, u, q)),
        read_only=True,
    ),
    operation(
        "get_menu", "List eligible dishes for a restaurant_id. Use dish_id for edits. " + FILTERS,
        MenuQuery, Menu, lambda db, u, s, q: get_menu(db, u, q.restaurant_id, q),
        read_only=True,
    ),
    operation(
        "add_to_cart",
        "Add a dish_id (default quantity 1), set quantity, replace with replacement_id, "
        "remove or clear. Send expected_version from view_cart. Pass temporary restrictions "
        "in limits, including under, max_total, max_eta, diet and exclude. Ask before clearing.",
        CartChange, CartView, lambda db, u, s, q: add_to_cart(db, u, q), destructive=True,
    ),
    operation(
        "view_cart", "Read the current cart, whole-rupee total, limits, ETA and version.",
        NoArguments, CartView, lambda db, u, s, q: view_cart(db, u), read_only=True,
    ),
    operation(
        "preview_order",
        "Create a five-minute quote. Show items, destination city, total and ETA. "
        "Wait for a new explicit yes before using the confirmation_id.",
        NoArguments, Preview, lambda db, u, s, q: preview_order(db, u, s),
    ),
    operation(
        "place_order",
        "After explicit approval, submit the current confirmation_id once. "
        "AWAITING_SECOND means no order exists. Show the total again and wait for a "
        "separate yes before sending the original ID together with second_challenge_id.",
        Placement, OrderView | SecondApproval, lambda db, u, s, q: place_order(db, u, s, q),
        destructive=True,
    ),
    operation(
        "track_order", "Read the signed-in user's receipt, status and delivery timeline.",
        OrderQuery, OrderView, lambda db, u, s, q: track_order(db, u, q.order_id),
        read_only=True,
    ),
    operation(
        "cancel_order", "Cancel only on the user's request, while PLACED or ACCEPTED.",
        OrderQuery, OrderView, lambda db, u, s, q: cancel_order(db, u, q.order_id),
        destructive=True, idempotent=True,
    ),
)

TOOLS = {op.tool.name: op for op in OPERATIONS}
