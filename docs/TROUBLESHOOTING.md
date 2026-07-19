# Troubleshooting

## Backend won't start

- Confirm Python 3.10+ and `pip install -e "backend/[dev]"`
- Check port 8018 not in use
- Verify `AGENTMON_DATA_DIR` is writable

## Frontend can't reach API

- Backend must run on `127.0.0.1:8018`
- CORS allows localhost ports — match Next dev port

## SQLite errors

```bash
python scripts/run_brain_integrity_gate.py
```

If integrity fails, restore from last verified backup.

## Kuzu / brain map empty

Expected degraded mode: SQLite still works. Ensure `kuzu` package installed and data dir permissions OK.

## Provider / evaluator failures

- Open Provider Lab probes
- Weak evaluator blocks high-risk tasks by design
- Check RouterBot key and LM Studio availability

## Disk full

```bash
python scripts/check_release_disk_capacity.py
python scripts/clean_agentmon_test_artifacts.py --force
```

## High-risk blocked battles

Read governance decision in audit ledger. Medical/legal prompts may be information-only. Shell prompts blocked for main_agent unless operator granted shell permission.

## Exact-response unexpected behavior

Disable via Provider Lab → Exact Response Production kill switch. Path D remains active for final tag — not a user bug.

## Release scripts fail

- Build artifacts first: `python scripts/build_release_artifacts.py`
- Smoke test: `python scripts/run_clean_install_smoke.py`

## Still stuck

Collect `.architect/d118_*` harness output and audit_log excerpts (no secrets).
