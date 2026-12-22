from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr

from app.schemas.cart import CartView, RestaurantInfo
from app.schemas.identity import Budget, Details, Input


class PreviewRequest(Input):
    pass


class Placement(Input):
    confirmation_id: SecretStr = Field(min_length=1, max_length=256)


class Additional(Placement):
    acknowledged_total: Budget


class Cancellation(Input):
    reason: Details | None = None


class Destination(BaseModel):
    simulated: bool
    address_id: UUID | None = None
    label: str
    details: str | None = None
    city: str
    latitude: float
    longitude: float


class ValidationSummary(BaseModel):
    diet_compatible: bool
    allergen_conflict: bool
    within_budget: bool | None
    within_deadline: bool | None


class Preview(CartView):
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    cart_version: int
    delivery_destination: Destination
    confirmation_status: Literal["READY", "EXTRA_CONFIRMATION_REQUIRED"]
    validation_summary: ValidationSummary


class Acknowledged(BaseModel):
    confirmation_status: Literal["READY"] = "READY"
    total: Decimal
    expires_at: datetime


Status = Literal[
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]


class StatusEvent(BaseModel):
    order_id: UUID
    previous_status: Status | None
    status: Status
    timestamp: datetime


class PurchasedItem(BaseModel):
    dish_id: UUID
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    diet: str | None
    jain: bool | None
    allergens: list[str] | None


class OrderView(BaseModel):
    order_id: UUID
    reference: str
    restaurant: RestaurantInfo
    items: list[PurchasedItem]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    status: Status
    timeline: list[StatusEvent]
    delivery_destination: Destination
    estimated_delivery_at: datetime
    estimated_delivery_minutes: int
    can_cancel: bool
    cancelled_at: datetime | None
    cancellation_reason: str | None
    created_at: datetime
    updated_at: datetime


class History(BaseModel):
    items: list[OrderView]
    total: int
    page: int
    page_size: int
    total_pages: int
