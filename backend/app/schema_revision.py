"""Read-only verification that the database is at the expected Alembic revision.

The application never runs migrations itself: Alembic is the single schema
authority (see ``backend/docs/DATABASE_MIGRATIONS.md``). This module only
compares the recorded ``alembic_version`` with the migration scripts shipped in
``backend/migrations`` and returns a coarse status that is safe to expose in
health responses (no database URLs, table names or exception text).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import FrozenSet, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
MIGRATIONS_DIR = BACKEND_ROOT / "migrations"

# Coarse, non-sensitive status values.
REVISION_OK = "ok"
REVISION_MISSING_HISTORY = "missing_history"
REVISION_OUTDATED = "outdated"
REVISION_UNEXPECTED = "unexpected"
REVISION_UNKNOWN = "unknown"


def schema_auto_creation_allowed(app_env: str) -> bool:
    """``create_all`` is a development/test convenience; production uses Alembic."""
    return (app_env or "").strip().lower() != "production"


@lru_cache(maxsize=1)
def _script_directory():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    return ScriptDirectory.from_config(config)


@lru_cache(maxsize=1)
def expected_head() -> Optional[str]:
    try:
        return _script_directory().get_current_head()
    except Exception as exc:  # never leak paths or exception text
        logger.error("schema.revision.head_unavailable error_type=%s", type(exc).__name__)
        return None


@lru_cache(maxsize=1)
def known_revisions() -> FrozenSet[str]:
    """Every revision reachable from the current head."""
    known: set[str] = set()
    try:
        script = _script_directory()
        pending: List[Optional[str]] = [script.get_current_head()]
        while pending:
            revision_id = pending.pop()
            if not revision_id or revision_id in known:
                continue
            known.add(revision_id)
            revision = script.get_revision(revision_id)
            if revision is None:
                continue
            down = revision.down_revision
            if isinstance(down, (tuple, list)):
                pending.extend(down)
            elif down:
                pending.append(down)
    except Exception as exc:
        logger.error("schema.revision.chain_unavailable error_type=%s", type(exc).__name__)
    return frozenset(known)


def recorded_revisions(db: Session) -> Optional[List[str]]:
    """Recorded revision ids, or ``None`` when the history table is absent."""
    try:
        rows = db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
    except Exception:
        # A missing table leaves some drivers' transactions unusable; roll back
        # so the caller can still answer the readiness request safely.
        try:
            db.rollback()
        except Exception:
            pass
        return None
    return [str(row[0]) for row in rows]


def revision_status(db: Session) -> str:
    """Classifies the schema state: ok / missing_history / outdated / unexpected / unknown."""
    head = expected_head()
    if not head:
        return REVISION_UNKNOWN
    recorded = recorded_revisions(db)
    if recorded is None or not recorded:
        return REVISION_MISSING_HISTORY
    if len(recorded) != 1:
        # Multiple heads/rows mean an unexpected branch or manual edit.
        return REVISION_UNEXPECTED
    current = recorded[0]
    if current == head:
        return REVISION_OK
    if current in known_revisions():
        return REVISION_OUTDATED
    return REVISION_UNEXPECTED
