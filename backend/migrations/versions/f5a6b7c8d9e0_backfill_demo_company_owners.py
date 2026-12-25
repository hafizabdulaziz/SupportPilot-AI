"""backfill persisted owner profiles for the five demo companies

The owner columns added in d2e3f4a5b6c7 were populated by the demo seed only
when the seed was re-run. Existing installations already had the five demo
companies, so their owner columns stayed NULL. This forward-only migration
backfills those rows idempotently and never overwrites an existing owner
profile (including custom/non-demo companies).

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Frozen copy of the fictional demo owner profiles from app.demo_catalogue so
# this migration is deterministic even if the catalogue changes later.
DEMO_OWNERS = (
    (
        "webora-digital",
        "Hassan Raza",
        "Founder & Chief Executive Officer",
        "Hassan Raza is the fictional founder and CEO of Webora Digital. He "
        "started the studio in 2018 after a decade of building business websites "
        "and leads strategy, project scoping and quality review for client work.",
    ),
    (
        "motionova-studios",
        "Zara Qureshi",
        "Founder & Creative Director",
        "Zara Qureshi is the fictional founder and creative director of "
        "Motionova Studios. She founded the studio in 2019 after working as an "
        "animator and illustrator, and oversees creative direction, storyboarding "
        "and animation quality.",
    ),
    (
        "brandora-group",
        "Daniyal Farooq",
        "Founder & Managing Partner",
        "Daniyal Farooq is the fictional founder and managing partner of "
        "Brandora Group. He founded the firm in 2020 and advises founder-led "
        "businesses on brand positioning, growth planning and building their "
        "teams.",
    ),
    (
        "nexora-technologies",
        "Mehreen Aslam",
        "Founder & Chief Executive Officer",
        "Mehreen Aslam is the fictional founder and CEO of Nexora Technologies. "
        "She founded the company in 2021 after leading software product teams and "
        "guides engineering standards, client discovery and responsible AI "
        "delivery.",
    ),
    (
        "elevanta-consulting",
        "Usman Tariq",
        "Founder & Principal Consultant",
        "Usman Tariq is the fictional founder and principal consultant of "
        "Elevanta Consulting. He founded the firm in 2022 after years of "
        "operations and strategy advisory work, and leads client engagements and "
        "recommendations.",
    ),
)


def upgrade() -> None:
    companies = sa.table(
        "companies",
        sa.column("slug", sa.String),
        sa.column("owner_name", sa.String),
        sa.column("owner_role", sa.String),
        sa.column("owner_bio", sa.Text),
    )
    bind = op.get_bind()
    for slug, owner_name, owner_role, owner_bio in DEMO_OWNERS:
        bind.execute(
            sa.update(companies)
            .where(companies.c.slug == slug)
            .where(companies.c.owner_name.is_(None))
            .where(companies.c.owner_role.is_(None))
            .where(companies.c.owner_bio.is_(None))
            .values(
                owner_name=owner_name,
                owner_role=owner_role,
                owner_bio=owner_bio,
            )
        )


def downgrade() -> None:
    # Data backfill is intentionally not reversed: clearing owner profiles could
    # destroy legitimate data entered after the upgrade.
    pass
