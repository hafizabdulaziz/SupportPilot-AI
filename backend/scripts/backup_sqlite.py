"""Consistent online SQLite backup using the native backup API.

The SQLite backup API is safe while the application is running (including WAL
mode) and produces a consistent snapshot. Naively copying a live database file
is not safe and is deliberately not implemented here.

Usage (from the backend directory):
    python -m scripts.backup_sqlite --database ../support.db --output-dir ../backups --keep 7

No secrets are read or printed.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

BACKUP_PREFIX = "supportpilot-backup-"


def verify_sqlite_database(path: Path) -> bool:
    """Runs a full integrity check; returns True only for 'ok'."""
    connection = sqlite3.connect(str(path))
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        return bool(result and result[0] == "ok")
    finally:
        connection.close()


def create_sqlite_backup(source: Path, destination: Path) -> Path:
    """Creates a verified backup. Never overwrites an existing file."""
    source = Path(source)
    destination = Path(destination)
    if not source.is_file():
        raise FileNotFoundError(f"Source database not found: {source}")
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    source_conn = sqlite3.connect(str(source))
    destination_conn = sqlite3.connect(str(destination))
    try:
        # Native online backup API: consistent snapshot even with concurrent
        # writers or WAL mode.
        source_conn.backup(destination_conn)
        destination_conn.commit()
    finally:
        destination_conn.close()
        source_conn.close()

    if not verify_sqlite_database(destination):
        destination.unlink(missing_ok=True)
        raise RuntimeError("Backup integrity check failed; partial file removed.")
    return destination


def prune_backups(output_dir: Path, prefix: str, keep: int) -> list[Path]:
    """Removes oldest matching backups beyond ``keep``; returns removed paths."""
    if keep <= 0:
        return []
    directory = Path(output_dir)
    candidates = sorted(
        directory.glob(f"{prefix}*.db"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for old in candidates[keep:]:
        old.unlink(missing_ok=True)
        removed.append(old)
    return removed


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Create a consistent SQLite backup.")
    parser.add_argument("--database", required=True, help="Path to the SQLite database")
    parser.add_argument("--output-dir", default="backups", help="Backup directory")
    parser.add_argument("--keep", type=int, default=7, help="Backups to retain (0 = keep all)")
    args = parser.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    destination = Path(args.output_dir) / f"{BACKUP_PREFIX}{stamp}.db"
    try:
        created = create_sqlite_backup(Path(args.database), destination)
    except (FileNotFoundError, FileExistsError, RuntimeError, sqlite3.Error) as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1
    removed = prune_backups(Path(args.output_dir), BACKUP_PREFIX, args.keep)
    print(f"Backup created: {created} ({created.stat().st_size} bytes, integrity ok)")
    if removed:
        print(f"Pruned {len(removed)} old backup(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
