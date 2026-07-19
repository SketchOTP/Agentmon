# Brain and Memory

AgentMon's durable brain is **local-first**.

## SQLite (authoritative)

- Path: `$AGENTMON_DATA_DIR/agentmon.sqlite`
- Holds agents, tasks, XP ledger, skills, audits, provider configs, permissions overrides
- Schema: `backend/app/schemas/sqlite_ddl.py`
- Run `PRAGMA integrity_check` via `scripts/run_brain_integrity_gate.py`

## Kuzu (optional graph)

- Path: `$AGENTMON_DATA_DIR/kuzu_brain`
- Enriches brain map / graph queries
- **Degraded mode:** if Kuzu offline or missing, SQLite operations continue

## Brain map API

`/api/brain-map/*` surfaces graph-backed views when Kuzu is healthy.

## Memory vs diegetic lore

In-world "memory" is gameplay state. Operator audit ledger merges system events for traceability.

## Backup

Include SQLite + Kuzu directory + avatars in backup scope. See [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md).

## High-risk governance

High-risk classifications persist on tasks (`high_risk_domain`). Classifier: `backend/app/high_risk/classifier.py`.

## RC note

Graph visualization routes may be placeholders while backend graph services exist. See [KNOWN_LIMITATIONS_v1.0.0.md](KNOWN_LIMITATIONS_v1.0.0.md).
