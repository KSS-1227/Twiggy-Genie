from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.schemas.cart import Add, CartView, Constraints, Mutation, Replace, SetQuantity
from app.services.cart import cart_operation
from app.services.delivery import clock
from app.services.identity import DB, Current

router = APIRouter(prefix="/api/cart", tags=["Cart"])
Now = Annotated[datetime, Depends(clock)]
RetryKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[!-~]+$"),
]
Version = Annotated[int | None, Query(ge=0)]


@router.get("")
async def view(request: Request, user: Current, db: DB, now: Now) -> CartView:
    return await cart_operation(db, user, request.app.state.settings, now)


@router.patch("")
async def update_constraints(
    payload: Constraints,
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    retry: RetryKey = None,
) -> CartView:
    """Update cart constraints (budget, ETA limit, deadline) without modifying items"""
    return await cart_operation(
        db,
        user,
        request.app.state.settings,
        now,
        "update_constraints",
        payload,
        idempotency_key=retry,
    )


@router.post("/items")
async def add(
    payload: Add,
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    retry: RetryKey = None,
) -> CartView:
    return await cart_operation(
        db, user, request.app.state.settings, now, "add", payload, idempotency_key=retry
    )


@router.patch("/items/{item_id}")
async def change(
    item_id: UUID,
    payload: SetQuantity,
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    retry: RetryKey = None,
) -> CartView:
    return await cart_operation(
        db,
        user,
        request.app.state.settings,
        now,
        "set",
        payload,
        item_id=item_id,
        idempotency_key=retry,
    )


@router.post("/items/{item_id}/replace")
async def replace(
    item_id: UUID,
    payload: Replace,
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    retry: RetryKey = None,
) -> CartView:
    return await cart_operation(
        db,
        user,
        request.app.state.settings,
        now,
        "replace",
        payload,
        item_id=item_id,
        idempotency_key=retry,
    )


@router.delete("/items/{item_id}")
async def remove(
    item_id: UUID,
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    expected_version: Version = None,
    retry: RetryKey = None,
) -> CartView:
    return await cart_operation(
        db,
        user,
        request.app.state.settings,
        now,
        "remove",
        Mutation(expected_version=expected_version),
        item_id=item_id,
        idempotency_key=retry,
    )


@router.delete("")
async def clear(
    request: Request,
    user: Current,
    db: DB,
    now: Now,
    expected_version: Version = None,
    retry: RetryKey = None,
) -> CartView:
    return await cart_operation(
        db,
        user,
        request.app.state.settings,
        now,
        "clear",
        Mutation(expected_version=expected_version),
        idempotency_key=retry,
    )
