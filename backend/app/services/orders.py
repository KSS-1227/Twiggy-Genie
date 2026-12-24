from datetime import timedelta
from math import ceil
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.money import to_rupees
from app.models import STATUSES, Order
from app.schemas.orders import History, OrderView, PurchasedItem
from app.services.lifecycle import CANCELLABLE, advance, event_view, transition

MESSAGES = {
    "EMPTY_CART": "Add an eligible dish before requesting a preview.",
    "CONFIRMATION_REQUIRED": "Supply the confirmation ID from a current preview.",
    "INVALID_CONFIRMATION": "Request a new order preview.",
    "CONFIRMATION_EXPIRED": "The preview expired. Request a new one.",
    "CONFIRMATION_ALREADY_USED": "This preview has already been used.",
    "EXTRA_CONFIRMATION_REQUIRED": "Acknowledge the exact preview total before placement.",
    "TOTAL_MISMATCH": "The acknowledgement must match the verified total.",
    "CART_CHANGED": "The cart changed. Request a new preview.",
    "PRICE_CHANGED": "Prices changed. Review a new preview.",
    "DELIVERY_DETAILS_CHANGED": "The delivery destination changed. Request a new preview.",
    "DELIVERY_ADDRESS_REQUIRED": "Add a default delivery address before checkout.",
    "DELIVERY_LOCATION_REQUIRED": "Add delivery coordinates or select a saved address with a location so Genie can estimate delivery.",
    "ORDER_NOT_FOUND": "Order not found.",
    "ORDER_NOT_CANCELLABLE": "Cancellation is only available before preparation.",
    "ORDER_ALREADY_CANCELLED": "This order has already been cancelled.",
    "CHECKOUT_VALIDATION_FAILED": "Check your profile, delivery address and cart, then request a new preview.",
}


class OrderError(Exception):
    def __init__(self, code, status=409):
        self.code = code
        self.status = status
        super().__init__(MESSAGES[code])


def owned_orders(uid):
    return (
        sa.select(Order)
        .where(Order.user_id == uid)
        .with_for_update(read=True)
        .options(selectinload(Order.items), selectinload(Order.events))
    )


def present(order: Order, now, settings) -> OrderView:
    timeline = sorted(
        order.events, key=lambda e: (e.created_at, STATUSES.index(e.new_status))
    )
    items = [
        PurchasedItem(
            dish_id=i.dish_id,
            dish_name=i.dish_name,
            quantity=i.quantity,
            unit_price=to_rupees(i.unit_price_paise),
            line_total=to_rupees(i.line_total_paise),
            **i.diet_snapshot,
        )
        for i in sorted(order.items, key=lambda i: i.dish_id)
    ]
    return OrderView(
        order_id=order.id,
        reference=order.reference,
        restaurant=order.restaurant_snapshot,
        items=items,
        subtotal=to_rupees(order.subtotal_paise),
        delivery_fee=to_rupees(order.delivery_paise),
        total=to_rupees(order.total_paise),
        status=order.status,
        timeline=[event_view(e) for e in timeline],
        delivery_destination=order.address_snapshot,
        estimated_delivery_at=order.estimated_delivery_at,
        estimated_delivery_minutes=(order.estimated_delivery_at - order.created_at)
        // timedelta(minutes=1),
        can_cancel=order.status in CANCELLABLE
        and now
        < order.created_at + timedelta(seconds=settings.order_transition_seconds[1]),
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


async def detail(
    db: AsyncSession, uid: UUID, order_id: UUID, now, settings
) -> OrderView:
    stmt = (
        owned_orders(uid)
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )
    order = await db.scalar(stmt)
    if not order:
        raise OrderError("ORDER_NOT_FOUND", 404)
    return present(order, now, settings)


async def history(
    db: AsyncSession, uid: UUID, now, settings, page: int, page_size: int
) -> History:
    total = await db.scalar(
        sa.select(sa.func.count()).select_from(Order).where(Order.user_id == uid)
    )
    stmt = (
        owned_orders(uid)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return History(
        items=[present(o, now, settings) for o in await db.scalars(stmt)],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=ceil(total / page_size),
    )


async def cancel(db, uid, order_id, reason, clock, settings):
    order = await db.scalar(
        sa.select(Order)
        .where(Order.id == order_id, Order.user_id == uid)
        .with_for_update()
    )
    if not order:
        raise OrderError("ORDER_NOT_FOUND", 404)
    now = clock()
    if order.status == "CANCELLED":
        raise OrderError("ORDER_ALREADY_CANCELLED")
    # A delayed worker must not extend the cancellation window.
    advance(db, order, now, settings)
    if order.status not in CANCELLABLE:
        raise OrderError("ORDER_NOT_CANCELLABLE")
    order.cancelled_at = max(now, order.updated_at)
    order.cancellation_reason = reason
    transition(db, order, "CANCELLED", order.cancelled_at)
    await db.flush()
    return await detail(db, uid, order_id, now, settings)
