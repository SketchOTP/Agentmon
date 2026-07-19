# Security and Permissions

## Threat model (RC)

AgentMon assumes a **trusted operator** on a local or single-user machine. Network exposure beyond localhost is not hardened for production RC.

## Permission scopes

Defined in `backend/app/permissions/models.py`:

- File read/write
- DB read/write
- Shell execution (default deny for agent)
- Network / LLM / image provider calls
- Skill/graph/avatar/provider/permission mutation
- Backup create/restore

## API

- `GET /api/permissions/state` — effective grants + audit tail
- `POST /api/permissions/state` — operator mutations with audit row

Main agent cannot POST changes or receive high-privilege grants.

## High-risk enforcement

Classifier blocks destructive shell/file actions without grants. Medical/legal/financial domains require strong evaluator + Truth Auditor.

Credential-like content is redacted from external payloads (`redact_credential_content`).

## Provider secrets

Use environment variables. Never commit API keys. Release artifacts exclude `.env`.

## Exact-response kill switch

Provider Lab → Exact Response Production panel disables Path D production authority without touching D-117 deployment IDs.

## Audit

Permission changes write to `permission_audit` and `audit_log` when available.
