# Privacy

AgentMon v1.0.0-rc.1 is **local-first**.

## Stored on your machine

- Agent identity, tasks, XP, skills, audits
- Provider configuration metadata (not necessarily raw secrets)
- Avatars and optional Kuzu graph files

Default data path: `./data` or `AGENTMON_DATA_DIR`.

## Leaves your machine

Only when **you** configure providers:

- LLM chat/completion requests to configured endpoints
- Embedding requests for search
- Image generation requests (if enabled)

No bundled third-party analytics or cloud sync in RC.

## Operator responsibility

- Secure `AGENTMON_DATA_DIR` at OS level
- Do not share backups containing prompts you consider sensitive
- Rotate API keys if backups leaked

## Redaction

High-risk pipeline redacts obvious credential patterns in external content before persistence where implemented.

## Telemetry

Release soak and qualification scripts write local JSON under `.architect/` — not transmitted automatically.

## GDPR / PII

If you submit personal data in battles, it lands in SQLite. Delete via backup rotation or manual DB operations (operator-only).

See [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md) for export/retention practices.
