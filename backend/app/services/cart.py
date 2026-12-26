import hashlib
import logging
from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.money import to_rupees
from app.models import (
    Address,
    Cart,
    CartItem,
    CartRequest,
    Dish,
    GroupCart,
    OrderConfirmation,
    Profile,
    Restaurant,
    User,
)
from app.schemas.cart import (
    Action,
    Add,
    CartView,
    Constraints,
    Mutation,
    Replace,
    SetQuantity,
)
from app.schemas.catalogue import Search
from app.schemas.identity import Principal
from app.services.cart_rules import Basket, CartError, Limits, Product, Selection, money
from app.services.catalogue import search
from app.services.delivery import delivery_city, locate
from app.services.policy import FoodPolicy


async def load_basket(db, uid, ids, settings, now):
    profile = await db.scalar(
        sa.select(Profile).where(Profile.user_id == uid).with_for_update(read=True)
    )
    if not profile:
        raise CartError("PROFILE_INCOMPLETE")
    products = {}
    if ids:
        policy = FoodPolicy.resolve(profile)
        stmt = (
            sa.select(Dish, Restaurant, policy.violation())
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Dish.id.in_(ids))
            .order_by(Dish.id)
            .with_for_update(read=True, of=(Dish, Restaurant))
        )
        products = {
            d.id: Product(d, r, reason) for d, r, reason in await db.execute(stmt)
        }
    address = await db.scalar(
        sa.select(Address).where(Address.user_id == uid, Address.is_default)
    )
    city = delivery_city(profile.city, address.city if address else None)
    location = locate(Search(), city, address, settings.city_references, [])
    if products and city and not location.point:
        stmt = sa.select(
            Restaurant.city, Restaurant.latitude, Restaurant.longitude
        ).where(
            Restaurant.retired_at.is_(None),
            sa.func.lower(
                sa.func.regexp_replace(sa.func.trim(Restaurant.city), r"\s+", " ", "g")
            )
            == city,
        )
        location = locate(
            Search(),
            city,
            address,
            settings.city_references,
            (await db.execute(stmt)).all(),
        )
    return Basket(
        profile,
        products,
        location,
        city,
        now,
        settings.delivery_speed_kmph,
        settings.cart_quantity_limit,
        ignore_opening_hours=settings.ignore_opening_hours,
    )


def participant_labels(group):
    guests = sorted(uid for uid in group.members if uid != str(group.host_id))
    return {
        str(group.host_id): "Host",
        **{uid: f"Guest {n}" for n, uid in enumerate(guests, 1)},
    }


async def checkout_basket(db, uid, cart, lines, settings, now):
    basket = await load_basket(db, uid, set(lines), settings, now)
    if cart.source_group_id is None:
        return basket
    group = await db.get(GroupCart, cart.source_group_id)
    if not group or group.host_id != uid or not group.closed:
        raise CartError("GROUP_ASSIGNMENT_CHANGED")
    totals = {}
    labels = participant_labels(group)
    for member, owned in sorted(group.members.items()):
        if not owned:
            continue
        member_id = UUID(member)
        participant = labels[member]
        if not await db.scalar(
            sa.select(User.id)
            .where(User.id == member_id, User.active)
            .with_for_update(read=True)
        ):
            raise CartError("INACTIVE_USER", participant=participant)
        selections = {UUID(d): Selection(UUID(d), q) for d, q in owned.items()}
        personal = await load_basket(db, member_id, set(selections), settings, now)
        if personal.products.keys() != selections.keys():
            raise CartError("DISH_UNAVAILABLE", participant=participant)
        participant_budget = group.budget_paise if member_id == uid else None
        check = personal.evaluate(
            Cart(version=0), selections, Limits(participant_budget, None, None)
        )
        # The combined basket enforces the host's budget against the full total.
        issues = [
            issue
            for issue in check.validation_issues
            if member_id != uid or issue.code != "BUDGET_EXCEEDED"
        ]
        if issues:
            issue = issues[0]
            names = ", ".join(
                line.dish_name
                for line in check.items
                if not issue.dish_id or line.dish_id == issue.dish_id
            )
            raise CartError(issue.code, participant=participant, dish_name=names)
        for did, selection in selections.items():
            totals[did] = totals.get(did, 0) + selection.quantity
            basket.allocations.setdefault(did, []).append(
                {
                    "participant": participant,
                    "diet": personal.profile.diet,
                    "quantity": selection.quantity,
                }
            )
            # Use the product validated for this allocation; keep the host's delivery and spending limits.
            basket.products[did] = personal.products[did]
    if totals != {did: line.quantity for did, line in lines.items()}:
        raise CartError("GROUP_ASSIGNMENT_CHANGED")
    return basket


async def retry_record(db, uid, key_value, action, item_id, cmd):
    if not key_value:
        return None, False
    fingerprint = f"{action}:{item_id}:{cmd.model_dump_json()}"
    if action == "update_constraints":
        fingerprint += ":" + ",".join(sorted(cmd.model_fields_set))
    payload = hashlib.sha256(fingerprint.encode()).digest()
    digest = hashlib.sha256(key_value.encode()).digest()
    prior = await db.scalar(
        sa.select(CartRequest).where(
            CartRequest.user_id == uid, CartRequest.key_digest == digest
        )
    )
    if prior:
        if prior.payload_digest != payload:
            raise CartError("IDEMPOTENCY_CONFLICT")
        return None, True
    return CartRequest(user_id=uid, key_digest=digest, payload_digest=payload), False


def propose(action, cmd, current, item_id):
    proposed = current.copy()
    if action == "clear":
        return {}, None, 0
    original = None
    if action != "add":
        original = next(
            (did for did, line in current.items() if line.item_id == item_id), None
        )
        if not original:
            raise CartError("CART_ITEM_NOT_FOUND", 404)
        old = proposed.pop(original)
        if action == "remove":
            return proposed, None, 0
    if isinstance(cmd, SetQuantity):
        did = original
        quantity = cmd.quantity
    elif isinstance(cmd, Replace):
        did = cmd.dish_id
        quantity = cmd.quantity if cmd.quantity is not None else old.quantity
    elif isinstance(cmd, Add):
        did = cmd.dish_id
        quantity = cmd.quantity
    else:
        raise TypeError("Invalid mutation")
    existing = proposed.get(did)
    line_id = current[did].item_id if did in current else uuid4()
    proposed[did] = Selection(
        line_id, quantity + (existing.quantity if existing else 0)
    )
    return proposed, did, quantity


async def alternatives(
    db, user, settings, basket, cart, limits, base, quantity, rejected
):
    if not basket.city or not 1 <= quantity <= basket.quantity_limit:
        return []
    if basket.profile.diet is None or basket.profile.allergens is None:
        return []
    if base and basket.evaluate(cart, base, limits).validation_issues:
        return []
    budget = limits.budget(basket.profile)
    cap = None
    if budget is not None:
        remaining = budget - basket.total(base)
        if remaining < 0:
            return []
        cap = to_rupees(remaining // quantity)
    eta = limits.eta_limit(basket.now)
    if eta is not None and eta < 1:
        return []
    query = Search(
        city=basket.city,
        budget=cap,
        max_eta_minutes=eta if eta is not None and eta <= 1440 else None,
        page_size=10,
    )
    result = await search(
        db,
        user,
        query,
        settings,
        basket.now,
        restaurant_id=cart.restaurant_id,
        menu=True,
    )
    choices = []
    for row in result.items:
        if row.dish_id == rejected:
            continue
        if (
            row.dish_id in base
            and base[row.dish_id].quantity + quantity > basket.quantity_limit
        ):
            continue
        if eta is not None and (row.eta_minutes is None or row.eta_minutes > eta):
            continue
        choices.append(
            {
                "dish_id": row.dish_id,
                "dish_name": row.dish_name,
                "restaurant_id": row.restaurant_id,
                "unit_price": row.price,
                "quantity": quantity,
                "eta_minutes": row.eta_minutes,
            }
        )
        if len(choices) == 3:
            break
    return choices


async def reject(
    db,
    user,
    settings,
    basket,
    cart,
    limits,
    current,
    proposed,
    target,
    quantity,
    view,
    action,
):
    issue = view.validation_issues[0]
    details = {"dish_id": issue.dish_id} if issue.dish_id else {}
    if issue.code == "BUDGET_EXCEEDED":
        details.update(
            current_total=money(basket.total(current)),
            proposed_total=view.total,
            applicable_budget=view.active_budget,
            amount_exceeded=-view.remaining_budget,
        )
    if issue.code == "INVALID_QUANTITY":
        details["max_quantity"] = basket.quantity_limit
    if issue.code == "ETA_EXCEEDED":
        details.update(
            estimated_delivery_minutes=view.estimated_delivery_minutes,
            eta_limit_minutes=limits.eta_limit(basket.now),
            deliver_by=limits.deadline,
        )
    if issue.code == "ETA_UNKNOWN":
        details["location_source"] = view.location_source
    if target and issue.code in {
        "BUDGET_EXCEEDED",
        "DIET_CONFLICT",
        "ALLERGEN_CONFLICT",
        "ALLERGEN_DATA_UNKNOWN",
        "DISH_UNAVAILABLE",
        "RESTAURANT_CLOSED",
        "ETA_EXCEEDED",
    }:
        base = proposed.copy()
        base.pop(target)
        if (
            target in current
            and action != "set"
            and proposed[target].quantity > quantity
        ):
            base[target] = current[target]
        details["alternatives"] = []
        try:
            async with db.begin_nested():
                details["alternatives"] = await alternatives(
                    db, user, settings, basket, cart, limits, base, quantity, target
                )
        except Exception:  # noqa: BLE001 - optional search must preserve the original rejection
            logging.getLogger("twiggy").warning(
                '{"event":"cart_alternatives_unavailable"}'
            )
    raise CartError(
        issue.code, 422 if issue.code == "INVALID_QUANTITY" else 409, **details
    )


async def revoke_confirmations(db, cart):
    await db.execute(
        sa.update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.user_id == cart.user_id,
            OrderConfirmation.state.in_(["pending", "confirmed"]),
        )
        .values(state="revoked")
    )


async def save(db, cart, rows, proposed, limits, view):
    cart.version += 1
    cart.restaurant_id = view.restaurant.restaurant_id if view.restaurant else None
    cart.budget_paise = limits.explicit
    cart.max_eta_minutes = limits.minutes
    cart.deliver_by = limits.deadline
    if cart.id is None:
        db.add(cart)
        await db.flush()
    for did, row in rows.items():
        if did not in proposed:
            await db.delete(row)
    for did, line in proposed.items():
        if did in rows:
            rows[did].quantity = line.quantity
        else:
            db.add(
                CartItem(
                    id=line.item_id,
                    cart_id=cart.id,
                    dish_id=did,
                    quantity=line.quantity,
                )
            )
    await revoke_confirmations(db, cart)
    view.version = cart.version
    view.cart_id = cart.id


async def lock_cart(db: AsyncSession, user: Principal):
    uid = user.user_id
    # The owner exists before the first cart. Lock it before checking retry keys,
    # versions or totals so concurrent requests all observe the last commit.
    owner = await db.scalar(
        sa.select(User.id)
        .where(User.id == uid, User.active, User.user_type == user.user_type)
        .with_for_update()
    )
    if not owner:
        raise CartError("INACTIVE_USER", 403)
    cart = await db.scalar(
        sa.select(Cart)
        .where(Cart.user_id == uid, Cart.status == "active")
        .with_for_update()
    )
    rows = {}
    if cart:
        rows = {
            r.dish_id: r
            for r in await db.scalars(
                sa.select(CartItem)
                .where(CartItem.cart_id == cart.id)
                .order_by(CartItem.created_at, CartItem.id)
                .with_for_update()
            )
        }
    else:
        cart = Cart(user_id=uid, version=0)
    return cart, rows


async def cart_operation(
    db: AsyncSession,
    user: Principal,
    settings: Settings,
    now: datetime,
    action: Action = "view",
    cmd: Mutation | None = None,
    *,
    item_id: UUID | None = None,
    idempotency_key: str | None = None,
    expected_cart_id: str | None = None,
) -> CartView:
    cmd = cmd or Mutation()
    uid = user.user_id
    async with db.begin():
        cart, rows = await lock_cart(db, user)
        if expected_cart_id is not None and expected_cart_id != str(cart.id):
            raise CartError("CART_VERSION_CONFLICT", current_version=cart.version)
        record, replay = await retry_record(
            db, uid, idempotency_key, action, item_id, cmd
        )
        if (
            not replay
            and cmd.expected_version is not None
            and cmd.expected_version != cart.version
        ):
            raise CartError("CART_VERSION_CONFLICT", current_version=cart.version)
        current = {did: Selection(row.id, row.quantity) for did, row in rows.items()}
        limits = Limits(cart.budget_paise, cart.max_eta_minutes, cart.deliver_by)
        if replay or action == "view":
            basket = await checkout_basket(db, uid, cart, current, settings, now)
            return basket.evaluate(cart, current, limits)
        if action == "update_constraints":
            if not isinstance(cmd, Constraints):
                raise TypeError("Expected cart constraints")
            if cart.source_group_id and cmd.budget is not None:
                raise CartError("GROUP_CART_LOCKED")
            if (
                "max_eta_minutes" in cmd.model_fields_set
                and cmd.expected_version is None
            ):
                raise CartError("CART_VERSION_CONFLICT", current_version=cart.version)
            basket = await checkout_basket(db, uid, cart, current, settings, now)
            new_limits = limits.change(cmd, basket.profile, edit_eta=True)
            if new_limits != limits:
                view = basket.evaluate(cart, current, new_limits)
                await save(db, cart, rows, current, new_limits, view)
            else:
                view = basket.evaluate(cart, current, limits)
            if record:
                db.add(record)
            return view
        if cart.source_group_id:
            if action != "clear":
                raise CartError("GROUP_CART_LOCKED")
            cart.source_group_id = None
            limits = Limits(None, None, None)
        proposed, target, quantity = propose(action, cmd, current, item_id)
        basket = await load_basket(
            db, uid, current.keys() | proposed.keys(), settings, now
        )
        if target and target not in basket.products:
            raise CartError("DISH_UNAVAILABLE", 404)
        if (
            target
            and cart.restaurant_id
            and basket.products[target].dish.restaurant_id != cart.restaurant_id
        ):
            raise CartError("RESTAURANT_MISMATCH")
        new_limits = (
            limits.change(cmd, basket.profile)
            if isinstance(cmd, Constraints)
            else limits
        )
        # Clearing items cannot authorize a higher spending limit.
        if action == "clear":
            new_limits = Limits(limits.explicit, None, None)
        changed = proposed != current or new_limits != limits
        view = basket.evaluate(cart, proposed, new_limits)
        corrective = action in {"clear", "remove"} or (
            action == "set"
            and quantity < current[target].quantity
            and new_limits == limits
        )
        if changed and not corrective and view.validation_issues:
            await reject(
                db,
                user,
                settings,
                basket,
                cart,
                new_limits,
                current,
                proposed,
                target,
                quantity,
                view,
                action,
            )
        if changed:
            await save(db, cart, rows, proposed, new_limits, view)
        if record:
            db.add(record)
        return view
