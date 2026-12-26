import sqlalchemy as sa
from alembic import op

revision = "ab418f21cb10"
down_revision = "e74bac112e91"


def upgrade():
    op.add_column(
        "group_carts",
        sa.Column(
            "budget_paise", sa.BigInteger(), sa.CheckConstraint("budget_paise >= 0")
        ),
        schema="twiggy",
    )
    op.execute("""
        UPDATE twiggy.group_carts AS g SET budget_paise = p.default_budget_paise
        FROM twiggy.profiles AS p WHERE p.user_id = g.host_id AND NOT g.closed
    """)
    op.execute("""
        UPDATE twiggy.group_carts AS g SET budget_paise = c.budget_paise
        FROM twiggy.carts AS c WHERE c.source_group_id = g.id
    """)


def downgrade():
    op.drop_column("group_carts", "budget_paise", schema="twiggy")
