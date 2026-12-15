"""Operator-driven SQLite restore with mandatory explicit confirmation.

This script never runs automatically. It requires ``--confirm-restore``, makes a
safety snapshot of the current target first, and verifies integrity before and
after. Stop the backend before restoring.

Usage:
    python -m scripts.restore_sqlite --backup ../backups/supportpilot-backup-....db \
        --target ../support.db --confirm-restore
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from scripts.backup_sqlite import create_sqlite_backup, verify_sqlite_database


def restore_sqlite_backup(
    backup: Path, target: Path, *, confirm: bool, replace_existing: bool = True
) -> dict:
    """Restores a verified backup into ``target`` after snapshotting it.

    Returns a small summary dict (paths only, never data contents).
    """
    backup = Path(backup)
    target = Path(target)
    if not confirm:
        raise PermissionError(
            "Restore requires explicit confirmation (--confirm-restore)."
        )
    if not backup.is_file():
        raise FileNotFoundError(f"Backup not found: {backup}")
    if not verify_sqlite_database(backup):
        raise RuntimeError("Backup failed integrity verification; refusing to restore.")
    if target.exists() and not replace_existing:
        raise FileExistsError(f"Target exists: {target}")

    safety_copy = None
    if target.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        safety_copy = target.with_name(f"{target.name}.pre-restore-{stamp}")
        create_sqlite_backup(target, safety_copy)

    source_conn = sqlite3.connect(str(backup))
    target_conn = sqlite3.connect(str(target))
    try:
        source_conn.backup(target_conn)
        target_conn.commit()
    finally:
        target_conn.close()
        source_conn.close()

    if not verify_sqlite_database(target):
        raise RuntimeError(
            "Restored database failed integrity verification. "
            + (f"Pre-restore snapshot: {safety_copy}" if safety_copy else "")
        )
    return {"target": str(target), "safety_copy": str(safety_copy) if safety_copy else None}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Restore a SQLite backup (operator action).")
    parser.add_argument("--backup", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument(
        "--confirm-restore",
        action="store_true",
        help="Required: acknowledges that the target database will be overwritten.",
    )
    args = parser.parse_args(argv)
    try:
        summary = restore_sqlite_backup(
            Path(args.backup), Path(args.target), confirm=args.confirm_restore
        )
    except (PermissionError, FileNotFoundError, FileExistsError, RuntimeError, sqlite3.Error) as exc:
        print(f"Restore failed: {exc}", file=sys.stderr)
        return 1
    print(f"Restored {summary['target']} (integrity ok).")
    if summary["safety_copy"]:
        print(f"Pre-restore snapshot: {summary['safety_copy']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
