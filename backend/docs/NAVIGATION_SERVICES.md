# Navigation services (development)

Operational guide for AgentMon code-navigation tooling repaired under **D-094R**. These services support agent development only; they do not change product runtime behavior.

## Overview

| Service | Role | Required |
| --- | --- | --- |
| **Mimir** | Durable memory + hybrid code index (`code_search_hybrid`, `code_index_repo`) | Yes |
| **cocoindex-code (`ccc`)** | Semantic chunk search via local daemon | Yes |
| **Serena** | LSP symbol lookup, references, surgical edits | Yes |

Repository root for all tools: `/home/sketch/Projects/Agentmon`

---

## Mimir

### What it is

- Remote API (Docker on host) with local MCP proxy at `http://127.0.0.1:8787/mcp`
- Project slug: **agentmon**
- Client env: `~/.config/mimir/env`
- MCP config: `~/.cursor/mcp.json` (`mimir` server entry)

### Start

```bash
systemctl start mimir.service   # Docker Compose: mimir-api-1, mimir-worker-1, mimir-web-1
```

Ensure `MIMIR_API_KEY` and `MIMIR_ENDPOINT` are set (see `~/.config/mimir/env`).

### Stop

```bash
systemctl stop mimir.service
```

### Health check

```bash
python scripts/check_navigation_services.py
# or MCP: memory_recall project=agentmon query="Agentmon status"
```

### Code index path mapping

`code_index_repo` from the local MCP proxy runs inside the Mimir container filesystem:

| Host path | Container path |
| --- | --- |
| `/home/sketch/Projects/Agentmon` | `/host/projects/Agentmon` |

Use the container path when indexing through MCP if the host path fails.

### Logs

- Docker: `docker logs mimir-api-1`
- Cursor MCP: `~/.config/Cursor/logs/*/mcp-server-user-mimir.log`

### Rebuild (non-authoritative only)

- Refresh code index: Mimir `code_index_repo` with `force=true` on `/host/projects/Agentmon`
- Does **not** replace `.agent/` logs or AgentMon SQLite/Kuzu product databases

### Never delete

- `mimir.db` / production Mimir memory stores
- `.agent/DIRECTIVES.md`, `OUTCOMES.md`, `LEARNINGS.md` history
- AgentMon SQLite/Kuzu under configured `data_dir`

---

## cocoindex-code (`ccc`)

### What it is

- CLI: `/home/sketch/.local/bin/ccc` (package `cocoindex-code`)
- Global daemon socket: `~/.cocoindex_code/daemon.sock`
- Per-repo settings: `.cocoindex_code/settings.yml`
- Per-repo index DB: `.cocoindex_code/target_sqlite.db` (non-authoritative)
- Repo MCP: `.cursor/mcp.json` → `ccc mcp` with `COCOINDEX_CODE_HOST_CWD`

### Start

```bash
ccc doctor          # verifies embedding model and starts daemon if needed
# or
ccc daemon restart
```

### Stop

```bash
ccc daemon stop
```

Before removing a stale socket, confirm no owner:

```bash
lsof ~/.cocoindex_code/daemon.sock
fuser ~/.cocoindex_code/daemon.sock
```

### Health check

```bash
ccc daemon status
ccc status          # from repo root
ccc search --limit 1 "maybe_run_post_battle_learning_cycle"
python scripts/check_navigation_services.py
```

### Reindex (non-authoritative)

```bash
cd /home/sketch/Projects/Agentmon
ccc index
```

### Logs

`~/.cocoindex_code/daemon.log`

### Never delete

- AgentMon SQLite/Kuzu product data
- Authoritative `.agent/` append-only logs

---

## Serena

### What it is

- CLI: `/home/sketch/.local/bin/serena` (`serena-agent`)
- Global config: `~/.serena/serena_config.yml`
- Project config: `.serena/project.yml` (languages: `python`, `typescript`)
- MCP: Cursor spawns `serena start-mcp-server --project <workspace>`

### Start

Restart via Cursor (reload MCP) or:

```bash
pkill -f "serena start-mcp-server --project /home/sketch/Projects/Agentmon"
# Cursor restarts on next MCP use
```

### Required PATH (Serena MCP)

`~/.cursor/mcp.json` must expose:

- `/usr/bin` and `/bin` (pyright wrapper needs `realpath`, `dirname`)
- Node.js bin (e.g. NVM: `/home/sketch/.nvm/versions/node/v20.19.0/bin`)

Example:

```json
"PATH": "/home/sketch/.local/bin:/home/sketch/.nvm/versions/node/v20.19.0/bin:/usr/bin:/bin:${env:PATH}"
```

### Health check

```bash
python scripts/check_navigation_services.py
```

MCP smoke tests:

- `find_symbol` → `maybe_run_post_battle_learning_cycle`
- `find_referencing_symbols` on that symbol
- `get_symbols_overview` on `backend/app/services/golden_eval_remediation_campaign_service.py`

### Logs

`~/.serena/logs/<date>/mcp_*.txt`

### Cache rebuild (non-authoritative)

```bash
rm -rf .serena/cache/python .serena/cache/typescript
# restart Serena MCP
```

### Never delete

- `.serena/memories/` if it contains deliberate project notes you need
- Product source trees to “fix” indexing

---

## AgentMon workspace registration

| Tool | Registration |
| --- | --- |
| Mimir | Project slug `agentmon`; index via `code_index_repo` on container path |
| cocoindex | `ccc init` once; `COCOINDEX_CODE_HOST_CWD` in `.cursor/mcp.json` |
| Serena | Listed in `~/.serena/serena_config.yml` projects; `.serena/project.yml` in repo |

---

## Quick recovery sequence

```bash
cd /home/sketch/Projects/Agentmon
systemctl start mimir.service
ccc doctor
python scripts/check_navigation_services.py
# Reload Serena MCP in Cursor after PATH fixes
```

Expected: exit code `0`, all three services `healthy`.

---

## Related docs

- `docs/mimir-tools.md`
- `docs/cocoindex-code.md`
- `docs/serena-tools.md`
- `docs/project-continuity.md`
