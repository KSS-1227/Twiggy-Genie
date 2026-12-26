from copy import deepcopy
from secrets import token_urlsafe
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.core.money import MAX_PAISE
from app.models import Cart, Dish, GroupCart, Profile, Restaurant
from app.services.cart import (
    checkout_basket,
    load_basket,
    lock_cart,
    participant_labels,
    save,
)
from app.services.cart_rules import CartError, Limits, Selection, money
from app.services.checkout import verify_cart
from app.services.delivery import clock
from app.services.identity import DB, Current, digest

router = APIRouter(prefix="/api/groups", tags=["Groups"])


class GroupError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class Invitation(BaseModel):
    token: str = Field(min_length=43, max_length=43)


class Quantity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=0, strict=True)
    version: int = Field(ge=0, strict=True)


class GroupBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0, strict=True)
    budget_paise: int = Field(ge=0, le=MAX_PAISE, strict=True)


class Transfer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool
    version: int = Field(ge=0, strict=True)
    total_paise: int = Field(ge=0, strict=True)


async def group_for(db, group_id, uid, *, write=False, host=False):
    query = sa.select(GroupCart).where(GroupCart.id == group_id)
    group = await db.scalar(query.with_for_update() if write else query)
    if not group or str(uid) not in group.members:
        raise GroupError(404, "Group not found.")
    if host and group.host_id != uid:
        raise GroupError(403, "Only the host can do this.")
    return group


def active(group):
    if group.closed:
        raise GroupError(409, "This group has transferred its cart.")


@router.post("")
async def create(user: Current, db: DB):
    budget = await db.scalar(
        sa.select(Profile.default_budget_paise).where(Profile.user_id == user.user_id)
    )
    group = GroupCart(
        host_id=user.user_id,
        version=0,
        closed=False,
        members={str(user.user_id): {}},
        budget_paise=budget,
    )
    db.add(group)
    await db.flush()
    result = {"id": group.id}
    await db.commit()
    return result


@router.post("/join")
async def join(payload: Invitation, user: Current, db: DB):
    group = await db.scalar(
        sa.select(GroupCart)
        .where(GroupCart.invite_digest == digest(payload.token))
        .with_for_update()
    )
    if not group or group.closed:
        raise GroupError(404, "Invitation is invalid or revoked.")
    uid = str(user.user_id)
    if uid not in group.members:
        if len(group.members) >= 20:
            raise GroupError(409, "This group is full.")
        group.members = {**group.members, uid: {}}
        group.version += 1
    result = {"id": group.id}
    await db.commit()
    return result


@router.post("/{group_id}/invite")
async def invite(group_id: UUID, user: Current, db: DB):
    group = await group_for(db, group_id, user.user_id, write=True, host=True)
    active(group)
    token = token_urlsafe(32)
    group.invite_digest = digest(token)
    await db.commit()
    return {"token": token}


@router.delete("/{group_id}/invite")
async def revoke(group_id: UUID, user: Current, db: DB):
    group = await group_for(db, group_id, user.user_id, write=True, host=True)
    group.invite_digest = None
    await db.commit()
    return {"revoked": True}


async def snapshot(db, group, uid):
    ids = {UUID(did) for lines in group.members.values() for did in lines}
    dishes = {
        str(d.id): d for d in await db.scalars(sa.select(Dish).where(Dish.id.in_(ids)))
    }
    restaurant = (
        await db.get(Restaurant, next(iter(dishes.values())).restaurant_id)
        if dishes
        else None
    )
    diets = dict(
        (
            await db.execute(
                sa.select(Profile.user_id, Profile.diet).where(
                    Profile.user_id.in_([UUID(u) for u in group.members])
                )
            )
        ).all()
    )
    labels = participant_labels(group)
    participants = []
    for member, lines in group.members.items():
        items = [
            {
                "id": did,
                "name": dishes[did].name,
                "quantity": qty,
                "subtotal_paise": dishes[did].price_paise * qty,
            }
            for did, qty in lines.items()
            if did in dishes
        ]
        participants.append(
            {
                "label": labels[member],
                "diet": diets.get(UUID(member)),
                "own": member == str(uid),
                "host": member == str(group.host_id),
                "items": items,
                "subtotal_paise": sum(i["subtotal_paise"] for i in items),
            }
        )
    total = sum(p["subtotal_paise"] for p in participants)
    return {
        "id": group.id,
        "budget_paise": group.budget_paise,
        "remaining_paise": group.budget_paise - total
        if group.budget_paise is not None
        else None,
        "version": group.version,
        "closed": group.closed,
        "host": uid == group.host_id,
        "restaurant": {"id": restaurant.id, "name": restaurant.name}
        if restaurant
        else None,
        "participants": participants,
        "total_paise": total,
    }


@router.get("/{group_id}")
async def view(group_id: UUID, user: Current, db: DB):
    return await snapshot(db, await group_for(db, group_id, user.user_id), user.user_id)


@router.patch("/{group_id}/budget")
async def update_budget(group_id: UUID, payload: GroupBudget, user: Current, db: DB):
    group = await group_for(db, group_id, user.user_id, write=True, host=True)
    active(group)
    if group.version != payload.version:
        raise CartError("CART_VERSION_CONFLICT")
    if group.budget_paise != payload.budget_paise:
        group.budget_paise = payload.budget_paise
        group.version += 1
    result = await snapshot(db, group, user.user_id)
    await db.commit()
    return result


async def validate(db, uid, lines, settings, cart, limits, participant):
    basket = await load_basket(db, uid, set(lines), settings, clock())
    if basket.products.keys() != lines.keys():
        raise CartError("DISH_UNAVAILABLE", 404)
    result = basket.evaluate(cart, lines, limits)
    if result.validation_issues:
        issue = result.validation_issues[0]
        if participant == "Host" and issue.code == "BUDGET_EXCEEDED":
            raise CartError(
                issue.code, amount_exceeded=-result.remaining_budget, group_budget=True
            )
        raise CartError(
            issue.code,
            participant=participant,
            dish_name=", ".join(
                r.dish_name
                for r in result.items
                if not issue.dish_id or issue.dish_id == r.dish_id
            ),
        )
    return result


def selections(lines):
    return {UUID(did): Selection(uuid4(), qty) for did, qty in lines.items()}


@router.put("/{group_id}/items/{dish_id}")
async def quantity(
    group_id: UUID,
    dish_id: UUID,
    payload: Quantity,
    request: Request,
    user: Current,
    db: DB,
):
    group = await group_for(db, group_id, user.user_id, write=True)
    active(group)
    uid, did = str(user.user_id), str(dish_id)
    members = deepcopy(group.members)
    lines = members[uid]
    if lines.get(did, 0) == payload.quantity:
        return await snapshot(db, group, user.user_id)
    if payload.version != group.version:
        raise CartError("CART_VERSION_CONFLICT")
    if payload.quantity:
        lines[did] = payload.quantity
        ids = {UUID(key) for owned in members.values() for key in owned}
        restaurants = await db.scalars(
            sa.select(Dish.restaurant_id).where(Dish.id.in_(ids)).distinct()
        )
        if len(restaurants.all()) > 1:
            current = await snapshot(db, group, user.user_id)
            raise GroupError(
                409,
                f"This group is ordering from {current['restaurant']['name']}. Please select dishes from this restaurant.",
            )
        await validate(
            db,
            user.user_id,
            selections(lines),
            request.app.state.settings,
            Cart(version=0),
            Limits(
                group.budget_paise if user.user_id == group.host_id else None,
                None,
                None,
            ),
            participant_labels(group)[uid],
        )
    else:
        del lines[did]
    group.members = members
    group.version += 1
    result = await snapshot(db, group, user.user_id)
    await db.commit()
    return result


@router.delete("/{group_id}/leave")
async def leave(group_id: UUID, user: Current, db: DB):
    group = await group_for(db, group_id, user.user_id, write=True)
    active(group)
    if group.host_id == user.user_id:
        raise GroupError(403, "Host cannot leave. End the group instead.")
    uid = str(user.user_id)
    members = deepcopy(group.members)
    del members[uid]
    group.members = members
    group.version += 1
    await db.commit()
    return {"left": True}


@router.delete("/{group_id}")
async def end_group(group_id: UUID, user: Current, db: DB):
    group = await group_for(db, group_id, user.user_id, write=True, host=True)
    active(group)
    group.closed = True
    group.invite_digest = None
    group.version += 1
    await db.commit()
    return {"ended": True}


@router.post("/{group_id}/transfer")
async def transfer(
    group_id: UUID, payload: Transfer, request: Request, user: Current, db: DB
):
    group = await group_for(db, group_id, user.user_id, write=True, host=True)
    active(group)
    if not payload.approved:
        raise GroupError(422, "Explicit transfer approval is required.")
    if payload.version != group.version:
        raise CartError("CART_VERSION_CONFLICT")
    cart, existing = await lock_cart(db, user)
    if existing:
        raise GroupError(409, "Finish or clear your personal cart before transferring.")
    settings = request.app.state.settings
    combined = {}
    for lines in group.members.values():
        if not lines:
            continue
        for did, qty in lines.items():
            combined[did] = combined.get(did, 0) + qty
    if not combined:
        raise GroupError(409, "The group cart is empty.")
    limits = Limits(group.budget_paise, cart.max_eta_minutes, cart.deliver_by)
    proposed = selections(combined)
    cart.source_group_id = group.id
    group.closed = True
    basket = await checkout_basket(db, user.user_id, cart, proposed, settings, clock())
    result = basket.evaluate(cart, proposed, limits)
    if result.total != money(payload.total_paise):
        raise GroupError(409, "The total changed. Review the latest group cart.")
    if result.validation_issues:
        code = result.validation_issues[0].code
        if code == "BUDGET_EXCEEDED":
            raise CartError(
                code, amount_exceeded=-result.remaining_budget, group_budget=True
            )
        raise CartError(code)
    await save(db, cart, existing, proposed, limits, result)
    await db.flush()
    _, rows = await lock_cart(db, user)
    await verify_cart(db, user, cart, rows, settings, clock)
    group.invite_digest = None
    group.version += 1
    result = await snapshot(db, group, user.user_id)
    await db.commit()
    return result
