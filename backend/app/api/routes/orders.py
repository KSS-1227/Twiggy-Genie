import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.events import frame, reserve, response
from app.api.routes.cart import RetryKey
from app.schemas.identity import Principal
from app.schemas.orders import (
    Acknowledged,
    Additional,
    Cancellation,
    History,
    OrderView,
    Placement,
    Preview,
    PreviewRequest,
)
from app.services import checkout, orders
from app.services.delivery import clock
from app.services.identity import DB, Bearer, Current, authenticate

router = APIRouter(prefix="/api/orders", tags=["Orders"])


async def transaction(
    db: DB, token: Bearer, request: Request
) -> AsyncIterator[Principal]:
    # Commit before sending the response, including identity resolution and all writes.
    async with db.begin():
        yield await authenticate(db, request.app.state.settings, token)


def order_clock() -> Callable[[], datetime]:
    return clock


Owner = Annotated[Principal, Depends(transaction, scope="function")]
Clock = Annotated[Callable[[], datetime], Depends(order_clock)]


@router.post("/preview")
async def preview(
    request: Request,
    user: Owner,
    db: DB,
    timer: Clock,
    payload: PreviewRequest | None = None,
) -> Preview:
    return await checkout.preview(db, user, request.app.state.settings, timer)


@router.post("/confirm-extra")
async def extra(
    payload: Additional, request: Request, user: Owner, db: DB, timer: Clock
) -> Acknowledged:
    return await checkout.confirm_extra(
        db,
        user,
        request.app.state.settings,
        timer,
        payload.confirmation_id.get_secret_value(),
        payload.acknowledged_total,
    )


@router.post("")
async def place(
    payload: Placement,
    request: Request,
    user: Owner,
    db: DB,
    timer: Clock,
    retry: RetryKey = None,
) -> OrderView:
    return await checkout.place(
        db,
        user,
        request.app.state.settings,
        timer,
        payload.confirmation_id.get_secret_value(),
        retry,
    )


@router.get("")
async def history(
    request: Request,
    user: Owner,
    db: DB,
    timer: Clock,
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(10, ge=1, le=50),
) -> History:
    return await orders.history(
        db, user.user_id, timer(), request.app.state.settings, page, page_size
    )


@router.get("/{order_id}")
@router.get("/{order_id}/track")
async def detail(
    order_id: UUID, request: Request, user: Owner, db: DB, timer: Clock
) -> OrderView:
    return await orders.detail(
        db, user.user_id, order_id, timer(), request.app.state.settings
    )


@router.post("/{order_id}/cancel")
async def cancel(
    order_id: UUID,
    request: Request,
    user: Owner,
    db: DB,
    timer: Clock,
    payload: Cancellation | None = None,
) -> OrderView:
    return await orders.cancel(
        db,
        user.user_id,
        order_id,
        payload.reason if payload else None,
        timer,
        request.app.state.settings,
    )


@router.get("/{order_id}/events")
async def order_events(
    order_id: UUID, request: Request, user: Current, token: Bearer, timer: Clock
):
    settings = request.app.state.settings

    async def snapshot(verify=False):
        async with AsyncSession(request.app.state.engine) as session, session.begin():
            if verify:
                await authenticate(session, settings, token)
            order = await orders.detail(
                session, user.user_id, order_id, timer(), settings
            )
            return order.model_dump(
                mode="json", exclude={"delivery_destination", "cancellation_reason"}
            )

    initial = await snapshot()
    release = reserve(request.app, user.user_id)

    async def follow():
        cursor = request.headers.get("last-event-id", "")
        data = initial
        ticks = 0
        try:
            while True:
                current = f"{order_id}:{len(data['timeline'])}"
                if current != cursor:
                    yield frame(current, "order_status", data)
                    cursor = current
                elif ticks % 5 == 0:
                    yield ": heartbeat\n\n"
                if data["status"] in {"CANCELLED", "DELIVERED"}:
                    break
                await asyncio.sleep(2)
                ticks += 1
                data = await snapshot(verify=ticks % 15 == 0)
        finally:
            release()

    return response(follow())
