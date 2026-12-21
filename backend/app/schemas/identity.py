from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_serializer,
    model_validator,
)

from app.core.money import to_paise
from app.core.normalization import Labels, canonical_allergens


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid", hide_input_in_errors=True, allow_inf_nan=False
    )


class Credentials(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=1024)


class Refresh(Input):
    refresh_token: SecretStr = Field(min_length=1, max_length=8192)


class Principal(BaseModel):
    user_id: UUID
    user_type: Literal["regular", "evaluation"]
    email_verified: bool = False
    session_id: UUID | None = Field(default=None, exclude=True)


class SessionResult(BaseModel):
    verification_required: bool
    access_token: str | None = Field(default=None, repr=False)
    refresh_token: str | None = Field(default=None, repr=False)
    expires_in: int | None = None
    user: Principal | None = None


class TokenResult(BaseModel):
    token: str = Field(repr=False)


def valid_budget(value: Decimal) -> Decimal:
    to_paise(value)
    return value


def valid_allergens(values: list[str]) -> list[str]:
    if any(len(v) > 100 for v in values):
        raise ValueError("Allergen too long")
    return canonical_allergens(values)


Budget = Annotated[Decimal, Field(ge=0, decimal_places=2), AfterValidator(valid_budget)]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Short = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]+$"
    ),
]
Allergens = Annotated[Labels, Field(max_length=100), AfterValidator(valid_allergens)]


class Evaluation(Input):
    diet: Diet
    city: Short
    allergens: Allergens
    budget: Budget


class ProfileFields(Input):
    display_name: Short | None = None
    city: Short | None = None
    diet: Diet | None = None
    allergens: Allergens | None = None
    default_budget: Budget | None = None


Latitude = Annotated[Decimal, Field(ge=-90, le=90, decimal_places=7)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, decimal_places=7)]
Details = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]+$"
    ),
]


class NewAddress(Input):
    label: Short
    details: Details
    city: Short
    latitude: Latitude
    longitude: Longitude
    is_default: StrictBool = False


class AddressResult(NewAddress):
    model_config = ConfigDict(from_attributes=True)
    id: UUID

    @field_serializer("latitude", "longitude")
    def coordinate(self, value: Decimal) -> float:
        return float(value)


class AddressPatch(Input):
    label: Short | None = None
    details: Details | None = None
    city: Short | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    is_default: StrictBool | None = None

    @model_validator(mode="after")
    def required_values(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set
        ):
            raise ValueError("Supply non-null address fields")
        return self
