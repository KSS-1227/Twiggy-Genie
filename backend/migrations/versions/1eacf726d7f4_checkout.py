"""checkout

Revision ID: 1eacf726d7f4
Revises: 8394ee305b41
Create Date: 2026-12-21 18:02:00.612545

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "1eacf726d7f4"
down_revision: str | Sequence[str] | None = "8394ee305b41"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE FUNCTION twiggy.prevent_purchase_edits() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Purchased snapshots cannot be edited'
                USING ERRCODE = '23514';
        END
        $$;
    """)
    op.execute("""
        CREATE TRIGGER order_items_immutable BEFORE UPDATE ON twiggy.order_items
        FOR EACH ROW EXECUTE FUNCTION twiggy.prevent_purchase_edits()
    """)
    op.add_column(
        "order_confirmations",
        sa.Column(
            "preview_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        schema="twiggy",
    )
    op.create_unique_constraint(
        "order_status_once",
        "order_status_history",
        ["order_id", "new_status"],
        schema="twiggy",
    )
    op.add_column(
        "orders",
        sa.Column(
            "restaurant_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        schema="twiggy",
    )
    op.add_column(
        "orders",
        sa.Column("idempotency_digest", sa.LargeBinary(), nullable=True),
        schema="twiggy",
    )
    op.create_unique_constraint(
        "order_retry_per_owner",
        "orders",
        ["user_id", "idempotency_digest"],
        schema="twiggy",
    )
    op.execute("""
        CREATE TRIGGER order_snapshot_immutable BEFORE UPDATE OF
            user_id, restaurant_id, reference, confirmation_id, subtotal_paise,
            delivery_paise, total_paise, address_snapshot, restaurant_snapshot,
            idempotency_digest, estimated_delivery_at, created_at ON twiggy.orders
        FOR EACH ROW EXECUTE FUNCTION twiggy.prevent_purchase_edits()
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER order_snapshot_immutable ON twiggy.orders")
    op.execute("DROP TRIGGER order_items_immutable ON twiggy.order_items")
    op.execute("DROP FUNCTION twiggy.prevent_purchase_edits()")
    op.drop_constraint(
        "order_retry_per_owner", "orders", schema="twiggy", type_="unique"
    )
    op.drop_column("orders", "idempotency_digest", schema="twiggy")
    op.drop_column("orders", "restaurant_snapshot", schema="twiggy")
    op.drop_constraint(
        "order_status_once", "order_status_history", schema="twiggy", type_="unique"
    )
    op.drop_column("order_confirmations", "preview_snapshot", schema="twiggy")
