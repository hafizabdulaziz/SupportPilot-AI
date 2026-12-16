# Backup & Recovery

Back up **all** of the following together, or a restore will be inconsistent:

| Data | Location (default) | Notes |
|---|---|---|
| Database | SQLite `support.db` or PostgreSQL volume | Companies, users, memberships, agents, knowledge metadata, automation history |
| Knowledge documents | `KNOWLEDGE_STORAGE_DIR` (`./knowledge_storage`, container `/data/knowledge`) | Raw uploaded files referenced by DB storage keys |
| Deployment configuration | `backend/.env`, `deploy/.env` | Contains secrets: store in a secret manager, never in Git |
| n8n data | `n8n_data/` (local) or n8n volume | Workflows + credentials |
| n8n encryption key | wherever `N8N_ENCRYPTION_KEY` is stored | Without it, n8n credentials are unrecoverable |

## SQLite (online, WAL-safe)

Never copy a live SQLite file. Use the native backup API:

```powershell
cd backend
python -m scripts.backup_sqlite --database ..\support.db --output-dir ..\backups --keep 14
```

The script opens the source read/write, uses `sqlite3.Connection.backup()` (a
consistent snapshot in WAL mode), runs `PRAGMA integrity_check` on the result,
and deletes any failed partial file. It refuses to overwrite an existing backup.

Restore (stop the backend first):

```powershell
python -m scripts.restore_sqlite --backup ..\backups\supportpilot-backup-YYYYmmdd-HHMMSS.db `
    --target ..\support.db --confirm-restore
```

The restore requires the explicit flag, verifies the backup first, snapshots
the current target as `support.db.pre-restore-<timestamp>`, then restores and
re-verifies integrity.

Recommended schedule: daily (Task Scheduler/cron) with 14-30 day retention.
SQLite backups are whole-file snapshots; there is no point-in-time recovery.

## PostgreSQL

```bash
pg_dump --format=custom --file=supportpilot-$(date +%F).dump "$DATABASE_URL"
pg_restore --list supportpilot-$(date +%F).dump | head   # verify readable
```

Restore into a **new** database, verify, then switch the application:

```bash
createdb supportpilot_restore
pg_restore --dbname=supportpilot_restore --clean supportpilot-$(date +%F).dump
psql supportpilot_restore -c "SELECT COUNT(*) FROM companies;"
```

For point-in-time recovery, enable WAL archiving (operator action; not
automated here).

## Knowledge files

Back up `KNOWLEDGE_STORAGE_DIR` at the same time as the database (e.g.
`tar czf knowledge-$(date +%F).tgz knowledge_storage`). If DB and files are from
different points in time, documents may be missing or orphaned; the app fails
safely (a document row without bytes cannot be reprocessed), but data is lost.

## n8n

Export workflows (`n8n export:workflow --all --output=...`) and back up the n8n
volume **with** the n8n encryption key. Without the key, stored credentials in
the backup cannot be decrypted.

## Verification checklist

- [ ] Backup artifact exists and has a sensible size.
- [ ] SQLite: `PRAGMA integrity_check` returns `ok` (script does this).
- [ ] PostgreSQL: `pg_restore --list` succeeds.
- [ ] Knowledge archive lists expected files.
- [ ] Restore has been rehearsed into a disposable database/target.
- [ ] Secrets are stored separately from backups (encrypted).

## Local rehearsal evidence (2026-12-16)

- SQLite: created a disposable database, ran `scripts.backup_sqlite`
  (`PRAGMA integrity_check=ok`), mutated the source, confirmed restore refusal
  without `--confirm-restore`, then ran `scripts.restore_sqlite
  --confirm-restore`. A pre-restore snapshot was created, original data was
  restored and integrity re-checked `ok`.
- PostgreSQL: on a disposable `postgres:16-alpine`, `pg_dump --format=custom`,
  `pg_restore --list`, restore into a new scratch database and row verification
  all succeeded.
- Knowledge files: a disposable directory archived with `tar -czf`, listed and
  extracted with `tar -xzf`; restored file SHA-256 matched.

These rehearsals do not replace operator off-host backups, retention tests,
PostgreSQL WAL/PITR planning or restore rehearsals against real backup
artifacts. See `docs/RELEASE_CHECKLIST.md` for the consolidated release
checklist and operator handover.

## Limitations

- Backups on the same disk as the database do not protect against disk loss:
  copy them off-host.
- No automated backup scheduler is shipped; operators schedule the commands.
- Restoring overwrites live data by design; it always requires explicit
  confirmation and should be done with the application stopped.
