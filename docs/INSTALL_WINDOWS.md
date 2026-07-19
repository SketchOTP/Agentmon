# Install — Windows

## Prerequisites

- Python 3.10+ from python.org (check **Add to PATH**)
- Node.js 20 LTS
- Git for Windows

## Install from source

```powershell
cd Agentmon
python -m venv backend\.venv
backend\.venv\Scripts\activate
pip install -U pip
pip install -e "backend/[dev]"

cd frontend
npm ci
```

## Data directory

```powershell
mkdir $env:LOCALAPPDATA\Agentmon\data
setx AGENTMON_DATA_DIR "$env:LOCALAPPDATA\Agentmon\data"
```

Open a new terminal after `setx`.

## Run

Terminal 1:

```powershell
backend\.venv\Scripts\activate
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8018
```

Terminal 2:

```powershell
cd frontend
npm run dev
```

Browse to `http://localhost:3018`.

## Release layout (zip-ready)

Build on Linux produces a Windows folder layout:

```text
dist/release/v1.0.0-rc.1/windows/
  bin/agentmon.bat
  backend/
  frontend/
  docs/
  manifest.json
```

Zip that folder for distribution. Verify with `run_clean_install_smoke.py` on Linux against the linux artifact; on Windows, confirm `manifest.json` checksums manually or re-run hash checks.

## Firewall

Backend binds to `127.0.0.1` by default. Provider calls to localhost LM Studio or remote RouterBot require outbound network — see [PROVIDER_SETUP.md](PROVIDER_SETUP.md).

## RC status

v1.0.0-rc.1 — not final v1.0.0. Path D exact-response authority may still block the final tag.
