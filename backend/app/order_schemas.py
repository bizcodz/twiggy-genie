from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .cart_service import CartView


class Preview(CartView):
    confirmation_id: UUID
    expires_at: datetime
    city: str


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: UUID
    second_challenge_id: UUID | None = None


class SecondApproval(BaseModel):
    status: Literal["AWAITING_SECOND"] = "AWAITING_SECOND"
    confirmation_id: UUID
    second_challenge_id: UUID
    expires_at: datetime
    total: int
    currency: Literal["INR"] = "INR"


OrderStatus = Literal[
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]


class ReceiptLine(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    subtotal: int


class StatusEvent(BaseModel):
    sequence: int
    status: OrderStatus
    occurred_at: datetime


class OrderView(BaseModel):
    order_id: UUID
    restaurant_id: str
    status: OrderStatus
    items: list[ReceiptLine]
    total: int
    currency: Literal["INR"] = "INR"
    eta_minutes: int
    placed_at: datetime
    can_cancel: bool
    events: list[StatusEvent]
