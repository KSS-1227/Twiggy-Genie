from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.identity import Input


class Chat(Input):
    conversation_id: UUID | None = None
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    client_message_id: str = Field(
        min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._:-]+$"
    )


class Intent(Input):
    model_config = ConfigDict(strict=True)
    action: Literal[
        "search",
        "menu",
        "add",
        "set",
        "increase",
        "remove",
        "decrease",
        "replace",
        "clear",
        "cart",
        "checkout",
        "reject",
        "track",
        "cancel",
        "history",
        "reply",
        "chat",
    ]
    query: str | None = None
    target: str | None = None
    restaurant: str | None = None
    cuisine: str | None = None
    diet: Literal["veg", "nonveg", "eggetarian", "jain"] | None = None
    allergens: list[str] = Field(default_factory=list, max_length=20)
    excluded: list[str] = Field(default_factory=list, max_length=20)
    budget: float | None = Field(None, gt=0, le=10000000)
    strict_budget: bool = False
    eta: int | None = Field(None, ge=1, le=1440)
    spice: Literal["spicy", "medium", "mild"] | None = None
    quantity: int | None = Field(None, ge=1, le=1000)
    ordinal: int | None = Field(None, ge=1, le=50)
    faster: bool = False
    cheaper: bool = False
    hotter: bool = False
    milder: bool = False
    same_restaurant: bool = False
    more: bool = False
    language: Literal["en", "hinglish"] = "en"


class Preferences(BaseModel):
    cuisine: str | None = None
    query: str | None = None
    restaurant: str | None = None
    diet: str | None = None
    allergens: list[str] = []
    excluded: list[str] = []
    budget: Decimal | None = None
    eta: int | None = None
    spice: str | None = None
    quantity: int = 1


class Memory(BaseModel):
    intent: str = "chat"
    preferences: Preferences = Preferences()
    results: list[dict] = []
    offset: int = 0
    menu_id: str | None = None
    selected: dict | None = None
    last_item: str | None = None
    cart: dict | None = None
    order: dict | None = None
    orders: list[dict] = []
    clarification: str | None = None
    resume: Intent | None = None
    source_choices: list[str] = []
    source_spice: str | None = None
    dish_choice: bool = False
    search_offer: bool = False
    offer_expires: datetime | None = None
    proposal_cart: str | None = None
    proposal_version: int | None = None
    language: str = "en"
    phase: Literal[
        "IDLE",
        "PREVIEW_REQUIRED",
        "AWAITING_CONFIRMATION",
        "AWAITING_HIGH_VALUE_CONFIRMATION",
        "PROCESSING",
        "COMPLETED",
        "CANCELLED",
    ] = "IDLE"
    pending: dict | None = None
    last_results: dict = {}


class Usage(BaseModel):
    tool_calls: int = 0
    llm_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float = 0
    estimated_cost_usd: float | None = None


class Answer(BaseModel):
    conversation_id: UUID
    message: str
    response_type: Literal[
        "TEXT",
        "RECOMMENDATIONS",
        "CART_UPDATED",
        "ORDER_PREVIEW",
        "CONFIRMATION_REQUIRED",
        "ORDER_PLACED",
        "ORDER_TRACKING",
        "CLARIFICATION",
        "ERROR",
    ] = "TEXT"
    recommendations: list[dict] = []
    cart: dict | None = None
    order_preview: dict | None = None
    order_status: dict | None = None
    clarification: str | None = None
    pending_action: str | None = None
    tool_trace: list[dict] = []
    usage: Usage = Usage()
