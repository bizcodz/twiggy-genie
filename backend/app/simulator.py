import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from .database import get_engine
from .dependencies import get_db
from .models import Order


# Demo offsets from placement. The quoted delivery ETA remains in real minutes.
STEPS = {
    "PLACED": ("ACCEPTED", 15),
    "ACCEPTED": ("PREPARING", 45),
    "PREPARING": ("OUT_FOR_DELIVERY", 75),
    "OUT_FOR_DELIVERY": ("DELIVERED", 105),
}


def advance_order(order: Order, now: datetime) -> None:
    """Append all scheduled events missed since the last observation or restart."""
    while order.status in STEPS:
        target, seconds = STEPS[order.status]
        due = order.placed_at + timedelta(seconds=seconds)
        if due > now:
            break
        order.transition_to(target, due)


def run_tick(db: Session, now: datetime, *, batch_size: int = 100) -> bool:
    # Only lock orders ready to advance. Otherwise the same first batch would
    # occupy every slot while waiting for its next transition.
    due = or_(*(
        and_(Order.status == status, Order.placed_at <= now - timedelta(seconds=seconds))
        for status, (_, seconds) in STEPS.items()
    ))
    active = db.scalars(
        select(Order).where(due)
        .order_by(Order.placed_at, Order.id).limit(batch_size)
        .with_for_update(skip_locked=True)
        .options(selectinload(Order.events))
        .execution_options(populate_existing=True)
    ).all()
    for order in active:
        advance_order(order, now)
    # Future transitions and rows locked by trackers also need another tick.
    pending = Order.status.in_(list(STEPS))
    return bool(active) or db.scalar(select(Order.id).where(pending).limit(1)) is not None


def _tick() -> bool:
    with Session(get_engine()) as db, db.begin():
        return run_tick(db, datetime.now(UTC))


async def _worker(wake: asyncio.Event) -> None:
    while True:
        wake.clear()
        try:
            active = await asyncio.to_thread(_tick)
        except (SQLAlchemyError, ValueError, OSError) as exc:
            logging.getLogger(__name__).warning("Order simulator retry after %s", type(exc).__name__)
            await asyncio.sleep(5)
            continue
        if active:
            await asyncio.sleep(2)
        else:
            await wake.wait()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_db in app.dependency_overrides or not os.getenv("DATABASE_URL"):
        yield
        return

    wake = asyncio.Event()
    loop = asyncio.get_running_loop()
    app.state.notify_order = lambda: loop.call_soon_threadsafe(wake.set)
    worker = asyncio.create_task(_worker(wake))
    try:
        yield
    finally:
        del app.state.notify_order
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
