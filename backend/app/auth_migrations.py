"""Idempotent schema upgrade for the authentication-session model.

The application uses ``Base.metadata.create_all`` for fresh databases. Existing
SQLite databases created before the session/company binding change need three
added columns:

* ``refresh_token_families.sid``
* ``refresh_token_families.company_id``
* ``access_token_records.session_id``

This module is intentionally NOT imported by the application at startup and is
never executed automatically against an existing database. Run it explicitly
(and only after taking a backup and obtaining approval) with:

    python -m app.auth_migrations sqlite:///./support.db
"""

from __future__ import annotations

import logging
import sys

from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


def _table_exists(conn, table: str) -> bool:
    row = conn.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).first()
    return row is not None


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}


def apply_auth_session_schema(engine: Engine) -> list[str]:
    """Adds missing session columns/indexes. Returns a list of applied changes."""
    if engine.url.get_backend_name() != "sqlite":
        raise RuntimeError("auth session migration currently supports SQLite only")

    applied: list[str] = []
    with engine.begin() as conn:
        if _table_exists(conn, "refresh_token_families"):
            cols = _columns(conn, "refresh_token_families")
            if "sid" not in cols:
                conn.exec_driver_sql(
                    "ALTER TABLE refresh_token_families ADD COLUMN sid VARCHAR"
                )
                applied.append("refresh_token_families.sid")
            if "company_id" not in cols:
                conn.exec_driver_sql(
                    "ALTER TABLE refresh_token_families ADD COLUMN company_id INTEGER"
                )
                applied.append("refresh_token_families.company_id")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_refresh_token_families_sid "
                "ON refresh_token_families (sid)"
            )
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_refresh_token_families_company_id "
                "ON refresh_token_families (company_id)"
            )

        if _table_exists(conn, "access_token_records"):
            cols = _columns(conn, "access_token_records")
            if "session_id" not in cols:
                conn.exec_driver_sql(
                    "ALTER TABLE access_token_records ADD COLUMN session_id VARCHAR"
                )
                applied.append("access_token_records.session_id")
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_access_token_records_session_id "
                "ON access_token_records (session_id)"
            )

    logger.info("Auth session schema changes applied: %s", applied or "none")
    return applied


if __name__ == "__main__":  # pragma: no cover - explicit operator action
    from sqlalchemy import create_engine

    if len(sys.argv) != 2:
        print("usage: python -m app.auth_migrations <sqlite-database-url>")
        raise SystemExit(2)
    print(apply_auth_session_schema(create_engine(sys.argv[1])))
