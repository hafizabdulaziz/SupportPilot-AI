"""extend company catalogue and add customer orders and quotations

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("about", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("mission", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("vision", sa.Text(), nullable=True))
    op.add_column(
        "companies", sa.Column("support_email", sa.String(length=160), nullable=True)
    )
    op.add_column(
        "companies", sa.Column("support_phone", sa.String(length=40), nullable=True)
    )
    op.add_column(
        "companies", sa.Column("website", sa.String(length=200), nullable=True)
    )
    op.add_column(
        "companies", sa.Column("location", sa.String(length=120), nullable=True)
    )

    op.add_column("company_services", sa.Column("full_description", sa.Text(), nullable=True))
    op.add_column("company_services", sa.Column("features", sa.Text(), nullable=True))
    op.add_column("company_services", sa.Column("deliverables", sa.Text(), nullable=True))
    op.add_column(
        "company_services", sa.Column("duration", sa.String(length=80), nullable=True)
    )
    op.add_column("company_services", sa.Column("requirements", sa.Text(), nullable=True))
    op.add_column("company_services", sa.Column("terms", sa.Text(), nullable=True))
    op.add_column(
        "company_services", sa.Column("price_note", sa.String(length=200), nullable=True)
    )
    op.add_column(
        "company_services",
        sa.Column(
            "is_quote_based",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "company_services",
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.add_column("company_packages", sa.Column("features", sa.Text(), nullable=True))
    op.add_column("company_packages", sa.Column("deliverables", sa.Text(), nullable=True))
    op.add_column(
        "company_packages", sa.Column("duration", sa.String(length=80), nullable=True)
    )
    op.add_column(
        "company_packages", sa.Column("revisions", sa.String(length=80), nullable=True)
    )
    op.add_column("company_packages", sa.Column("requirements", sa.Text(), nullable=True))
    op.add_column("company_packages", sa.Column("terms", sa.Text(), nullable=True))
    op.add_column(
        "company_packages", sa.Column("pricing_note", sa.String(length=200), nullable=True)
    )
    op.add_column(
        "company_packages",
        sa.Column(
            "is_quote_based",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "company_packages",
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.create_table(
        "company_testimonials",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("author_name", sa.String(length=120), nullable=False),
        sa.Column("author_role", sa.String(length=120), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "title", name="_company_testimonial_title_uc"
        ),
    )
    op.create_index(
        "ix_company_testimonials_company_id", "company_testimonials", ["company_id"]
    )

    op.create_table(
        "customer_orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_ref", sa.String(length=40), nullable=False),
        sa.Column("customer_account_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("relationship_id", sa.Integer(), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("subtotal_cents", sa.Integer(), nullable=False),
        sa.Column("total_cents", sa.Integer(), nullable=False),
        sa.Column("requirements_json", sa.Text(), nullable=True),
        sa.Column("customer_notes", sa.Text(), nullable=True),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("quotation_ref", sa.String(length=40), nullable=True),
        sa.Column("quotation_amount_cents", sa.Integer(), nullable=True),
        sa.Column("quotation_notes", sa.Text(), nullable=True),
        sa.Column("quotation_sent_at", sa.DateTime(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["customer_account_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["relationship_id"],
            ["customer_company_relationships.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["customer_conversations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_ref", name="_customer_order_ref_uc"),
    )
    op.create_index("ix_customer_orders_order_ref", "customer_orders", ["order_ref"], unique=True)
    op.create_index(
        "ix_customer_orders_customer_account_id",
        "customer_orders",
        ["customer_account_id"],
    )
    op.create_index("ix_customer_orders_company_id", "customer_orders", ["company_id"])
    op.create_index("ix_customer_orders_relationship_id", "customer_orders", ["relationship_id"])
    op.create_index("ix_customer_orders_conversation_id", "customer_orders", ["conversation_id"])

    op.create_table(
        "customer_order_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=True),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("service_name", sa.String(length=160), nullable=False),
        sa.Column("package_name", sa.String(length=160), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_cents", sa.Integer(), nullable=False),
        sa.Column("line_total_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("duration", sa.String(length=80), nullable=True),
        sa.Column("features_json", sa.Text(), nullable=True),
        sa.Column("deliverables_json", sa.Text(), nullable=True),
        sa.Column("is_quote_based", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["customer_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["service_id"], ["company_services.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["package_id"], ["company_packages.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customer_order_items_order_id", "customer_order_items", ["order_id"])
    op.create_index(
        "ix_customer_order_items_company_id", "customer_order_items", ["company_id"]
    )
    op.create_index(
        "ix_customer_order_items_service_id", "customer_order_items", ["service_id"]
    )
    op.create_index(
        "ix_customer_order_items_package_id", "customer_order_items", ["package_id"]
    )

    op.create_table(
        "customer_order_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["customer_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_customer_order_events_order_id", "customer_order_events", ["order_id"]
    )
    op.create_index(
        "ix_customer_order_events_company_id", "customer_order_events", ["company_id"]
    )
    op.create_index(
        "ix_customer_order_events_order_created",
        "customer_order_events",
        ["order_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("customer_order_events")
    op.drop_table("customer_order_items")
    op.drop_table("customer_orders")
    op.drop_table("company_testimonials")

    with op.batch_alter_table("company_packages") as batch:
        for column in (
            "sort_order",
            "is_quote_based",
            "pricing_note",
            "terms",
            "requirements",
            "revisions",
            "duration",
            "deliverables",
            "features",
        ):
            batch.drop_column(column)

    with op.batch_alter_table("company_services") as batch:
        for column in (
            "sort_order",
            "is_quote_based",
            "price_note",
            "terms",
            "requirements",
            "duration",
            "deliverables",
            "features",
            "full_description",
        ):
            batch.drop_column(column)

    with op.batch_alter_table("companies") as batch:
        for column in (
            "location",
            "website",
            "support_phone",
            "support_email",
            "vision",
            "mission",
            "about",
        ):
            batch.drop_column(column)
