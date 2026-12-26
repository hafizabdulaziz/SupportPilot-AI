"""multi-conversation persistent chat for customer assistants

Evolves the existing company-scoped ``customer_conversations`` table so each
customer can own many independent conversations for both the general discovery
assistant and company support. Existing rows keep their ids, customer/company
scope and messages, and are backfilled with deterministic metadata.

Revision ID: a2b3c4d5e6f7
Revises: f5a6b7c8d9e0
Create Date: 2026-12-26
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "f5a6b7c8d9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_TITLE = "New Conversation"


def _frozen_title(message: str) -> str:
    """Small frozen copy of the title rules for historical row backfill."""
    try:
        from app.customers.conversation_titles import generate_conversation_title

        return generate_conversation_title(message)
    except Exception:
        text = " ".join((message or "").split())[:60].strip()
        return text or DEFAULT_TITLE


def _backfill(connection) -> None:
    conversations = connection.execute(
        sa.text(
            "SELECT id, created_at, updated_at FROM customer_conversations"
        )
    ).fetchall()
    for row in conversations:
        conversation_id = row[0]
        first_user = connection.execute(
            sa.text(
                "SELECT content FROM customer_conversation_messages "
                "WHERE conversation_id = :cid AND role = 'user' "
                "ORDER BY id ASC LIMIT 1"
            ),
            {"cid": conversation_id},
        ).fetchone()
        title = _frozen_title(first_user[0]) if first_user and first_user[0] else DEFAULT_TITLE
        bounds = connection.execute(
            sa.text(
                "SELECT MIN(created_at), MAX(created_at) FROM customer_conversation_messages "
                "WHERE conversation_id = :cid"
            ),
            {"cid": conversation_id},
        ).fetchone()
        last_at = bounds[1] if bounds and bounds[1] else None
        first_at = bounds[0] if bounds and bounds[0] else None
        created_at = row[1] or first_at
        updated_at = row[2] or last_at or created_at
        connection.execute(
            sa.text(
                "UPDATE customer_conversations SET "
                "assistant_type = COALESCE(assistant_type, 'company_support'), "
                "title = :title, "
                "status = COALESCE(status, 'active'), "
                "created_at = COALESCE(created_at, :created_at), "
                "updated_at = COALESCE(updated_at, :updated_at), "
                "last_message_at = COALESCE(last_message_at, :last_at) "
                "WHERE id = :cid"
            ),
            {
                "title": title,
                "created_at": created_at,
                "updated_at": updated_at,
                "last_at": last_at,
                "cid": conversation_id,
            },
        )


def upgrade() -> None:
    with op.batch_alter_table("customer_conversations") as batch:
        batch.drop_constraint(
            "_customer_conversation_account_company_uc", type_="unique"
        )
        batch.alter_column(
            "company_id",
            existing_type=sa.Integer(),
            nullable=True,
            existing_nullable=False,
        )
        batch.add_column(
            sa.Column(
                "assistant_type",
                sa.String(length=32),
                nullable=False,
                server_default="company_support",
            )
        )
        batch.add_column(
            sa.Column(
                "title",
                sa.String(length=120),
                nullable=False,
                server_default=DEFAULT_TITLE,
            )
        )
        batch.add_column(sa.Column("summary", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
            )
        )
        batch.add_column(sa.Column("last_message_at", sa.DateTime(), nullable=True))

    op.create_index(
        "ix_customer_conversations_account_updated",
        "customer_conversations",
        ["customer_account_id", "updated_at"],
    )
    op.create_index(
        "ix_customer_conversations_account_type_updated",
        "customer_conversations",
        ["customer_account_id", "assistant_type", "updated_at"],
    )
    op.create_index(
        "ix_customer_conversations_account_company_updated",
        "customer_conversations",
        ["customer_account_id", "company_id", "updated_at"],
    )

    with op.batch_alter_table("customer_conversation_messages") as batch:
        batch.alter_column(
            "company_id",
            existing_type=sa.Integer(),
            nullable=True,
            existing_nullable=False,
        )
        batch.add_column(sa.Column("intent", sa.String(length=48), nullable=True))
        batch.add_column(sa.Column("order_ref", sa.String(length=48), nullable=True))

    op.create_index(
        "ix_customer_conversation_messages_conv_id",
        "customer_conversation_messages",
        ["conversation_id", "id"],
    )

    _backfill(op.get_bind())


def downgrade() -> None:
    connection = op.get_bind()
    # General assistant conversations cannot be represented in the old
    # company-scoped single-conversation schema; remove only those rows.
    connection.execute(
        sa.text(
            "DELETE FROM customer_conversation_messages WHERE conversation_id IN "
            "(SELECT id FROM customer_conversations WHERE company_id IS NULL)"
        )
    )
    connection.execute(
        sa.text("DELETE FROM customer_conversations WHERE company_id IS NULL")
    )
    connection.execute(
        sa.text(
            "DELETE FROM customer_conversations WHERE id IN ("
            "SELECT id FROM ("
            "SELECT id, ROW_NUMBER() OVER ("
            "PARTITION BY customer_account_id, company_id ORDER BY updated_at DESC, created_at DESC"
            ") AS rn FROM customer_conversations"
            ") ranked WHERE rn > 1)"
        )
    )

    op.drop_index(
        "ix_customer_conversation_messages_conv_id",
        table_name="customer_conversation_messages",
    )
    with op.batch_alter_table("customer_conversation_messages") as batch:
        batch.drop_column("order_ref")
        batch.drop_column("intent")
        batch.alter_column(
            "company_id",
            existing_type=sa.Integer(),
            nullable=False,
            existing_nullable=True,
        )

    op.drop_index(
        "ix_customer_conversations_account_company_updated",
        table_name="customer_conversations",
    )
    op.drop_index(
        "ix_customer_conversations_account_type_updated",
        table_name="customer_conversations",
    )
    op.drop_index(
        "ix_customer_conversations_account_updated",
        table_name="customer_conversations",
    )
    with op.batch_alter_table("customer_conversations") as batch:
        batch.drop_column("last_message_at")
        batch.drop_column("status")
        batch.drop_column("summary")
        batch.drop_column("title")
        batch.drop_column("assistant_type")
        batch.alter_column(
            "company_id",
            existing_type=sa.Integer(),
            nullable=False,
            existing_nullable=True,
        )
        batch.create_unique_constraint(
            "_customer_conversation_account_company_uc",
            ["customer_account_id", "company_id"],
        )
