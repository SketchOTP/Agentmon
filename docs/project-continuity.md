# AgentMon — Project Continuity

Manual fallback when Mimir MCP is unavailable.

## Read first

1. `.agent/CURRENT.md` — active directive and blockers
2. `.agent/PROJECT_GOAL.md` — product and architecture source of truth
3. `tail -n 40 .agent/OUTCOMES.md` — recent session results
4. `tail -n 40 .agent/DIRECTIVES.md` — recent asks and acceptance criteria

## Agent context

- **Mimir slug:** `agentmon`
- **Stack (planned):** Python/FastAPI, Next.js, KuzuDB Brain, SQLite audit, LM Studio embeddings
- **Governance:** `AGENTS.md`, `.cursor/rules/`

## Session outcome (manual)

When `memory_record_outcome` is blocked, append to `.agent/OUTCOMES.md` and include the session summary in the agent's final response for later Mimir entry.
