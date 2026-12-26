import secrets
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import to_paise, to_rupees
from app.models import (
    Address,
    GroupCart,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
)
from app.schemas.identity import Principal
from app.schemas.orders import (
    Acknowledged,
    Destination,
    OrderView,
    Preview,
    ValidationSummary,
)
from app.services.cart import (
    checkout_basket,
    lock_cart,
    participant_labels,
    revoke_confirmations,
)
from app.services.cart_rules import CartError, Limits, Selection
from app.services.identity import digest
from app.services.orders import OrderError, detail


async def destination(db, user, basket):
    address = await db.scalar(
        sa.select(Address)
        .where(Address.user_id == user.user_id, Address.is_default)
        .with_for_update(read=True)
    )
    if address:
        if not address.details.strip() or not address.city.strip():
            return None
        return Destination(
            simulated=False,
            address_id=address.id,
            label=address.label,
            details=address.details,
            city=address.city,
            latitude=address.latitude,
            longitude=address.longitude,
        )
    if user.user_type == "evaluation" and basket.location.point and basket.profile.city:
        lat, lon = basket.location.point
        return Destination(
            simulated=True,
            label="Simulated city destination",
            city=basket.profile.city,
            latitude=lat,
            longitude=lon,
        )
    return None


async def verify_cart(db, user, cart, rows, settings, clock, confirmation=None):
    if not rows:
        raise OrderError("EMPTY_CART" if not confirmation else "CART_CHANGED")
    basket = await checkout_basket(db, user.user_id, cart, rows, settings, clock())
    target = await destination(db, user, basket)
    basket.now = clock()
    chosen = {k: Selection(row.id, row.quantity) for k, row in rows.items()}
    limits = Limits(cart.budget_paise, cart.max_eta_minutes, cart.deliver_by)
    view = basket.evaluate(cart, chosen, limits)
    snapshot = {
        "destination": target.model_dump(mode="json") if target else None,
        "cart": view.model_dump(mode="json"),
        "profile": {
            "diet": basket.profile.diet,
            "allergens": basket.profile.allergens,
            "city": basket.profile.city,
            "default_budget": basket.profile.default_budget_paise,
        },
        "prices": {str(k): v.dish.price_paise for k, v in basket.products.items()},
    }
    if not cart.source_group_id:
        # Keep confirmations issued before group allocations were introduced valid.
        for line in snapshot["cart"]["items"]:
            line.pop("allocations", None)
    if confirmation:
        previous = confirmation.preview_snapshot
        if previous and not cart.source_group_id:
            previous = {
                **previous,
                "cart": {
                    **previous["cart"],
                    "items": [
                        {k: v for k, v in line.items() if k != "allocations"}
                        for line in previous["cart"]["items"]
                    ],
                },
            }
        if not previous:
            raise OrderError("INVALID_CONFIRMATION")
        if previous["prices"] != snapshot["prices"] or view.total != to_rupees(
            confirmation.verified_total_paise
        ):
            raise OrderError("PRICE_CHANGED")
        if previous["destination"] != snapshot["destination"]:
            raise OrderError("DELIVERY_DETAILS_CHANGED")
    if view.validation_issues:
        issue = view.validation_issues[0]
        details = {"dish_id": issue.dish_id} if issue.dish_id else {}
        if issue.code == "ETA_EXCEEDED":
            details.update(
                estimated_delivery_minutes=view.estimated_delivery_minutes,
                eta_limit_minutes=limits.eta_limit(basket.now),
                deliver_by=limits.deadline,
            )
        elif issue.code == "ETA_UNKNOWN":
            details["location_source"] = view.location_source
        raise CartError(issue.code, **details)
    if target is None:
        raise OrderError("DELIVERY_ADDRESS_REQUIRED")
    if view.estimated_delivery_minutes is None:
        raise CartError("ETA_UNKNOWN", location_source=view.location_source)
    if not view.eligible_for_checkout:
        raise OrderError("CHECKOUT_VALIDATION_FAILED")
    if confirmation and (
        snapshot != previous
        or confirmation.additional_required != view.requires_extra_confirmation
    ):
        raise OrderError("CHECKOUT_VALIDATION_FAILED")
    return view, target, snapshot


async def preview(db: AsyncSession, user: Principal, settings, clock) -> Preview:
    cart, rows = await lock_cart(db, user)
    view, target, snapshot = await verify_cart(db, user, cart, rows, settings, clock)
    await revoke_confirmations(db, cart)
    token = "oc_" + secrets.token_hex(32)
    now = clock()
    expires = now + timedelta(seconds=settings.confirmation_ttl_seconds)
    db.add(
        OrderConfirmation(
            user_id=user.user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            token_digest=digest(token),
            verified_total_paise=to_paise(view.total),
            preview_snapshot=snapshot,
            additional_required=view.requires_extra_confirmation,
            created_at=now,
            updated_at=now,
            expires_at=expires,
            state="pending",
        )
    )
    await db.flush()
    return Preview(
        **view.model_dump(),
        confirmation_id=token,
        expires_at=expires,
        cart_version=cart.version,
        delivery_destination=target,
        confirmation_status="EXTRA_CONFIRMATION_REQUIRED"
        if view.requires_extra_confirmation
        else "READY",
        validation_summary=ValidationSummary(
            diet_compatible=True,
            allergen_conflict=False,
            within_budget=True if view.active_budget is not None else None,
            within_deadline=True if view.deliver_by or view.max_eta_minutes else None,
        ),
    )


def unexpired(confirmation, now):
    if confirmation.state == "expired" or now >= confirmation.expires_at:
        raise OrderError("CONFIRMATION_EXPIRED")


async def locked_confirmation(db, user, cart, token, clock):
    confirmation = await db.scalar(
        sa.select(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user.user_id,
            OrderConfirmation.token_digest == digest(token),
        )
        .with_for_update()
    )
    if not confirmation:
        raise OrderError("INVALID_CONFIRMATION", 404)
    if confirmation.state == "consumed":
        raise OrderError("CONFIRMATION_ALREADY_USED")
    if cart.id != confirmation.cart_id or cart.version != confirmation.cart_version:
        raise OrderError("CART_CHANGED")
    if confirmation.state == "revoked":
        raise OrderError("INVALID_CONFIRMATION", 404)
    unexpired(confirmation, clock())
    return confirmation


async def confirm_extra(
    db, user, settings, clock, token, acknowledged_total
) -> Acknowledged:
    cart, rows = await lock_cart(db, user)
    confirmation = await locked_confirmation(db, user, cart, token, clock)
    if not confirmation.additional_required:
        raise OrderError("INVALID_CONFIRMATION", 404)
    view, _, _ = await verify_cart(db, user, cart, rows, settings, clock, confirmation)
    if view.total != acknowledged_total:
        raise OrderError("TOTAL_MISMATCH")
    now = clock()
    unexpired(confirmation, now)
    confirmation.additional_confirmed = True
    confirmation.state = "confirmed"
    confirmation.updated_at = now
    await db.flush()
    return Acknowledged(total=view.total, expires_at=confirmation.expires_at)


async def place(
    db: AsyncSession,
    user: Principal,
    settings,
    clock,
    token: str,
    retry_key: str | None = None,
) -> OrderView:
    cart, rows = await lock_cart(db, user)
    retry = digest(retry_key) if retry_key else None
    if retry:
        prior = (
            await db.execute(
                sa.select(Order.id, OrderConfirmation.token_digest)
                .join(OrderConfirmation, OrderConfirmation.id == Order.confirmation_id)
                .where(Order.user_id == user.user_id, Order.idempotency_digest == retry)
            )
        ).first()
        if prior:
            if not secrets.compare_digest(prior.token_digest, digest(token)):
                raise CartError("IDEMPOTENCY_CONFLICT")
            return await detail(db, user.user_id, prior.id, clock(), settings)
    confirmation = await locked_confirmation(db, user, cart, token, clock)
    if confirmation.additional_required and not (
        confirmation.additional_confirmed and confirmation.state == "confirmed"
    ):
        raise OrderError("EXTRA_CONFIRMATION_REQUIRED")
    view, target, _ = await verify_cart(
        db, user, cart, rows, settings, clock, confirmation
    )
    now = clock()
    unexpired(confirmation, now)
    order = Order(
        id=uuid4(),
        user_id=user.user_id,
        restaurant_id=cart.restaurant_id,
        confirmation_id=confirmation.id,
        reference="TG-" + secrets.token_hex(8).upper(),
        idempotency_digest=retry,
        status="PLACED",
        subtotal_paise=to_paise(view.subtotal),
        delivery_paise=to_paise(view.delivery_fee),
        total_paise=to_paise(view.total),
        restaurant_snapshot=view.restaurant.model_dump(mode="json"),
        address_snapshot=target.model_dump(mode="json"),
        estimated_delivery_at=now + timedelta(minutes=view.estimated_delivery_minutes),
        created_at=now,
        updated_at=now,
    )
    owners = {}
    if cart.source_group_id:
        group = await db.get(GroupCart, cart.source_group_id)
        owners = {label: uid for uid, label in participant_labels(group).items()}
    order.items = [
        OrderItem(
            dish_id=line.dish_id,
            dish_name=line.dish_name,
            unit_price_paise=to_paise(line.unit_price),
            quantity=line.quantity,
            line_total_paise=to_paise(line.line_total),
            diet_snapshot={
                **(
                    {
                        "source_group_id": str(cart.source_group_id),
                        "allocations": [
                            {**a.model_dump(), "participant_id": owners[a.participant]}
                            for a in line.allocations
                        ],
                    }
                    if line.allocations
                    else {}
                ),
                "diet": line.diet,
                "jain": line.jain,
                "allergens": line.allergens,
            },
            created_at=now,
        )
        for line in view.items
    ]
    order.events = [
        OrderStatusHistory(previous_status=None, new_status="PLACED", created_at=now)
    ]
    db.add(order)
    confirmation.state = "consumed"
    confirmation.consumed_at = confirmation.updated_at = now
    cart.status = "converted"
    await db.flush()
    return await detail(db, user.user_id, order.id, now, settings)
