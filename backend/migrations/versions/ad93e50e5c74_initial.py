"""initial

Revision ID: ad93e50e5c74
Revises:
Create Date: 2026-12-21 07:26:16.360807

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "ad93e50e5c74"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA twiggy")
    op.execute("REVOKE ALL ON SCHEMA twiggy FROM PUBLIC")
    op.execute("""
    DO $$
    DECLARE api_role text;
    BEGIN
        FOR api_role IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role')
        LOOP
            EXECUTE format('REVOKE ALL ON SCHEMA twiggy FROM %I', api_role);
        END LOOP;
    END $$;
    """)
    op.create_table(
        "restaurants",
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("cuisines", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("hours", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("rating", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(source) <> ''"),
        sa.CheckConstraint("cardinality(cuisines)>0"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180"),
        sa.CheckConstraint("btrim(external_id) <> ''"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "external_id"),
        schema="twiggy",
    )
    op.create_index(
        "city_availability",
        "restaurants",
        ["city", "available"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "restaurant_cuisines",
        "restaurants",
        ["cuisines"],
        unique=False,
        schema="twiggy",
        postgresql_using="gin",
    )
    op.create_index(
        "restaurant_rating", "restaurants", ["rating"], unique=False, schema="twiggy"
    )
    op.create_table(
        "users",
        sa.Column("supabase_id", sa.Uuid(), nullable=True),
        sa.Column("user_type", sa.String(), nullable=False),
        sa.Column(
            "active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("user_type IN ('regular', 'evaluation')"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("supabase_id"),
        schema="twiggy",
    )
    op.create_table(
        "addresses",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("details", sa.String(), nullable=False),
        sa.Column(
            "is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("latitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["twiggy.users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180"),
        sa.PrimaryKeyConstraint("id"),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_twiggy_addresses_user_id"),
        "addresses",
        ["user_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "one_default_address",
        "addresses",
        ["user_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("is_default"),
    )
    op.create_table(
        "carts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["twiggy.restaurants.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["twiggy.users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('active', 'converted', 'abandoned')"),
        sa.CheckConstraint("version>=0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "id"),
        schema="twiggy",
    )
    op.create_index(
        "one_active_cart",
        "carts",
        ["user_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("status='active'"),
    )
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["twiggy.users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_twiggy_conversations_user_id"),
        "conversations",
        ["user_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "dishes",
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("cuisine", sa.String(), nullable=True),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("diet", sa.String(), nullable=True),
        sa.Column("jain", sa.Boolean(), nullable=True),
        sa.Column("spice", sa.String(), nullable=True),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("rating", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("jain IS NOT TRUE OR diet IS NOT DISTINCT FROM 'veg'"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["twiggy.restaurants.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("price_paise >= 0"),
        sa.CheckConstraint("diet IN ('veg', 'egg', 'nonveg')"),
        sa.CheckConstraint("spice IN ('mild', 'medium', 'spicy')"),
        sa.CheckConstraint("prep_minutes > 0"),
        sa.CheckConstraint("btrim(external_id) <> ''"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("restaurant_id", "external_id"),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_twiggy_dishes_diet"), "dishes", ["diet"], unique=False, schema="twiggy"
    )
    op.create_index(
        op.f("ix_twiggy_dishes_price_paise"),
        "dishes",
        ["price_paise"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("diet", sa.String(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("default_budget_paise", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["twiggy.users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')"),
        sa.CheckConstraint("default_budget_paise >= 0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
        schema="twiggy",
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("selected_price_paise", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["cart_id"], ["twiggy.carts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dish_id"], ["twiggy.dishes.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("quantity>0"),
        sa.CheckConstraint("selected_price_paise >= 0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cart_id", "dish_id"),
        schema="twiggy",
    )
    op.create_table(
        "messages",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column(
            "tool_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["twiggy.conversations.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("role IN ('user', 'assistant', 'tool', 'system')"),
        sa.PrimaryKeyConstraint("id"),
        schema="twiggy",
    )
    op.create_index(
        "conversation_timeline",
        "messages",
        ["conversation_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "order_confirmations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("cart_version", sa.BigInteger(), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("verified_total_paise", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(), server_default="pending", nullable=False),
        sa.Column("additional_required", sa.Boolean(), nullable=False),
        sa.Column(
            "additional_confirmed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("(state='consumed') = (consumed_at IS NOT NULL)"),
        sa.CheckConstraint(
            "consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at AND (NOT additional_required OR additional_confirmed))"
        ),
        sa.CheckConstraint("expires_at > created_at"),
        sa.CheckConstraint("verified_total_paise <= 200000 OR additional_required"),
        sa.ForeignKeyConstraint(
            ["user_id", "cart_id"],
            ["twiggy.carts.user_id", "twiggy.carts.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("cart_version>=0"),
        sa.CheckConstraint("octet_length(token_digest)=32"),
        sa.CheckConstraint("verified_total_paise >= 0"),
        sa.CheckConstraint(
            "state IN ('pending', 'confirmed', 'consumed', 'expired', 'revoked')"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_digest"),
        sa.UniqueConstraint("user_id", "id"),
        schema="twiggy",
    )
    op.create_table(
        "orders",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.String(), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(), server_default="PLACED", nullable=False),
        sa.Column("subtotal_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "delivery_paise", sa.BigInteger(), server_default="0", nullable=False
        ),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "address_snapshot",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("estimated_delivery_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("(status='CANCELLED')=(cancelled_at IS NOT NULL)"),
        sa.CheckConstraint("total_paise=subtotal_paise+delivery_paise"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["twiggy.restaurants.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "confirmation_id"],
            ["twiggy.order_confirmations.user_id", "twiggy.order_confirmations.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')"
        ),
        sa.CheckConstraint("subtotal_paise >= 0"),
        sa.CheckConstraint("delivery_paise >= 0"),
        sa.CheckConstraint("total_paise >= 0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("confirmation_id"),
        sa.UniqueConstraint("reference"),
        schema="twiggy",
    )
    op.create_index(
        "orders_user_created",
        "orders",
        ["user_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("dish_name", sa.String(), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "diet_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("line_total_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("line_total_paise=unit_price_paise*quantity"),
        sa.ForeignKeyConstraint(["dish_id"], ["twiggy.dishes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["twiggy.orders.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("unit_price_paise >= 0"),
        sa.CheckConstraint("quantity>0"),
        sa.CheckConstraint("line_total_paise >= 0"),
        sa.PrimaryKeyConstraint("id"),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_twiggy_order_items_order_id"),
        "order_items",
        ["order_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "order_status_history",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(), nullable=True),
        sa.Column("new_status", sa.String(), nullable=False),
        sa.Column(
            "event_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["twiggy.orders.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "previous_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')"
        ),
        sa.CheckConstraint(
            "new_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')"
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="twiggy",
    )
    op.create_index(
        "order_timeline",
        "order_status_history",
        ["order_id", "created_at"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("order_timeline", table_name="order_status_history", schema="twiggy")
    op.drop_table("order_status_history", schema="twiggy")
    op.drop_index(
        op.f("ix_twiggy_order_items_order_id"),
        table_name="order_items",
        schema="twiggy",
    )
    op.drop_table("order_items", schema="twiggy")
    op.drop_index("orders_user_created", table_name="orders", schema="twiggy")
    op.drop_table("orders", schema="twiggy")
    op.drop_table("order_confirmations", schema="twiggy")
    op.drop_index("conversation_timeline", table_name="messages", schema="twiggy")
    op.drop_table("messages", schema="twiggy")
    op.drop_table("cart_items", schema="twiggy")
    op.drop_table("profiles", schema="twiggy")
    op.drop_index(
        op.f("ix_twiggy_dishes_price_paise"), table_name="dishes", schema="twiggy"
    )
    op.drop_index(op.f("ix_twiggy_dishes_diet"), table_name="dishes", schema="twiggy")
    op.drop_table("dishes", schema="twiggy")
    op.drop_index(
        op.f("ix_twiggy_conversations_user_id"),
        table_name="conversations",
        schema="twiggy",
    )
    op.drop_table("conversations", schema="twiggy")
    op.drop_index(
        "one_active_cart",
        table_name="carts",
        schema="twiggy",
        postgresql_where=sa.text("status='active'"),
    )
    op.drop_table("carts", schema="twiggy")
    op.drop_index(
        "one_default_address",
        table_name="addresses",
        schema="twiggy",
        postgresql_where=sa.text("is_default"),
    )
    op.drop_index(
        op.f("ix_twiggy_addresses_user_id"), table_name="addresses", schema="twiggy"
    )
    op.drop_table("addresses", schema="twiggy")
    op.drop_table("users", schema="twiggy")
    op.drop_index("restaurant_rating", table_name="restaurants", schema="twiggy")
    op.drop_index(
        "restaurant_cuisines",
        table_name="restaurants",
        schema="twiggy",
        postgresql_using="gin",
    )
    op.drop_index("city_availability", table_name="restaurants", schema="twiggy")
    op.drop_table("restaurants", schema="twiggy")
    op.execute("DROP SCHEMA twiggy")
