"""add persisted public company owner profile fields

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2e3f4a5b6c7"
down_revision: Union[str, None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("owner_name", sa.String(length=120), nullable=True))
    op.add_column("companies", sa.Column("owner_role", sa.String(length=120), nullable=True))
    op.add_column("companies", sa.Column("owner_bio", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("companies") as batch:
        batch.drop_column("owner_bio")
        batch.drop_column("owner_role")
        batch.drop_column("owner_name")
