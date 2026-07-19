# Third-Party Notices

AgentMon v1.0.0-rc.1 bundles and depends on open-source components. This file summarizes major dependencies; see lockfiles for full transitive trees.

## Backend (Python)

Source: `backend/pyproject.toml`

| Component | License (typical) |
| --- | --- |
| FastAPI | MIT |
| Uvicorn | BSD |
| Pydantic | MIT |
| Kuzu | MIT |
| PyYAML | MIT |
| pytest / httpx (dev) | MIT |

Run `pip-licenses` in your venv for a generated notice list if required for distribution.

## Frontend (Node)

Source: `frontend/package-lock.json`

| Component | License (typical) |
| --- | --- |
| Next.js | MIT |
| React | MIT |
| TypeScript | Apache-2.0 |

Run `npm license` in `frontend/` for details.

## Optional external services

Operator-configured — not shipped with AgentMon:

- RouterBot gateway
- LM Studio or other OpenAI-compatible hosts
- Mimir / Serena (development navigation — not runtime requirement)

## Attribution

Include this file in release artifacts (`scripts/build_release_artifacts.py` copies it).

No warranty; see project license terms in repository root when published.
