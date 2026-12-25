from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StrictBool

from app.schemas.cart import Mutation, Quantity
from app.schemas.catalogue import DishResult, Spice, Term
from app.schemas.identity import Budget, Diet, Input
from app.schemas.orders import Cancellation, Placement

Retry = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[!-~]+$")]
Eta = Annotated[int, Field(strict=True, ge=1, le=1440)]


class Filters(Input):
    query: Term | None = None
    city: Term | None = None
    cuisine: Term | None = None
    diet: Diet | None = None
    max_price: Budget | None = None
    min_rating: Decimal | None = Field(None, ge=0, le=5)
    spice_level: Spice | None = None
    max_eta_minutes: Eta | None = None
    excluded_allergens: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=100
    )
    available_only: StrictBool = True
    sort_by: Literal[
        "recommended", "price_asc", "price_desc", "rating", "fastest", "distance"
    ] = "recommended"
    limit: int = Field(10, strict=True, ge=1, le=50)
    offset: int = Field(0, strict=True, ge=0, le=499999)


class Menu(Filters):
    restaurant_id: UUID | Annotated[str, Field(pattern=r"^R[0-9]{3}$")]


class Dish(DishResult):
    available: bool


class Page[T](BaseModel):
    items: list[T]
    limit: int
    offset: int
    total: int
    budget: Decimal | None
    budget_source: str
    suggestions: list[str]


class Change(Mutation):
    idempotency_key: Retry | None = None


class UpdateConstraints(Change):
    budget: Budget | None = None
    authorize_budget_change: StrictBool = False
    max_eta_minutes: Eta | None = None
    deliver_by: AwareDatetime | None = None


class Item(Change):
    item_id: UUID


class Constraints(Change):
    budget: Budget | None = None
    max_eta_minutes: Eta | None = None
    deliver_by: AwareDatetime | None = None


class Add(Constraints):
    dish_id: UUID | Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
    quantity: Quantity = 1


class Update(Constraints, Item):
    quantity: Quantity


class Replace(Constraints, Item):
    dish_id: UUID | Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
    quantity: Quantity | None = None


class Place(Placement):
    idempotency_key: Retry | None = None


class Track(Input):
    order_id: UUID


class Cancel(Cancellation, Track):
    pass


class History(Input):
    page: int = Field(1, strict=True, ge=1, le=10000)
    page_size: int = Field(10, strict=True, ge=1, le=50)


DESCRIPTIONS = {
    "query": "Search restaurant and dish names.",
    "restaurant_id": "Restaurant UUID or official restaurant code such as R001.",
    "dish_id": "Dish UUID or official dish code such as D0001.",
    "item_id": "Cart line UUID from view_cart.",
    "order_id": "Order UUID from placement or history.",
    "confirmation_id": "Single-use checkout credential from preview_order, valid until expires_at.",
    "expected_version": "Require this cart version to prevent stale updates.",
    "idempotency_key": "Reuse only for an identical retry of this operation.",
    "budget": "Spending ceiling in rupees. Cannot raise an existing limit.",
    "acknowledged_total": "Exact preview total in rupees explicitly acknowledged by the user.",
    "diet": "Dietary category. Profile restrictions still apply.",
    "excluded_allergens": "Additional allergens to exclude alongside profile allergies.",
    "max_eta_minutes": "Maximum time until delivery in minutes.",
    "deliver_by": "Delivery deadline including timezone.",
    "available_only": "Set false to include closed restaurants in browsing.",
    "offset": "Number of matching records to skip.",
    "limit": "Maximum records to return.",
    "quantity": "Number of units of this dish.",
    "recommended_dish": "Best eligible dish for these filters. Use get_menu for more matches.",
    "sort_by": "Primary ranking of eligible matches.",
    "reason": "Optional explanation for cancellation.",
    "spice_level": "Required dish heat level.",
    "min_rating": "Minimum rating on a five-point scale.",
    "max_price": "Maximum dish price in rupees.",
    "total": "Total payable in rupees including delivery.",
    "eta_minutes": "Estimated minutes until delivery, if known.",
    "available": "Currently available for ordering.",
    "version": "Cart revision for expected_version.",
    "requires_extra_confirmation": "An explicit total acknowledgement is required before placement.",
}


def schema(model, mode):
    result = model.model_json_schema(mode=mode)
    for obj in [result, *result.get("$defs", {}).values()]:
        fields = obj.get("properties", {})
        for name, field in fields.items():
            label = name.replace("_", " ").capitalize()
            if name in {
                "price",
                "unit_price",
                "subtotal",
                "delivery_fee",
                "line_total",
                "active_budget",
                "remaining_budget",
                "budget_remaining",
            }:
                label += " in rupees"
            field.setdefault("description", DESCRIPTIONS.get(name, label + "."))
        if "total" in fields and "items" in fields and "subtotal" not in fields:
            fields["total"]["description"] = "Matching records across all pages."
    return result
