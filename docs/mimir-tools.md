# Mimir MCP Tools — AgentMon

On-demand reference. Load when using Mimir memory, skills, approvals, or telemetry.

**AgentMon project slug:** `agentmon`

Core rule in `AGENTS.md` § Mimir MCP: use Mimir when available; do not duplicate facts in `.agent/LEARNINGS.md` unless audit requires both.

If Mimir MCP is unavailable:

- Do not pretend tools were used
- Mark reporting as `BLOCKED`
- Include the exact reason
- Fall back to `.agent/OUTCOMES.md` + `docs/project-continuity.md`

Never store in Mimir: secrets, credentials, `.env`, API keys, raw dumps, full files, private user data, noisy temporary details.

---

## Required Mimir Flow

**At task start:**

1. `memory_recall` with `project`: `agentmon`
2. `project_status_summary` if resuming dormant or unclear work
3. `memory_search` before creating/modifying potentially existing functionality
4. `skill_list` before reusable automation or orchestration work

**During work:**

1. `memory_remember` for durable discoveries
2. `reflection_log` for repeated failures or major lessons
3. `approval_request` before approval-gated changes (schema, deps, security, destructive edits)

**At completion:**

1. Run relevant verification
2. Inspect final diff
3. **Required:** `memory_record_outcome` with `project`: `agentmon` before final response when Mimir is reachable

Never report `session outcome recorded: no`. Use `yes` only if the tool succeeded; use `BLOCKED (<reason>)` only after a failed attempt or when MCP is unavailable.

---

## Complements (Not Substitutes)

| MCP | Role |
|---|---|
| **Mimir** | Durable project memory and session outcomes |
| **Serena** | Symbol-level code navigation — see `docs/serena-tools.md` |
| **cocoindex-code** | Semantic code search — see `docs/cocoindex-code.md` |

Use all available MCPs at task start. Do not rely on chat memory alone.

---

## Cursor Adapter

`.cursor/rules/02-mimir.mdc` — pointer; full tool tables in `AGENTS.md` § Mimir MCP.
