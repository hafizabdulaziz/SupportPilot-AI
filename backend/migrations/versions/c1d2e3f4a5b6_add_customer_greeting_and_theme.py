"""add persisted customer greeting state and portal theme preference

Revision ID: c1d2e3f4a5b6
Revises: a9b8c7d6e5f4
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1d2e3f4a5b6"
down_revision: Union[str, None] = "a9b8c7d6e5f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "customer_accounts",
        sa.Column(
            "returning_customer",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "customer_accounts",
        sa.Column(
            "theme_preference",
            sa.String(length=10),
            nullable=False,
            server_default="dark",
        ),
    )
    # Forward-only data backfill: every account that already existed before this
    # migration has signed in before, so it is a returning customer. New rows
    # keep the server default (false) until their next successful sign-in.
    customer_accounts = sa.table(
        "customer_accounts",
        sa.column("returning_customer", sa.Boolean()),
    )
    op.execute(customer_accounts.update().values(returning_customer=True))


def downgrade() -> None:
    op.drop_column("customer_accounts", "theme_preference")
    op.drop_column("customer_accounts", "returning_customer")
