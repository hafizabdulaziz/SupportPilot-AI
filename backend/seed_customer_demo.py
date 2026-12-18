"""Seed the five fictional demo companies and ten demo customers.

Idempotent: re-running creates no duplicates and never overwrites the existing
owner company or account. All data is fictional demonstration content.

    python seed_customer_demo.py
"""

from app.database import SessionLocal
from app.demo_seed import seed_demo_data


def main() -> None:
    db = SessionLocal()
    try:
        summary = seed_demo_data(db)
    finally:
        db.close()
    print(
        "Demo seed complete: "
        f"{summary['companies']} demo companies, "
        f"{summary['customers']} demo customers processed, "
        f"{summary['skipped']} skipped."
    )


if __name__ == "__main__":
    main()
