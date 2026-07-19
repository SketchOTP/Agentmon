# Install — Linux

## System packages

- Python 3.10 or newer (`python3 --version`)
- Node.js 20+ and npm
- `git` (for source installs)

Optional: `build-essential` if Kuzu wheels fail on your distro.

## Install from source

```bash
git clone <your-remote> Agentmon
cd Agentmon

python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -U pip
pip install -e "backend/[dev]"

cd frontend && npm ci
```

## Data directory

```bash
mkdir -p "$HOME/.local/share/agentmon"
export AGENTMON_DATA_DIR="$HOME/.local/share/agentmon"
```

Add the export to `~/.bashrc` if permanent.

## Run

```bash
# Backend
source backend/.venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8018 --app-dir backend

# Frontend
cd frontend && npm run dev
```

## Release tarball layout

After `python scripts/build_release_artifacts.py`, use:

```text
dist/release/v1.0.0-rc.1/linux/
  bin/agentmon
  backend/
  frontend/
  docs/
  manifest.json
```

Run `bin/agentmon` for documented start commands.

## Disk space

Before packaging or long soak tests:

```bash
python scripts/check_release_disk_capacity.py --min-gb 2
```

## systemd (optional)

AgentMon does not ship a production systemd unit in RC. Run backend and frontend under your user session or compose your own unit files pointing at the venv and `AGENTMON_DATA_DIR`.

## D-117 note

Exact-response production remains on Path D. Do not assume final v1.0.0 until release qualification completes.
