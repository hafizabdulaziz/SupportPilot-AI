"""add customer platform, company catalogue and discovery data

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-19
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Public business profile on the existing companies table. Existing rows
    # keep working with defaults (not demo, no public profile).
    op.add_column("companies", sa.Column("tagline", sa.String(length=160), nullable=True))
    op.add_column("companies", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("industry", sa.String(length=120), nullable=True))
    op.add_column("companies", sa.Column("founded_year", sa.Integer(), nullable=True))
    op.add_column(
        "companies",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "company_services",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=60), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "code", name="_company_service_code_uc"),
    )
    op.create_index("ix_company_services_company_id", "company_services", ["company_id"])

    op.create_table(
        "company_packages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["service_id"], ["company_services.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "code", name="_company_package_code_uc"),
    )
    op.create_index("ix_company_packages_company_id", "company_packages", ["company_id"])
    op.create_index("ix_company_packages_service_id", "company_packages", ["service_id"])

    op.create_table(
        "company_policies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "kind", "title", name="_company_policy_title_uc"),
    )
    op.create_index("ix_company_policies_company_id", "company_policies", ["company_id"])

    op.create_table(
        "customer_accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="_customer_account_email_uc"),
    )
    op.create_index("ix_customer_accounts_email", "customer_accounts", ["email"])
    op.create_index("ix_customer_accounts_id", "customer_accounts", ["id"])

    op.create_table(
        "customer_email_verifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("code_hash", sa.String(length=255), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_customer_email_verifications_customer_account_id",
        "customer_email_verifications",
        ["customer_account_id"],
    )
    op.create_index(
        "ix_customer_email_verifications_email",
        "customer_email_verifications",
        ["email"],
    )
    op.create_index(
        "ix_customer_email_verifications_account_created",
        "customer_email_verifications",
        ["customer_account_id", "created_at"],
    )

    op.create_table(
        "customer_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("sid", sa.String(length=64), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sid"),
    )
    op.create_index(
        "ix_customer_sessions_customer_account_id",
        "customer_sessions",
        ["customer_account_id"],
    )
    op.create_index("ix_customer_sessions_sid", "customer_sessions", ["sid"], unique=True)

    op.create_table(
        "customer_access_tokens",
        sa.Column("token_id", sa.String(length=64), nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_id"),
    )
    op.create_index(
        "ix_customer_access_tokens_customer_account_id",
        "customer_access_tokens",
        ["customer_account_id"],
    )
    op.create_index(
        "ix_customer_access_tokens_session_id",
        "customer_access_tokens",
        ["session_id"],
    )

    op.create_table(
        "customer_refresh_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_customer_refresh_tokens_token_hash",
        "customer_refresh_tokens",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_customer_refresh_tokens_session_id",
        "customer_refresh_tokens",
        ["session_id"],
    )
    op.create_index(
        "ix_customer_refresh_tokens_customer_account_id",
        "customer_refresh_tokens",
        ["customer_account_id"],
    )

    op.create_table(
        "customer_company_relationships",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("company_customer_id", sa.String(), nullable=True),
        sa.Column("customer_code", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_customer_id"], ["customers.customer_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "customer_account_id", "company_id", name="_customer_company_relationship_uc"
        ),
        sa.UniqueConstraint("company_id", "customer_code", name="_company_customer_code_uc"),
    )
    op.create_index(
        "ix_customer_company_relationships_customer_account_id",
        "customer_company_relationships",
        ["customer_account_id"],
    )
    op.create_index(
        "ix_customer_company_relationships_company_id",
        "customer_company_relationships",
        ["company_id"],
    )
    op.create_index(
        "ix_customer_company_relationships_customer_code",
        "customer_company_relationships",
        ["customer_code"],
    )
    op.create_index(
        "ix_customer_company_relationships_company_customer_id",
        "customer_company_relationships",
        ["company_customer_id"],
    )

    op.create_table(
        "customer_purchases",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("service_name", sa.String(length=160), nullable=False),
        sa.Column("purchase_ref", sa.String(length=40), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("purchased_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"]),
        sa.ForeignKeyConstraint(["package_id"], ["company_packages.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "purchase_ref", name="_company_purchase_ref_uc"),
    )
    op.create_index("ix_customer_purchases_company_id", "customer_purchases", ["company_id"])
    op.create_index("ix_customer_purchases_customer_id", "customer_purchases", ["customer_id"])
    op.create_index("ix_customer_purchases_package_id", "customer_purchases", ["package_id"])
    op.create_index("ix_customer_purchases_purchase_ref", "customer_purchases", ["purchase_ref"])

    op.create_table(
        "customer_conversations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("relationship_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["relationship_id"], ["customer_company_relationships.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("relationship_id", name="_customer_conversation_relationship_uc"),
    )
    op.create_index(
        "ix_customer_conversations_customer_account_id",
        "customer_conversations",
        ["customer_account_id"],
    )
    op.create_index(
        "ix_customer_conversations_company_id", "customer_conversations", ["company_id"]
    )
    op.create_index(
        "ix_customer_conversations_relationship_id",
        "customer_conversations",
        ["relationship_id"],
    )

    op.create_table(
        "customer_conversation_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["customer_conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_customer_conversation_messages_conversation_id",
        "customer_conversation_messages",
        ["conversation_id"],
    )
    op.create_index(
        "ix_customer_conversation_messages_company_id",
        "customer_conversation_messages",
        ["company_id"],
    )
    op.create_index(
        "ix_customer_conversation_messages_conv_created",
        "customer_conversation_messages",
        ["conversation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("customer_conversation_messages")
    op.drop_table("customer_conversations")
    op.drop_table("customer_purchases")
    op.drop_table("customer_company_relationships")
    op.drop_table("customer_refresh_tokens")
    op.drop_table("customer_access_tokens")
    op.drop_table("customer_sessions")
    op.drop_table("customer_email_verifications")
    op.drop_table("customer_accounts")
    op.drop_table("company_policies")
    op.drop_table("company_packages")
    op.drop_table("company_services")
    with op.batch_alter_table("companies") as batch:
        batch.drop_column("is_demo")
        batch.drop_column("founded_year")
        batch.drop_column("industry")
        batch.drop_column("description")
        batch.drop_column("tagline")
