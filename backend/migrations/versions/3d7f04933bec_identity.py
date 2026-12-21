"""identity

Revision ID: 3d7f04933bec
Revises: ad93e50e5c74
Create Date: 2026-12-21 16:54:48.259943

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3d7f04933bec"
down_revision: str | Sequence[str] | None = "ad93e50e5c74"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "revoked_sessions",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("session_id"),
        schema="twiggy",
    )
    op.alter_column(
        "profiles",
        "display_name",
        existing_type=sa.VARCHAR(),
        nullable=True,
        schema="twiggy",
    )
    op.alter_column(
        "profiles", "city", existing_type=sa.VARCHAR(), nullable=True, schema="twiggy"
    )
    op.alter_column(
        "profiles", "diet", existing_type=sa.VARCHAR(), nullable=True, schema="twiggy"
    )
    op.add_column(
        "users",
        sa.Column("eval_digest", sa.LargeBinary(), nullable=True),
        schema="twiggy",
    )
    op.add_column(
        "users",
        sa.Column("eval_expires_at", sa.DateTime(timezone=True), nullable=True),
        schema="twiggy",
    )
    op.create_unique_constraint(
        "users_eval_digest_key", "users", ["eval_digest"], schema="twiggy"
    )
    op.create_check_constraint(
        "evaluation_credentials",
        "users",
        "(eval_digest IS NULL AND eval_expires_at IS NULL) OR "
        "(user_type='evaluation' AND supabase_id IS NULL AND eval_digest IS NOT NULL "
        "AND octet_length(eval_digest)=32 AND eval_expires_at IS NOT NULL)",
        schema="twiggy",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "evaluation_credentials", "users", schema="twiggy", type_="check"
    )
    op.drop_constraint(
        "users_eval_digest_key", "users", schema="twiggy", type_="unique"
    )
    op.drop_column("users", "eval_expires_at", schema="twiggy")
    op.drop_column("users", "eval_digest", schema="twiggy")
    op.alter_column(
        "profiles", "diet", existing_type=sa.VARCHAR(), nullable=False, schema="twiggy"
    )
    op.alter_column(
        "profiles", "city", existing_type=sa.VARCHAR(), nullable=False, schema="twiggy"
    )
    op.alter_column(
        "profiles",
        "display_name",
        existing_type=sa.VARCHAR(),
        nullable=False,
        schema="twiggy",
    )
    op.drop_table("revoked_sessions", schema="twiggy")
