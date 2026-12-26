import sqlalchemy as sa
from alembic import op

revision = "e74bac112e91"
down_revision = "c102e65b882a"


def upgrade():
    op.add_column(
        "carts",
        sa.Column(
            "source_group_id",
            sa.Uuid(),
            sa.ForeignKey("twiggy.group_carts.id", ondelete="RESTRICT"),
            unique=True,
        ),
        schema="twiggy",
    )


def downgrade():
    op.drop_column("carts", "source_group_id", schema="twiggy")
