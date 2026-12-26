from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.core.money import MAX_PAISE, to_paise, to_rupees
from app.core.normalization import key
from app.models import Cart, Dish, Profile, Restaurant
from app.schemas.cart import CartView, Constraints, Issue, Line, RestaurantInfo
from app.services.delivery import Location, haversine, is_open, travel_minutes

MESSAGES = {
    "GROUP_CART_LOCKED": "This transferred basket is reserved for group checkout. Clear it before adding personal items.",
    "GROUP_ASSIGNMENT_CHANGED": "Group allocations no longer match this cart. Clear it and start a new group.",
    "DIET_CONFLICT": "Choose a dish compatible with your dietary profile.",
    "ALLERGEN_CONFLICT": "This dish contains an excluded allergen.",
    "ALLERGEN_DATA_UNKNOWN": "Allergen information is incomplete. Choose a different dish.",
    "BUDGET_EXCEEDED": "The proposed cart exceeds the active budget.",
    "BUDGET_AUTHORIZATION_REQUIRED": "Explicitly authorize a higher budget before increasing the limit.",
    "RESTAURANT_CLOSED": "The restaurant is currently closed.",
    "DISH_UNAVAILABLE": "This dish is not available.",
    "RESTAURANT_MISMATCH": "Choose a dish from the current restaurant or clear the cart first.",
    "CITY_MISMATCH": "Set a delivery city matching the restaurant and default address.",
    "INVALID_QUANTITY": "Choose a positive whole quantity within the configured limit.",
    "CART_VERSION_CONFLICT": "The cart has changed. Reload it and retry.",
    "ETA_EXCEEDED": "Estimated delivery exceeds your active time limit.",
    "ETA_UNKNOWN": "Confirm your delivery location so I can calculate the delivery time.",
    "STALE_CONSTRAINTS": "The delivery limit changed. Refresh your cart and search again.",
    "IDEMPOTENCY_CONFLICT": "This key was used for another request. Use a new key.",
    "CART_ITEM_NOT_FOUND": "The requested cart item was not found.",
    "INACTIVE_USER": "This account is not available.",
    "PROFILE_INCOMPLETE": "Complete your dietary profile and allergen preferences first.",
    "TOTAL_OUT_OF_RANGE": "Reduce the order total.",
}


class CartError(Exception):
    def __init__(self, code, status=409, **details):
        self.code = code
        self.status = status
        self.details = details
        message = MESSAGES[code]
        if code == "BUDGET_EXCEEDED" and details.get("group_budget"):
            message = f"Group total exceeds the budget by ₹{details['amount_exceeded']}. Update budget or edit group basket."
        if (
            code == "ETA_EXCEEDED"
            and details.get("estimated_delivery_minutes") is not None
        ):
            message = eta_message(
                details["estimated_delivery_minutes"], details["eta_limit_minutes"]
            )
        if details.get("participant"):
            message = f"{details['participant']} · {details.get('dish_name') or 'group items'}: {message}"
        super().__init__(message)


def eta_message(estimate, limit):
    if limit < 1:
        return f"Estimated delivery is {estimate} minutes. Your delivery deadline has passed."
    return (
        f"Estimated delivery is {estimate} minutes. Your current limit is {limit} minutes. "
        "Choose a faster dish or explicitly change your delivery limit."
    )


@dataclass(frozen=True)
class Limits:
    explicit: int | None
    minutes: int | None
    deadline: datetime | None

    def budget(self, profile: Profile):
        return (
            self.explicit if self.explicit is not None else profile.default_budget_paise
        )

    def change(self, cmd: Constraints, profile: Profile, *, edit_eta=False):
        budget = self.explicit
        current = self.budget(profile)
        if cmd.budget is not None:
            budget = to_paise(cmd.budget)
            if (
                current is not None
                and budget > current
                and not cmd.authorize_budget_change
            ):
                raise CartError(
                    "BUDGET_AUTHORIZATION_REQUIRED", active_budget=to_rupees(current)
                )
        minutes = self.minutes
        if edit_eta and "max_eta_minutes" in cmd.model_fields_set:
            minutes = cmd.max_eta_minutes
        elif cmd.max_eta_minutes is not None:
            if minutes is not None and cmd.max_eta_minutes > minutes:
                raise CartError("STALE_CONSTRAINTS")
            minutes = cmd.max_eta_minutes
        return replace(
            self,
            explicit=budget,
            minutes=minutes,
            deadline=cmd.deliver_by.astimezone(UTC)
            if cmd.deliver_by
            else self.deadline,
        )

    def eta_limit(self, now):
        minutes = self.minutes
        if self.deadline:
            remaining = (self.deadline - now) // timedelta(minutes=1)
            minutes = min(minutes, remaining) if minutes is not None else remaining
        return minutes


@dataclass(frozen=True)
class Selection:
    item_id: UUID
    quantity: int


@dataclass(frozen=True)
class Product:
    dish: Dish
    restaurant: Restaurant
    violation: str | None


@dataclass
class Basket:
    profile: Profile
    products: dict[UUID, Product]
    location: Location
    city: str | None
    now: datetime
    speed: float
    quantity_limit: int
    ignore_opening_hours: bool = False
    allocations: dict = field(default_factory=dict)

    def total(self, selections):
        return sum(
            self.products[k].dish.price_paise * v.quantity
            for k, v in selections.items()
        )

    def evaluate(
        self, cart: Cart, selections: dict[UUID, Selection], limits: Limits
    ) -> CartView:
        issues = []

        def flag(code, dish_id=None):
            issues.append(Issue(code=code, message=MESSAGES[code], dish_id=dish_id))

        restaurant = None
        eta = None
        lines = []
        if selections:
            r = self.products[next(iter(selections))].restaurant
            opened = r.retired_at is None and is_open(
                r.available, r.hours, self.now, ignore_hours=self.ignore_opening_hours
            )
            restaurant = RestaurantInfo(
                restaurant_id=r.id, name=r.name, city=r.city, available=opened
            )
            if self.profile.diet is None or self.profile.allergens is None:
                flag("PROFILE_INCOMPLETE")
            if self.city != key(r.city):
                flag("CITY_MISMATCH")
            if not opened:
                flag("RESTAURANT_CLOSED")
            for did, selected in selections.items():
                product = self.products[did]
                d = product.dish
                if d.restaurant_id != r.id or (
                    cart.restaurant_id and d.restaurant_id != cart.restaurant_id
                ):
                    flag("RESTAURANT_MISMATCH", did)
                if product.violation:
                    flag(product.violation, did)
                if not 1 <= selected.quantity <= self.quantity_limit:
                    flag("INVALID_QUANTITY", did)
                lines.append(
                    Line(
                        item_id=selected.item_id,
                        allocations=self.allocations.get(did, []),
                        dish_id=d.id,
                        dish_name=d.name,
                        quantity=selected.quantity,
                        unit_price=to_rupees(d.price_paise),
                        line_total=money(d.price_paise * selected.quantity),
                        available=d.available,
                        diet=d.diet,
                        jain=d.jain,
                        allergens=None
                        if product.violation == "ALLERGEN_DATA_UNKNOWN"
                        or (d.allergens and None in d.allergens)
                        else d.allergens,
                        preparation_minutes=d.prep_minutes,
                    )
                )
            if self.location.point and self.city == key(r.city):
                distance = haversine(
                    self.location.point, (float(r.latitude), float(r.longitude))
                )
                eta = max(line.preparation_minutes for line in lines) + travel_minutes(
                    distance, self.speed
                )
            deadline = limits.eta_limit(self.now)
            if deadline is not None:
                if eta is None:
                    flag("ETA_UNKNOWN")
                elif eta > deadline:
                    issues.append(
                        Issue(code="ETA_EXCEEDED", message=eta_message(eta, deadline))
                    )
        amount = self.total(selections)
        budget = limits.budget(self.profile)
        if budget is not None and amount > budget:
            flag("BUDGET_EXCEEDED")
        if amount > MAX_PAISE:
            flag("TOTAL_OUT_OF_RANGE")
        return CartView(
            cart_id=cart.id,
            version=cart.version,
            restaurant=restaurant,
            items=sorted(lines, key=lambda line: line.item_id),
            total_quantity=sum(line.quantity for line in lines),
            subtotal=money(amount),
            delivery_fee=to_rupees(0),
            total=money(amount),
            estimated_delivery_minutes=eta,
            location_source=self.location.source if eta is not None else "unknown",
            location_estimated=eta is not None and self.location.estimated,
            max_eta_minutes=limits.minutes,
            deliver_by=limits.deadline,
            active_budget=to_rupees(budget) if budget is not None else None,
            budget_source="explicit"
            if limits.explicit is not None
            else "profile"
            if budget is not None
            else "none",
            remaining_budget=money(budget - amount) if budget is not None else None,
            requires_extra_confirmation=amount > 200000,
            eligible_for_checkout=bool(lines) and not issues,
            validation_issues=issues,
        )


def money(paise: int) -> Decimal:
    # A negative remaining balance or oversized proposed total must still be reportable.
    return Decimal(paise).scaleb(-2)
