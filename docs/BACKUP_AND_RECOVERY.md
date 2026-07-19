# Backup and Recovery

## Create backup

Use **Backup & Restore** UI or `BackupRestoreService` API:

- Labels help identify release drills vs daily snapshots
- Manifest records included files and checksums

## Verify

Always verify before relying on a backup. Release drill: `scripts/run_backup_restore_release_drill.py`.

## Restore

Restore into an **empty** directory. Do not overlay a running data dir without stopping services.

Steps:

1. Stop backend and frontend
2. Restore to new `AGENTMON_DATA_DIR`
3. Run integrity gate
4. Start services

## What is excluded

- `.env` and raw credentials (when configured)
- Ephemeral pytest artifacts
- Uncommitted `.architect` evidence (not part of product backup)

## Permissions

Only **operator** with `restore_backup` grant should restore. Default denies main agent.

## Disaster recovery

Keep off-machine copies of verified backups. SQLite single-file simplifies copy; include `kuzu_brain/` and `avatars/` when present.
