"""Cart constraints and retry keys."""

import sqlalchemy as sa
from alembic import op

revision = "8394ee305b41"
down_revision = "3d7f04933bec"


def upgrade():
    op.add_column("carts", sa.Column("budget_paise", sa.BigInteger()), schema="twiggy")
    op.add_column("carts", sa.Column("max_eta_minutes", sa.Integer()), schema="twiggy")
    op.add_column(
        "carts", sa.Column("deliver_by", sa.DateTime(timezone=True)), schema="twiggy"
    )
    op.create_check_constraint(
        "cart_budget", "carts", "budget_paise >= 0", schema="twiggy"
    )
    op.create_check_constraint(
        "cart_eta", "carts", "max_eta_minutes BETWEEN 1 AND 1440", schema="twiggy"
    )
    op.create_table(
        "cart_requests",
        sa.Column(
            "id",
            sa.Uuid(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("twiggy.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("key_digest", sa.LargeBinary(), nullable=False),
        sa.Column("payload_digest", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("user_id", "key_digest"),
        schema="twiggy",
    )


def downgrade():
    op.drop_table("cart_requests", schema="twiggy")
    for column in ("budget_paise", "max_eta_minutes", "deliver_by"):
        op.drop_column("carts", column, schema="twiggy")
