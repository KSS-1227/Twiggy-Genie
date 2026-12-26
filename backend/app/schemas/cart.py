from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StrictBool

from app.schemas.catalogue import BudgetSource, Source
from app.schemas.identity import Budget, Input

Quantity = Annotated[int, Field(strict=True, ge=1, le=1000)]


class Mutation(Input):
    expected_version: int | None = Field(None, ge=0, strict=True)


class Constraints(Mutation):
    budget: Budget | None = None
    authorize_budget_change: StrictBool = False
    max_eta_minutes: int | None = Field(None, strict=True, ge=1, le=1440)
    deliver_by: AwareDatetime | None = None


class Add(Constraints):
    dish_id: UUID
    quantity: Quantity = 1


class SetQuantity(Constraints):
    quantity: Quantity


class Replace(Constraints):
    dish_id: UUID
    quantity: Quantity | None = None


class Issue(BaseModel):
    code: str
    message: str
    dish_id: UUID | None = None


class Allocation(BaseModel):
    participant: str
    diet: str | None
    quantity: int


class Line(BaseModel):
    allocations: list[Allocation] = []
    item_id: UUID
    dish_id: UUID
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    available: bool
    diet: str | None
    jain: bool | None
    allergens: list[str] | None
    preparation_minutes: int


class RestaurantInfo(BaseModel):
    restaurant_id: UUID
    name: str
    city: str
    available: bool


class CartView(BaseModel):
    cart_id: UUID | None
    version: int
    restaurant: RestaurantInfo | None
    items: list[Line]
    total_quantity: int
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    estimated_delivery_minutes: int | None
    location_source: Source
    location_estimated: bool
    max_eta_minutes: int | None
    deliver_by: datetime | None
    active_budget: Decimal | None
    budget_source: BudgetSource
    remaining_budget: Decimal | None
    requires_extra_confirmation: bool
    eligible_for_checkout: bool
    validation_issues: list[Issue]


Action = Literal["view", "add", "set", "remove", "replace", "clear", "update_constraints"]
