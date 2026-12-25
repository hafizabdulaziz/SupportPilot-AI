"""make customer support conversations company-scoped without requiring a relationship

Revision ID: d3e4f5a6b7c8
Revises: d2e3f4a5b6c7
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, None] = "d2e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("customer_conversations") as batch:
        batch.drop_constraint(
            "_customer_conversation_relationship_uc", type_="unique"
        )
        batch.alter_column(
            "relationship_id",
            existing_type=sa.Integer(),
            nullable=True,
            existing_nullable=False,
        )
        batch.create_unique_constraint(
            "_customer_conversation_account_company_uc",
            ["customer_account_id", "company_id"],
        )


def downgrade() -> None:
    # General conversations have no relationship; remove only those rows so the
    # old NOT NULL/unique-per-relationship shape can be restored.
    op.execute(
        sa.text(
            "DELETE FROM customer_conversations WHERE relationship_id IS NULL"
        )
    )
    with op.batch_alter_table("customer_conversations") as batch:
        batch.drop_constraint(
            "_customer_conversation_account_company_uc", type_="unique"
        )
        batch.alter_column(
            "relationship_id",
            existing_type=sa.Integer(),
            nullable=False,
            existing_nullable=True,
        )
        batch.create_unique_constraint(
            "_customer_conversation_relationship_uc", ["relationship_id"]
        )
