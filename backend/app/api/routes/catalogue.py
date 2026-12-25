from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.schemas.catalogue import DishResult, RestaurantResult, Results, Search
from app.services.catalogue import search
from app.services.delivery import clock
from app.services.identity import DB, Current

router = APIRouter(prefix="/api", tags=["Catalogue"])
Filters = Annotated[Search, Query()]
Now = Annotated[datetime, Depends(clock)]


@router.get("/restaurants")
async def restaurants(
    request: Request, user: Current, db: DB, q: Filters, now: Now
) -> Results[RestaurantResult]:
    return await search(
        db, user, q, request.app.state.settings, now, respect_cart_limit=True
    )


@router.get("/restaurants/{restaurant_id}")
async def restaurant(
    restaurant_id: UUID, request: Request, user: Current, db: DB, q: Filters, now: Now
) -> RestaurantResult:
    result = await search(
        db,
        user,
        q.model_copy(update={"page": 1}),
        request.app.state.settings,
        now,
        restaurant_id=restaurant_id,
    )
    if not result.items:
        raise HTTPException(404)
    return result.items[0]


@router.get("/restaurants/{restaurant_id}/menu")
async def menu(
    restaurant_id: UUID, request: Request, user: Current, db: DB, q: Filters, now: Now
) -> Results[DishResult]:
    return await search(
        db,
        user,
        q,
        request.app.state.settings,
        now,
        restaurant_id=restaurant_id,
        menu=True,
        respect_cart_limit=True,
    )


@router.get("/dishes/{dish_id}")
async def dish(
    dish_id: UUID, request: Request, user: Current, db: DB, q: Filters, now: Now
) -> DishResult:
    result = await search(
        db,
        user,
        q.model_copy(update={"page": 1}),
        request.app.state.settings,
        now,
        dish_id=dish_id,
        menu=True,
    )
    if not result.items:
        raise HTTPException(404)
    return result.items[0]
