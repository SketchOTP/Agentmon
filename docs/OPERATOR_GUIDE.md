# Operator Guide

Operators configure governance, providers, backups, and release qualification surfaces. The **main agent** is not an operator.

## Operator routes

| Route | Purpose |
| --- | --- |
| `/permissions` | View and change effective permission grants |
| `/backup-restore` | Create, verify, restore backups |
| Provider Lab | LLM/image provider probes and role assignment |
| Exact Response Production | Path D panel — **kill switch** for exact-response authority |
| Golden Eval Suite | Competency campaigns (release qualification) |
| Production Release | Readiness contract and blocker register |

Some dashboard routes (Codebase Graph, Evolution Lab placeholders) are incomplete in RC — do not assume full UI coverage equals backend capability.

## Permissions

- GET/POST `/api/permissions/state`
- Defaults deny `main_agent` shell, permission mutation, backup restore, provider settings
- `main_agent` cannot POST permission changes

Revoke `run_shell_command` and `modify_permissions` before shared demos.

## Exact-response authority (D-117 Path D)

Permanent exact-response production is **not** authorized for final v1.0.0 while Path D is active.

To **stop** or prevent exact-response authority:

1. Open **Provider Lab → Exact Response Production**
2. Use the panel kill switch / disable production authorization
3. Do not enable unauthorized canary or production modes

Do not modify deployment `erpd-d048060bd00daaadff54ebd3` from this repo harness.

## Backups

Create a labeled backup before upgrades. Verify checksums. Restore only into an empty target directory. Secrets are excluded from backup bundles by design.

## Release harness scripts

```bash
python scripts/run_brain_integrity_gate.py
python scripts/run_provider_release_matrix.py
python scripts/run_agentmon_v1_end_to_end.py
python scripts/run_agentmon_release_soak.py --minutes 1
python scripts/check_ui_parity.py
```

Evidence JSON writes to `.architect/d118_*` (local, uncommitted).

## Disk hygiene

```bash
python scripts/check_release_disk_capacity.py
python scripts/clean_agentmon_test_artifacts.py --dry-run
python scripts/clean_agentmon_test_artifacts.py --force
```

Never use clean script on production `data/*.sqlite` — it preserves them by default.
