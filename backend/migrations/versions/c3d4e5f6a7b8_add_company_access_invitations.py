"""add company access invitations

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "company_access_invitations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("invited_by_user_id", sa.Integer(), nullable=False),
        sa.Column("accepted_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_company_access_invitations_company_id",
        "company_access_invitations",
        ["company_id"],
    )
    op.create_index(
        "ix_company_access_invitations_email",
        "company_access_invitations",
        ["email"],
    )
    op.create_index(
        "ix_company_access_invitations_token_hash",
        "company_access_invitations",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_company_access_invitations_company_status",
        "company_access_invitations",
        ["company_id", "status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_company_access_invitations_company_status",
        table_name="company_access_invitations",
    )
    op.drop_index(
        "ix_company_access_invitations_token_hash",
        table_name="company_access_invitations",
    )
    op.drop_index(
        "ix_company_access_invitations_email", table_name="company_access_invitations"
    )
    op.drop_index(
        "ix_company_access_invitations_company_id",
        table_name="company_access_invitations",
    )
    op.drop_table("company_access_invitations")
