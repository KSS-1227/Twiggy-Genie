from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.core.normalization import canonical_allergens, key
from app.schemas.identity import Budget, Diet, Latitude, Longitude

Term = Annotated[str, BeforeValidator(key), Field(max_length=120)]
Spice = Literal["mild", "medium", "spicy"]
Source = Literal[
    "coordinates", "address", "city_reference", "catalogue_center", "unknown"
]
BudgetSource = Literal["explicit", "profile", "none"]


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    q: Term | None = None
    restaurant_name: Term | None = None
    dish_name: Term | None = None
    city: Term | None = None
    cuisine: Term | None = None
    diet: Diet | None = None
    vegetarian: bool | None = None
    jain: bool | None = None
    egg: bool | None = None
    min_price: Budget | None = None
    max_price: Budget | None = None
    budget: Budget | None = None
    min_rating: Decimal | None = Field(None, ge=0, le=5)
    spice: Spice | None = None
    preferred_spice: Spice | None = None
    max_eta_minutes: int | None = Field(None, gt=0, le=1440)
    exclude_allergens: list[str] = Field(default_factory=list, max_length=100)
    available: bool | None = True
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    sort: Literal[
        "recommended", "price_asc", "price_desc", "rating", "fastest", "distance"
    ] = "recommended"
    page: int = Field(1, ge=1, le=10000)
    page_size: int = Field(10, ge=1, le=50)

    @field_validator("diet", "spice", "preferred_spice", "sort", mode="before")
    @classmethod
    def normalize(cls, v):
        return key(v) if v is not None else None

    @field_validator("exclude_allergens", mode="before")
    @classmethod
    def exclusions(cls, values):
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise ValueError("Expected list")
        result = canonical_allergens(
            [key(part) for item in values for part in item.split(",")]
        )
        if any(len(item) > 100 for item in result):
            raise ValueError("Allergen too long")
        return result

    @model_validator(mode="after")
    def limits(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both coordinates")
        if self.min_price is not None and any(
            v is not None and self.min_price > v for v in (self.budget, self.max_price)
        ):
            raise ValueError("Invalid price range")
        if (
            (self.vegetarian or self.jain or self.diet in ("veg", "jain"))
            and (self.egg or self.vegetarian is False)
        ) or (self.diet == "jain" and self.jain is False):
            raise ValueError("Conflicting dietary filters")
        return self


class MatchDetails(BaseModel):
    diet_compatible: bool
    allergen_conflict: bool
    within_budget: bool | None
    budget_remaining: Decimal | None
    within_eta: bool | None
    minutes_saved: int | None


class DishResult(BaseModel):
    dish_external_id: str | None = None
    restaurant_external_id: str | None = None
    dish_id: UUID
    restaurant_id: UUID
    restaurant_name: str
    restaurant_open: bool
    dish_name: str
    category: str
    cuisine: str | None
    diet: Literal["veg", "egg", "nonveg"]
    jain: bool | None
    spice: Spice | None
    allergens: list[str]
    price: Decimal
    rating: float | None
    prep_minutes: int
    travel_minutes: int | None
    eta_minutes: int | None
    distance_km: float | None
    location_source: Source
    location_estimated: bool
    match_details: MatchDetails


class RestaurantResult(BaseModel):
    restaurant_external_id: str | None = None
    restaurant_id: UUID
    name: str
    city: str
    cuisines: list[str]
    rating: float | None
    available: bool
    distance_km: float | None
    location_source: Source
    location_estimated: bool
    eta_minutes: int | None
    matching_dish_count: int
    recommended_dish: DishResult


class Results[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
    total_pages: int
    budget: Decimal | None
    budget_source: BudgetSource
    suggestions: list[
        Literal["increase_budget", "increase_eta", "change_cuisine", "change_spice"]
    ]
