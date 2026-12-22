import asyncio
import logging
from datetime import datetime, timedelta

import sqlalchemy as sa
from asyncpg import PostgresError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.models import STATUSES, Order, OrderStatusHistory
from app.schemas.orders import StatusEvent
from app.services.delivery import clock

STEPS = STATUSES[:5]
CANCELLABLE = {"PLACED", "ACCEPTED"}


def event_view(row: OrderStatusHistory) -> StatusEvent:
    return StatusEvent(
        order_id=row.order_id,
        previous_status=row.previous_status,
        status=row.new_status,
        timestamp=row.created_at,
    )


def transition(db, order, status, instant) -> StatusEvent:
    event = OrderStatusHistory(
        order_id=order.id,
        previous_status=order.status,
        new_status=status,
        created_at=instant,
    )
    db.add(event)
    order.status = status
    order.updated_at = instant
    flag_modified(order, "updated_at")
    return event_view(event)


def advance(
    db: AsyncSession, order: Order, now: datetime, settings: Settings
) -> list[StatusEvent]:
    events = []
    if order.status in ("CANCELLED", "DELIVERED"):
        return events
    for i in range(STEPS.index(order.status), len(STEPS) - 1):
        due = order.created_at + timedelta(seconds=settings.order_transition_seconds[i])
        if due > now:
            break
        events.append(transition(db, order, STEPS[i + 1], max(due, order.updated_at)))
    return events


async def run_due(
    engine: AsyncEngine, settings: Settings, now: datetime
) -> list[StatusEvent]:
    due = sa.or_(
        *(
            sa.and_(
                Order.status == status,
                Order.created_at <= now - timedelta(seconds=seconds),
            )
            for status, seconds in zip(
                STEPS[:-1], settings.order_transition_seconds, strict=True
            )
        )
    )
    stmt = (
        sa.select(Order)
        .where(due)
        .order_by(Order.created_at, Order.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    events = []
    async with AsyncSession(engine) as db, db.begin():
        for order in await db.scalars(stmt):
            events.extend(advance(db, order, now, settings))
    return events


async def worker(engine, settings):
    while True:
        try:
            await run_due(engine, settings, clock())
        except (sa.exc.SQLAlchemyError, PostgresError, OSError):
            logging.getLogger("twiggy").warning('{"event":"order_poll_failed"}')
        await asyncio.sleep(settings.order_poll_seconds)
