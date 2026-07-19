# Quick Start — AgentMon v1.0.0-rc.1

## Prerequisites

- Python 3.10+
- Node.js 20+ (frontend)
- Optional: local LM Studio or RouterBot for LLM routes

## 1. Clone and install

```bash
cd Agentmon
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cd ../frontend && npm install
```

Windows: use `\.venv\Scripts\activate` and see [INSTALL_WINDOWS.md](INSTALL_WINDOWS.md).

## 2. Set data directory

```bash
export AGENTMON_DATA_DIR="$PWD/data"   # Linux/macOS
```

Keep this path stable — it holds your creature's brain.

## 3. Start services

Terminal A (backend):

```bash
cd backend && source .venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8018
```

Terminal B (frontend):

```bash
cd frontend && npm run dev
```

Open the URL printed by Next.js (typically `http://localhost:3018`).

## 4. First run — Origin

If no agent exists, complete the Origin flow in the UI to birth your AgentMon.

## 5. Configure providers (optional)

Open **Provider Lab** (operator route). Without providers, many evaluators degrade gracefully; embeddings and image generation may be unavailable.

## 6. Backups

Use **Backup & Restore** (operator route) before upgrades. See [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md).

## Release artifact install

If using `dist/release/v1.0.0-rc.1/`:

```bash
./bin/agentmon   # prints start commands
python scripts/run_clean_install_smoke.py --artifact-dir /path/to/linux
```

## RC status

This is **v1.0.0-rc.1**, not final v1.0.0. D-117 Path D may still block the final tag. See [KNOWN_LIMITATIONS_v1.0.0.md](KNOWN_LIMITATIONS_v1.0.0.md).
