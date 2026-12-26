import base64
import hashlib
import hmac
from datetime import UTC, datetime
from decimal import Decimal

from cryptography.fernet import Fernet, InvalidToken

from app.agent.policy import within
from app.agent.transport import ToolFailure, public


def vault(turn):
    # Without an application key a refreshed bearer safely forces another preview.
    secret = turn.settings.agent_capability_key
    material = secret.get_secret_value() if secret else turn.tools.bearer
    scope = f"twiggy-checkout:{turn.uid}:{turn.row.id}".encode()
    return Fernet(
        base64.urlsafe_b64encode(hmac.digest(material.encode(), scope, hashlib.sha256))
    )


def summary(cart):
    return (
        ", ".join(f"{d['quantity']} × {d['dish_name']}" for d in cart["items"])
        + f" — ₹{cart['total']} including ₹{cart['delivery_fee']} delivery"
    )


def invalidate(m, phase="IDLE"):
    m.pending = None
    m.phase = phase


async def preview(turn, m):
    invalidate(m, "PREVIEW_REQUIRED")
    result = await turn.tools.checkout("preview_order")
    credential = result.pop("confirmation_id")
    data = public(result)
    if not within(data, m.preferences):
        return turn.ask(
            "Your cart conflicts with your current limits. Which item should we change?"
        )
    m.pending = {
        "sealed": vault(turn).encrypt(credential.encode()).decode(),
        "expires": data["expires_at"],
        "total": data["total"],
        "extra": data["requires_extra_confirmation"] or Decimal(data["total"]) > 2000,
        "shown": datetime.now(UTC).isoformat(),
        "request": turn.key,
    }
    m.phase = "AWAITING_CONFIRMATION"
    m.cart = {
        k: v
        for k, v in data.items()
        if k
        not in {
            "confirmation_status",
            "expires_at",
            "validation_summary",
            "cart_version",
        }
    }
    destination = result["delivery_destination"]
    turn.answer.order_preview = {
        **data,
        "destination_label": public(destination["label"]),
        "destination_city": public(destination["city"]),
    }
    eta = data["estimated_delivery_minutes"]
    delivery = f" Estimated delivery in {eta} minutes." if eta is not None else ""
    turn.say("ORDER_PREVIEW", f"{summary(data)}.{delivery} Reply 'Confirm order' or 'Cancel'.")


async def approve(turn, m):
    pending = m.pending
    if not pending or m.phase not in {
        "AWAITING_CONFIRMATION",
        "AWAITING_HIGH_VALUE_CONFIRMATION",
    }:
        return turn.ask(
            "There’s no active preview. Would you like to review your cart for checkout?"
        )
    if turn.key == pending["request"] or turn.arrived <= datetime.fromisoformat(
        pending["shown"]
    ):
        return turn.say("ERROR", "Please respond to the latest confirmation request.")
    if datetime.now(UTC) >= datetime.fromisoformat(pending["expires"]):
        return await preview(turn, m)
    try:
        credential = vault(turn).decrypt(pending["sealed"].encode()).decode()
    except InvalidToken:
        return await preview(turn, m)
    if pending["extra"] and m.phase == "AWAITING_CONFIRMATION":
        m.phase = "AWAITING_HIGH_VALUE_CONFIRMATION"
        pending.update(request=turn.key, shown=datetime.now(UTC).isoformat())
        return turn.say(
            "CONFIRMATION_REQUIRED",
            f"This order totals ₹{pending['total']}. Please confirm again to place it for that amount.",
        )
    m.phase = "PROCESSING"
    try:
        if pending["extra"]:
            ack = await turn.tools.checkout(
                "confirm_high_value_order",
                confirmation_id=credential,
                acknowledged_total=pending["total"],
            )
            if (
                ack["confirmation_status"] != "READY"
                or ack["total"] != pending["total"]
            ):
                raise ToolFailure("TOTAL_MISMATCH")
        result = await turn.tools.checkout("place_order", confirmation_id=credential)
    except ToolFailure as exc:
        invalidate(m, "PREVIEW_REQUIRED")
        if exc.code in {
            "CONFIRMATION_EXPIRED",
            "CART_CHANGED",
            "INVALID_CONFIRMATION",
            "PRICE_CHANGED",
            "DELIVERY_DETAILS_CHANGED",
        }:
            return await preview(turn, m)
        raise
    invalidate(m, "COMPLETED")
    m.order = public(result)
    m.cart = m.last_item = None
    turn.answer.order_status = m.order
    turn.say(
        "ORDER_PLACED", f"Order {m.order['reference']} placed for ₹{m.order['total']}."
    )
