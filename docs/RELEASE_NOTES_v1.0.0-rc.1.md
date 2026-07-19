# Release Notes — v1.0.0-rc.1

**Date:** 2026 (D-118W2 qualification wave)  
**Git:** built from workspace HEAD at package time (`manifest.json` → `source_commit`)

## Highlights

- Local-first AgentMon brain (SQLite + optional Kuzu)
- Production release readiness contract and blocker register
- Backup/restore P0 path with verify + independent restore drill
- Permissions API with audited grants
- High-risk task governance classifier
- Release packaging under `dist/release/v1.0.0-rc.1/`
- Qualification harness scripts → `.architect/d118_*`

## Packaging

```bash
python scripts/build_release_artifacts.py
python scripts/run_clean_install_smoke.py
```

Includes Linux artifact and Windows **layout** (zip-ready folder).

## Documentation

Install, operator, provider, brain, XP, backup, security, troubleshooting, privacy, and limitation docs added under `docs/`.

## D-117 / Path D

- Exact-response production remains on **Path D**
- Kill switch: Provider Lab → Exact Response Production panel
- Final `v1.0.0` tag **not** cut until honest D-117 terminal disposition

## Upgrade notes

1. Backup current `AGENTMON_DATA_DIR`
2. Install new artifact or git pull
3. Run migrations on first backend start (SQLite forward migrations)
4. Re-run provider probes in Provider Lab

## Known issues

See [KNOWN_LIMITATIONS_v1.0.0.md](KNOWN_LIMITATIONS_v1.0.0.md).

## Checksums

Per-file SHA256 recorded in each platform `manifest.json`.
