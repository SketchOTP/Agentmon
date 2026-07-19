# AgentMon

Local-first artificial creature-mind with diegetic Monster UI and operator governance surfaces.

**Release:** `v1.0.0-rc.1` (release candidate — not final v1.0.0)  
**D-117 Path D:** Exact-response production authority remains on Path D; final `v1.0.0` tag blocked until honest D-117 disposition.

## What this is

AgentMon runs on your machine. SQLite holds durable state; Kuzu graph is optional enrichment. LLM calls leave the machine only when you configure providers (Provider Lab).

## Quick links

| Doc | Purpose |
| --- | --- |
| [QUICK_START.md](docs/QUICK_START.md) | Install, start backend + frontend |
| [INSTALL_LINUX.md](docs/INSTALL_LINUX.md) | Linux install |
| [INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md) | Windows install |
| [USER_GUIDE.md](docs/USER_GUIDE.md) | Creature / Monster experience |
| [OPERATOR_GUIDE.md](docs/OPERATOR_GUIDE.md) | Governance, backups, release panels |
| [KNOWN_LIMITATIONS_v1.0.0.md](docs/KNOWN_LIMITATIONS_v1.0.0.md) | RC honesty list |

## Development

```bash
# Backend
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --port 8018

# Frontend
cd frontend && npm install && npm run dev
```

Open `http://localhost:3018` (or port shown by Next.js).

## Release packaging

```bash
python scripts/check_release_disk_capacity.py
python scripts/build_release_artifacts.py
python scripts/run_clean_install_smoke.py --artifact-dir dist/release/v1.0.0-rc.1/linux
```

Artifacts land under `dist/release/v1.0.0-rc.1/`.

## Data directory

Default: `./data` (override with `AGENTMON_DATA_DIR`). Contains `agentmon.sqlite`, optional Kuzu brain, avatars, backups.

## Stop exact-response authority

Use **Provider Lab → Exact Response Production** panel kill switch (operator-only). Do not enable permanent exact-response authority until D-117 Path A authorization.

## License

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
