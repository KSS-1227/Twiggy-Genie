from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


def clean(value):
    if type(value) is int:
        return str(value)
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("Expected nonempty text")
    return value.strip()


def key(value):
    return " ".join(clean(value).casefold().split())


def boolean(value):
    if isinstance(value, bool):
        return value
    token = key(value)
    if token not in {"yes", "no", "1", "0", "true", "false"}:
        raise ValueError("Ambiguous boolean")
    return token in {"yes", "1", "true"}


def labels(values):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError("Expected a list of labels")
    return sorted({key(v) for v in values})


Identifier = Annotated[str, BeforeValidator(clean)]
Flag = Annotated[bool, BeforeValidator(boolean)]
Labels = Annotated[list[str], BeforeValidator(labels)]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", hide_input_in_errors=True, allow_inf_nan=False
    )
    source: Annotated[Literal["synthetic", "official"], BeforeValidator(key)]
    external_id: Identifier


class Entry(Record):
    name: str
    description: str | None = None
    rating: Decimal | None = Field(None, ge=0, le=5, decimal_places=3)
    available: Flag

    @field_validator("name", "description")
    @classmethod
    def display(cls, v):
        if v is not None and ("\x00" in v or not v.strip()):
            raise ValueError("Invalid display text")
        return v


class RestaurantRecord(Entry):
    city: Identifier
    cuisines: Labels = Field(min_length=1)
    latitude: Decimal = Field(ge=-90, le=90, decimal_places=7)
    longitude: Decimal = Field(ge=-180, le=180, decimal_places=7)
    hours: dict | None = None


class DishRecord(Entry):
    restaurant_external_id: Identifier
    category: Identifier
    cuisine: Identifier | None = None
    price_paise: int = Field(strict=True, ge=0, le=2**63 - 1)
    diet: Literal["veg", "egg", "nonveg"] | None = None
    jain: Flag | None = None
    spice: Literal["mild", "medium", "spicy"] | None = None
    allergens: Labels | None = None
    prep_minutes: int = Field(gt=0, le=2147483647, strict=True)

    @field_validator("diet", mode="before")
    @classmethod
    def classification(cls, value):
        if value is None:
            return None
        token = key(value)
        return {
            "vegetarian": "veg",
            "non-veg": "nonveg",
            "non vegetarian": "nonveg",
            "non-vegetarian": "nonveg",
            "egg-containing": "egg",
        }.get(token, token)

    @field_validator("allergens", mode="after")
    @classmethod
    def allergens_known(cls, value):
        if value is None:
            return None
        if set(value) & {
            "none",
            "unknown",
            "n/a",
            "null",
            "-",
            "free",
            "allergen-free",
        } or any("," in v or ";" in v or "|" in v for v in value):
            raise ValueError("Use null for unknown allergens or [] for known empty")
        aliases = {"peanut": "peanuts", "milk": "dairy", "eggs": "egg"}
        return sorted({aliases.get(v, v) for v in value})

    @field_validator("spice", mode="before")
    @classmethod
    def heat(cls, value):
        if value is None:
            return None
        token = key(value)
        return {"hot": "spicy", "low": "mild", "moderate": "medium"}.get(token, token)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.jain and self.diet != "veg":
            raise ValueError("Jain requires vegetarian classification")
        if self.allergens is not None:
            if self.diet == "veg" and "egg" in self.allergens:
                raise ValueError("Vegetarian dish contains egg")
            if self.diet == "egg" and "egg" not in self.allergens:
                raise ValueError("Egg missing from known allergens")
        return self


class Intent(Record):
    text: Identifier


class Dataset(BaseModel):
    restaurants: list[RestaurantRecord] = Field(min_length=1)
    dishes: list[DishRecord] = Field(min_length=1)

    @property
    def source(self):
        return self.restaurants[0].source

    @model_validator(mode="after")
    def references(self) -> Self:
        ids = set()
        dishes = set()
        for r in self.restaurants:
            if r.source != self.source or key(r.external_id) in ids:
                raise ValueError("Mixed sources or duplicate restaurant ID")
            ids.add(key(r.external_id))
        for d in self.dishes:
            parent = key(d.restaurant_external_id)
            pair = (parent, key(d.external_id))
            if parent not in ids or d.source != self.source:
                raise ValueError(
                    f"Unknown restaurant or source for dish {d.external_id}"
                )
            if pair in dishes:
                raise ValueError(f"Duplicate dish {pair}")
            dishes.add(pair)
        return self
