"""Reserve and finish a chat turn in short, separate database transactions."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Conversation, Order, OrderItem, OrderConfirmation, User, UserSession


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    use_ai: bool = Field(default=False, strict=True)
    message: str = Field(min_length=1, max_length=500)
    conversation_id: UUID | None = None
    turn_id: int = Field(default=1, ge=1, le=2_147_483_647, strict=True)


AIStatus = Literal["local", "groq", "fallback"]


class Reply(BaseModel):
    language: Literal["en", "hinglish"] = "en"
    planner: AIStatus = "local"
    selection_only: bool = False
    conversation_id: UUID
    turn_id: int
    status: Literal["chat", "clarify", "options", "preview", "confirm_again", "cart",
                    "declined", "order", "blocked", "error"]
    message: str
    cart: dict | None = None
    preview: dict | None = None
    order: dict | None = None
    options: list[dict] = Field(default_factory=list)
    pick_index: int | None = None
    option_prompt: str = ""
    separate_cart: bool = False
    can_swap: bool = False
    has_more: bool = False
    trace: list[dict] = Field(default_factory=list)


@dataclass
class Turn:
    id: UUID
    number: int
    session_id: UUID
    budget: int
    previous: dict
    pending: UUID | None
    planner: AIStatus = "local"
    lease: str = field(default_factory=lambda: uuid4().hex)
    context: dict = field(default_factory=dict)
    confirmation: UUID | None = None
    cart: dict | None = None

    profile_diet: str = "nonveg"
    usual: tuple[str, str] | None = None

    def reply(self, status, message, **extra) -> Reply:
        return Reply(
            conversation_id=self.id, turn_id=self.number, status=status,
            language="hinglish" if self.context.get("hinglish") else "en",
            message=message, cart=self.cart, planner=self.planner, **extra,
        )


def locked(db: Session, chat_id: UUID, session_id: UUID) -> Conversation:
    chat = db.scalar(select(Conversation).where(
        Conversation.id == chat_id, Conversation.session_id == session_id,
    ).with_for_update().execution_options(populate_existing=True))
    if chat is None:
        raise HTTPException(404, "Conversation not found")
    return chat


def wants_usual(text: str) -> bool:
    return text.lower().strip(" .!?") in {
        "my usual", "the usual", "order my usual", "what's my usual", "get me my usual",
        "what did i order last time", "same as last time", "last order again", "mera usual",
        "pichli baar wala", "wahi dobara",
    }


def reserve(db: Session, identity: tuple[User, UserSession], body: Message) -> Turn:
    user, session = identity
    now = datetime.now(UTC)
    if body.conversation_id:
        chat = locked(db, body.conversation_id, session.id)
    else:
        chat = Conversation.start(session.id, now)
        db.add(chat)
        db.flush()
    if chat.context.get("lease") and now - chat.updated_at < timedelta(seconds=90):
        raise HTTPException(409, "A reply is already in progress")
    try:
        chat.check_turn(body.turn_id)
    except ValueError as exc:
        raise HTTPException(409, "Duplicate or out-of-order turn") from exc

    turn = Turn(chat.id, body.turn_id, session.id, user.budget_paise // 100,
                chat.context, chat.pending_confirmation_id, profile_diet=user.diet)
    if wants_usual(body.message):
        # Only a reference to the most recent delivered dish. Re-read live terms via MCP.
        last_item = db.execute(
            select(Order.restaurant_id, OrderItem.dish_id)
            .join(OrderItem, OrderItem.order_id == Order.id)
            .where(Order.user_id == user.id, Order.status == "DELIVERED")
            .order_by(Order.placed_at.desc(), Order.id.desc(), OrderItem.quantity.desc(),
                      OrderItem.dish_id).limit(1)
        ).first()
        if last_item:
            turn.usual = (last_item.restaurant_id, last_item.dish_id)
    if last := chat.context.get("order_id"):
        turn.context["order_id"] = last
    # Never hold this row lock across an MCP call. A cart edit can invalidate
    # other previews. A crashed worker leaves no authority to place an order.
    chat.pending_confirmation_id = None
    chat.context = {"lease": turn.lease, **turn.context}
    chat.updated_at = now
    db.commit()
    return turn


def finish(db: Session, turn: Turn, reply: Reply) -> Reply:
    # Follow checkout's lock order: confirmation before conversation.
    preview = None
    if turn.confirmation:
        preview = db.scalar(select(OrderConfirmation).where(
            OrderConfirmation.id == turn.confirmation,
            OrderConfirmation.session_id == turn.session_id,
        ).with_for_update(read=True))
    chat = locked(db, turn.id, turn.session_id)
    if chat.context.get("lease") != turn.lease:
        raise HTTPException(409, "Turn superseded")
    now = datetime.now(UTC)
    if turn.confirmation:
        required = "AWAITING_SECOND" if reply.status == "confirm_again" else "PENDING"
        if not preview or preview.state != required or now >= preview.expires_at:
            preview = None
            turn.context.clear()
            reply = turn.reply("blocked", "That quote changed. Please ask for a fresh preview.",
                               trace=reply.trace)
    chat.remember(
        turn.number, now, dish_ids=[i["dish_id"] for i in (reply.cart or {}).get("items", [])],
        question=turn.context.get("question"), confirmation=preview,
    )
    chat.context = {**chat.context, **turn.context}
    db.commit()
    return reply
