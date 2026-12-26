"""contact metadata statuses and quote-aware package pricing

Adds explicit status columns for the public company contact channels so the
customer API never presents unverified placeholder contacts as real links, and
makes ``company_packages.price_cents`` nullable for quote-based packages:
quote packages store NULL (no invented zero price) while fixed packages must
store a positive amount.

Existing placeholder contacts (reserved example.com addresses, "(demo)" phone
labels and fictional office suffixes) are cleared/normalized and all seeded
demo companies are marked ``not_provided`` for website/email/phone while a
city-level location is kept as ``city_only``.

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-12-26
"""

from __future__ import annotations

import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PRICE_CONSTRAINT = "ck_company_packages_price_positive"
_PLACEHOLDER_LOCATION_RE = re.compile(r"\s*\((?:fictional|demo)[^)]*\)\s*$", re.IGNORECASE)

# Two previously zero-priced packages are published fixed-price packages rather
# than open-ended quotations. Existing rows are corrected to a positive price
# before the quote/fixed consistency constraint is added.
_FIXED_PRICE_PACKAGES = (
    ("webora-digital", "custom-web-app-build", 299900, "8-16 weeks"),
    ("nexora-technologies", "custom-software-build", 499900, "6-12 weeks"),
)

# Owner names and roles are company identity data that must be preserved while
# normalising the executive title to the agreed "Founder & CEO" wording.
_OWNER_PROFILES = (
    ("webora-digital", "Hassan Raza", "Founder & CEO"),
    ("motionova-studios", "Zara Qureshi", "Founder & Creative Director"),
    ("brandora-group", "Daniyal Farooq", "Founder & Managing Partner"),
    ("nexora-technologies", "Mehreen Aslam", "Founder & CEO"),
    ("elevanta-consulting", "Usman Tariq", "Founder & CEO"),
)


def _is_placeholder_website(value: str | None) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    return "example.com" in text or "(demo)" in text or "example.org" in text


def _is_placeholder_email(value: str | None) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    return text.endswith("@example.com") or ".example.com" in text or "(demo)" in text


def _is_placeholder_phone(value: str | None) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    return "(demo)" in text or "555-010" in text


def _clean_location(value: str | None) -> str | None:
    text = _PLACEHOLDER_LOCATION_RE.sub("", (value or "").strip()).strip()
    return text or None


def _backfill_contacts(connection) -> None:
    rows = connection.execute(
        sa.text(
            "SELECT id, is_demo, website, support_email, support_phone, location "
            "FROM companies"
        )
    ).fetchall()
    for row in rows:
        company_id, is_demo, website, support_email, support_phone, location = row
        if is_demo:
            new_website = None
            website_status = "not_provided"
            new_email = None
            email_status = "not_provided"
            new_phone = None
            phone_status = "not_provided"
        else:
            if _is_placeholder_website(website):
                new_website, website_status = None, "not_provided"
            else:
                new_website, website_status = website.strip(), "verified"
            if _is_placeholder_email(support_email):
                new_email, email_status = None, "not_provided"
            else:
                new_email, email_status = support_email.strip(), "verified"
            if _is_placeholder_phone(support_phone):
                new_phone, phone_status = None, "not_provided"
            else:
                new_phone, phone_status = support_phone.strip(), "verified"
        new_location = _clean_location(location)
        location_status = "city_only" if new_location else "not_provided"
        connection.execute(
            sa.text(
                "UPDATE companies SET website = :website, website_status = :website_status, "
                "support_email = :support_email, email_status = :email_status, "
                "support_phone = :support_phone, phone_status = :phone_status, "
                "location = :location, location_status = :location_status "
                "WHERE id = :id"
            ),
            {
                "id": company_id,
                "website": new_website,
                "website_status": website_status,
                "support_email": new_email,
                "email_status": email_status,
                "support_phone": new_phone,
                "phone_status": phone_status,
                "location": new_location,
                "location_status": location_status,
            },
        )


def upgrade() -> None:
    with op.batch_alter_table("companies") as batch:
        batch.add_column(
            sa.Column(
                "website_status",
                sa.String(length=20),
                nullable=False,
                server_default="not_provided",
            )
        )
        batch.add_column(
            sa.Column(
                "email_status",
                sa.String(length=20),
                nullable=False,
                server_default="not_provided",
            )
        )
        batch.add_column(
            sa.Column(
                "phone_status",
                sa.String(length=20),
                nullable=False,
                server_default="not_provided",
            )
        )
        batch.add_column(
            sa.Column(
                "location_status",
                sa.String(length=20),
                nullable=False,
                server_default="not_provided",
            )
        )

    connection = op.get_bind()
    _backfill_contacts(connection)

    # Preserve/restore the five published owner profiles without touching any
    # non-catalogue company or custom owner details.
    for slug, owner_name, owner_role in _OWNER_PROFILES:
        connection.execute(
            sa.text(
                "UPDATE companies SET owner_name = :owner_name, "
                "owner_role = :owner_role WHERE slug = :slug"
            ),
            {"slug": slug, "owner_name": owner_name, "owner_role": owner_role},
        )

    # Correct the two published fixed-price packages that legacy seed data
    # stored as zero-priced quote rows. Only rows that are still zero/NULL or
    # quote-based are corrected, so an operator-edited positive price is kept.
    for slug, code, price_cents, duration in _FIXED_PRICE_PACKAGES:
        connection.execute(
            sa.text(
                "UPDATE company_packages SET price_cents = :price_cents, "
                "is_quote_based = :not_quote, duration = :duration, "
                "pricing_note = :pricing_note "
                "WHERE code = :code AND company_id = "
                "(SELECT id FROM companies WHERE slug = :slug) "
                "AND (is_quote_based = :quote OR price_cents IS NULL OR price_cents <= 0)"
            ),
            {
                "price_cents": price_cents,
                "not_quote": False,
                "quote": True,
                "duration": duration,
                "pricing_note": "One-time fixed package price.",
                "code": code,
                "slug": slug,
            },
        )

    # A non-quote package with a zero/negative/missing price is invalid data,
    # not a hidden quotation. Fail loudly before widening the column.
    invalid = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM company_packages "
            "WHERE is_quote_based = :not_quote "
            "AND (price_cents IS NULL OR price_cents <= 0)"
        ),
        {"not_quote": False},
    ).scalar()
    if invalid:
        raise RuntimeError(
            "Cannot migrate: non-quote packages with missing/zero/negative price_cents exist."
        )

    with op.batch_alter_table("company_packages") as batch:
        batch.alter_column(
            "price_cents", existing_type=sa.Integer(), nullable=True
        )
    connection.execute(
        sa.text(
            "UPDATE company_packages SET price_cents = NULL WHERE is_quote_based = :quote"
        ),
        {"quote": True},
    )
    with op.batch_alter_table("company_packages") as batch:
        batch.create_check_constraint(
            _PRICE_CONSTRAINT,
            "price_cents IS NULL OR price_cents > 0",
        )
        batch.create_check_constraint(
            "ck_company_packages_quote_price_consistency",
            "(is_quote_based = TRUE AND price_cents IS NULL) OR "
            "(is_quote_based = FALSE AND price_cents IS NOT NULL AND price_cents > 0)",
        )


def downgrade() -> None:
    with op.batch_alter_table("company_packages") as batch:
        batch.drop_constraint(
            "ck_company_packages_quote_price_consistency", type_="check"
        )
        batch.drop_constraint(_PRICE_CONSTRAINT, type_="check")
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE company_packages SET price_cents = 0 "
            "WHERE is_quote_based = TRUE AND price_cents IS NULL"
        )
    )
    with op.batch_alter_table("company_packages") as batch:
        batch.alter_column(
            "price_cents", existing_type=sa.Integer(), nullable=False
        )
    with op.batch_alter_table("companies") as batch:
        batch.drop_column("location_status")
        batch.drop_column("phone_status")
        batch.drop_column("email_status")
        batch.drop_column("website_status")
