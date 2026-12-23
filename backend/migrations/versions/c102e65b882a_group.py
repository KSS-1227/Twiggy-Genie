import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c102e65b882a"
down_revision = "1eacf726d7f4"


def upgrade():
    op.create_table(
        "group_carts",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "host_id",
            sa.Uuid(),
            sa.ForeignKey("twiggy.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("invite_digest", sa.LargeBinary(), unique=True),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.Column("members", JSONB(), nullable=False),
        schema="twiggy",
    )


def downgrade():
    op.drop_table("group_carts", schema="twiggy")
