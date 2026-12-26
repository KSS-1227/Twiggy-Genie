from datetime import datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, relationship
from sqlalchemy.orm import mapped_column as col

from app.db.session import Base


def ref(table, **kw):
    return col(sa.ForeignKey(f"twiggy.{table}.id", ondelete="RESTRICT"), **kw)


def choice(field, *values):
    return sa.CheckConstraint(f"{field} IN {values!r}")


def amount(field, **kw):
    return col(sa.BigInteger, sa.CheckConstraint(f"{field} >= 0"), **kw)


def timestamp():
    return col(sa.DateTime(timezone=True))


class Entity(Base):
    __abstract__ = True
    id: Mapped[UUID] = col(
        primary_key=True, server_default=sa.text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = col(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class Mutable(Entity):
    __abstract__ = True
    updated_at: Mapped[datetime] = col(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )


class Location:
    latitude: Mapped[Decimal] = col(
        sa.Numeric(10, 7), sa.CheckConstraint("latitude BETWEEN -90 AND 90")
    )
    longitude: Mapped[Decimal] = col(
        sa.Numeric(10, 7), sa.CheckConstraint("longitude BETWEEN -180 AND 180")
    )
    city: Mapped[str]


class User(Mutable):
    __tablename__ = "users"
    supabase_id: Mapped[UUID | None] = col(unique=True)
    user_type: Mapped[str] = col(choice("user_type", "regular", "evaluation"))
    active: Mapped[bool] = col(server_default=sa.true())
    eval_digest: Mapped[bytes | None] = col(unique=True)
    eval_expires_at: Mapped[datetime | None] = timestamp()
    __table_args__ = (
        sa.CheckConstraint(
            "(eval_digest IS NULL AND eval_expires_at IS NULL) OR "
            "(user_type='evaluation' AND supabase_id IS NULL AND eval_digest IS NOT NULL "
            "AND octet_length(eval_digest)=32 AND eval_expires_at IS NOT NULL)",
            name="evaluation_credentials",
        ),
    )
    profile: Mapped["Profile | None"] = relationship(back_populates="user")


class RevokedSession(Base):
    __tablename__ = "revoked_sessions"
    session_id: Mapped[UUID] = col(primary_key=True)
    revoked_at: Mapped[datetime] = col(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class Profile(Mutable):
    __tablename__ = "profiles"
    user_id: Mapped[UUID] = ref("users", unique=True)
    user: Mapped[User] = relationship(back_populates="profile")
    display_name: Mapped[str | None]
    city: Mapped[str | None]
    diet: Mapped[str | None] = col(
        choice("diet", "veg", "jain", "eggetarian", "nonveg")
    )
    allergens: Mapped[list[str] | None] = col(ARRAY(sa.Text))
    default_budget_paise: Mapped[int | None] = amount("default_budget_paise")


class Address(Location, Mutable):
    __tablename__ = "addresses"
    user_id: Mapped[UUID] = ref("users", index=True)
    label: Mapped[str]
    details: Mapped[str]
    is_default: Mapped[bool] = col(server_default=sa.false())
    __table_args__ = (
        sa.Index(
            "one_default_address",
            "user_id",
            unique=True,
            postgresql_where=sa.text("is_default"),
        ),
    )


class Catalogue(Mutable):
    __abstract__ = True
    external_id: Mapped[str] = col(sa.CheckConstraint("btrim(external_id) <> ''"))
    name: Mapped[str]
    description: Mapped[str | None]
    rating: Mapped[Decimal | None] = col(
        sa.Numeric(4, 3), sa.CheckConstraint("rating BETWEEN 0 AND 5")
    )
    available: Mapped[bool]


class Restaurant(Location, Catalogue):
    __tablename__ = "restaurants"
    source: Mapped[str] = col(sa.CheckConstraint("btrim(source) <> ''"))
    cuisines: Mapped[list[str]] = col(
        ARRAY(sa.Text), sa.CheckConstraint("cardinality(cuisines)>0")
    )
    hours: Mapped[dict | None] = col(JSONB)
    retired_at: Mapped[datetime | None] = timestamp()
    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant", passive_deletes="all"
    )
    __table_args__ = (
        sa.UniqueConstraint("source", "external_id"),
        sa.Index("city_availability", "city", "available"),
        sa.Index("restaurant_cuisines", "cuisines", postgresql_using="gin"),
        sa.Index("restaurant_rating", "rating"),
    )


class Dish(Catalogue):
    __tablename__ = "dishes"
    restaurant_id: Mapped[UUID] = ref("restaurants")
    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
    category: Mapped[str]
    cuisine: Mapped[str | None]
    price_paise: Mapped[int] = amount("price_paise", index=True)
    diet: Mapped[str | None] = col(choice("diet", "veg", "egg", "nonveg"), index=True)
    jain: Mapped[bool | None]
    spice: Mapped[str | None] = col(choice("spice", "mild", "medium", "spicy"))
    allergens: Mapped[list[str] | None] = col(ARRAY(sa.Text))
    prep_minutes: Mapped[int] = col(sa.CheckConstraint("prep_minutes > 0"))
    __table_args__ = (
        sa.UniqueConstraint("restaurant_id", "external_id"),
        sa.CheckConstraint("jain IS NOT TRUE OR diet IS NOT DISTINCT FROM 'veg'"),
    )


class Cart(Mutable):
    __tablename__ = "carts"
    source_group_id: Mapped[UUID | None] = ref("group_carts", unique=True)
    budget_paise: Mapped[int | None] = amount("budget_paise")
    max_eta_minutes: Mapped[int | None] = col(
        sa.CheckConstraint("max_eta_minutes BETWEEN 1 AND 1440")
    )
    deliver_by: Mapped[datetime | None] = timestamp()
    user_id: Mapped[UUID] = ref("users")
    restaurant_id: Mapped[UUID | None] = ref("restaurants")
    status: Mapped[str] = col(
        choice("status", "active", "converted", "abandoned"), server_default="active"
    )
    version: Mapped[int] = col(
        sa.BigInteger, sa.CheckConstraint("version>=0"), server_default="0"
    )
    __table_args__ = (
        sa.UniqueConstraint("user_id", "id"),
        sa.Index(
            "one_active_cart",
            "user_id",
            unique=True,
            postgresql_where=sa.text("status='active'"),
        ),
    )


class CartRequest(Entity):
    __tablename__ = "cart_requests"
    user_id: Mapped[UUID] = ref("users")
    key_digest: Mapped[bytes]
    payload_digest: Mapped[bytes]
    __table_args__ = (sa.UniqueConstraint("user_id", "key_digest"),)


class CartItem(Mutable):
    __tablename__ = "cart_items"
    cart_id: Mapped[UUID] = ref("carts")
    dish_id: Mapped[UUID] = ref("dishes")
    quantity: Mapped[int] = col(sa.CheckConstraint("quantity>0"))
    selected_price_paise: Mapped[int | None] = amount("selected_price_paise")
    __table_args__ = (sa.UniqueConstraint("cart_id", "dish_id"),)


class OrderConfirmation(Mutable):
    __tablename__ = "order_confirmations"
    preview_snapshot: Mapped[dict | None] = col(JSONB)
    user_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    cart_version: Mapped[int] = col(
        sa.BigInteger, sa.CheckConstraint("cart_version>=0")
    )
    token_digest: Mapped[bytes] = col(
        sa.CheckConstraint("octet_length(token_digest)=32"), unique=True
    )
    verified_total_paise: Mapped[int] = amount("verified_total_paise")
    expires_at: Mapped[datetime] = timestamp()
    state: Mapped[str] = col(
        choice("state", "pending", "confirmed", "consumed", "expired", "revoked"),
        server_default="pending",
    )
    additional_required: Mapped[bool]
    additional_confirmed: Mapped[bool] = col(server_default=sa.false())
    consumed_at: Mapped[datetime | None] = timestamp()
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["user_id", "cart_id"],
            ["twiggy.carts.user_id", "twiggy.carts.id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("user_id", "id"),
        sa.CheckConstraint("expires_at > created_at"),
        sa.CheckConstraint("verified_total_paise <= 200000 OR additional_required"),
        sa.CheckConstraint("(state='consumed') = (consumed_at IS NOT NULL)"),
        sa.CheckConstraint(
            "consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at AND (NOT additional_required OR additional_confirmed))"
        ),
    )


STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
)


class Order(Mutable):
    __tablename__ = "orders"
    restaurant_snapshot: Mapped[dict | None] = col(JSONB)
    idempotency_digest: Mapped[bytes | None]
    user_id: Mapped[UUID]
    restaurant_id: Mapped[UUID] = ref("restaurants")
    reference: Mapped[str] = col(unique=True)
    confirmation_id: Mapped[UUID] = col(unique=True)
    status: Mapped[str] = col(choice("status", *STATUSES), server_default="PLACED")
    subtotal_paise: Mapped[int] = amount("subtotal_paise")
    delivery_paise: Mapped[int] = amount("delivery_paise", server_default="0")
    total_paise: Mapped[int] = amount("total_paise")
    address_snapshot: Mapped[dict] = col(JSONB(none_as_null=True))
    estimated_delivery_at: Mapped[datetime] = timestamp()
    cancelled_at: Mapped[datetime | None] = timestamp()
    cancellation_reason: Mapped[str | None]
    items: Mapped[list["OrderItem"]] = relationship(passive_deletes="all")
    events: Mapped[list["OrderStatusHistory"]] = relationship(passive_deletes="all")
    __table_args__ = (
        sa.UniqueConstraint(
            "user_id", "idempotency_digest", name="order_retry_per_owner"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "confirmation_id"],
            ["twiggy.order_confirmations.user_id", "twiggy.order_confirmations.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("total_paise=subtotal_paise+delivery_paise"),
        sa.CheckConstraint("(status='CANCELLED')=(cancelled_at IS NOT NULL)"),
        sa.Index("orders_user_created", "user_id", "created_at"),
    )


class OrderItem(Entity):
    __tablename__ = "order_items"
    order_id: Mapped[UUID] = ref("orders", index=True)
    dish_id: Mapped[UUID] = ref("dishes")
    dish_name: Mapped[str]
    unit_price_paise: Mapped[int] = amount("unit_price_paise")
    quantity: Mapped[int] = col(sa.CheckConstraint("quantity>0"))
    diet_snapshot: Mapped[dict | None] = col(JSONB)
    line_total_paise: Mapped[int] = amount("line_total_paise")
    __table_args__ = (sa.CheckConstraint("line_total_paise=unit_price_paise*quantity"),)


class OrderStatusHistory(Entity):
    __tablename__ = "order_status_history"
    order_id: Mapped[UUID] = ref("orders")
    previous_status: Mapped[str | None] = col(choice("previous_status", *STATUSES))
    new_status: Mapped[str] = col(choice("new_status", *STATUSES))
    event_metadata: Mapped[dict | None] = col(JSONB)
    __table_args__ = (
        sa.Index("order_timeline", "order_id", "created_at"),
        sa.UniqueConstraint("order_id", "new_status", name="order_status_once"),
    )


class Conversation(Mutable):
    __tablename__ = "conversations"
    user_id: Mapped[UUID] = ref("users", index=True)
    state: Mapped[dict | None] = col(JSONB)
    messages: Mapped[list["Message"]] = relationship(passive_deletes="all")


class Message(Entity):
    __tablename__ = "messages"
    conversation_id: Mapped[UUID] = ref("conversations")
    role: Mapped[str] = col(choice("role", "user", "assistant", "tool", "system"))
    content: Mapped[str]
    tool_metadata: Mapped[dict | None] = col(JSONB)
    __table_args__ = (
        sa.Index("conversation_timeline", "conversation_id", "created_at"),
    )

class GroupCart(Entity):
    __tablename__ = "group_carts"
    budget_paise: Mapped[int | None] = amount("budget_paise")
    host_id: Mapped[UUID] = ref("users")
    invite_digest: Mapped[bytes | None] = col(unique=True)
    version: Mapped[int] = col(sa.BigInteger)
    closed: Mapped[bool]
    members: Mapped[dict] = col(JSONB)
