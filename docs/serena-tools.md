# Serena MCP Tools — AgentMon

On-demand reference. Load when inspecting unfamiliar code, tracing symbols, or performing surgical edits.

Serena provides **symbol-aware code navigation** via LSP-backed tools. Use before modifying code you have not read. Complements cocoindex-code semantic search (see `docs/cocoindex-code.md`).

**AgentMon project:** `Agentmon` (`.serena/project.yml`). Primary languages: Python (FastAPI backend), TypeScript (Next.js dashboard).

Configured globally in `~/.cursor/mcp.json` (server key `serena`).

---

## When to Use Serena

| Situation | Prefer Serena |
|---|---|
| Find a class, method, or function by name | `find_symbol`, `find_declaration` |
| Understand file/module structure | `get_symbols_overview` |
| Trace callers or references | `find_referencing_symbols` |
| Find interface implementations | `find_implementations` |
| Surgical symbol edit or rename | `replace_symbol_body`, `rename_symbol` |
| Broad "how does X work?" discovery | Use cocoindex-code `search` first |

**Task start:** Call `initial_instructions` once per session, then `activate_project` for `Agentmon` if needed.

---

## Code Inspection Workflow

```text
1. initial_instructions
2. activate_project (if needed)
3. get_symbols_overview (target file) OR find_symbol (known name)
4. find_referencing_symbols / find_declaration (trace impact)
5. read_file (narrow regions only)
6. Make smallest safe change
7. get_diagnostics_for_file (post-edit check)
```

For unfamiliar features, start with cocoindex-code `search`, then switch to Serena for symbol-level grounding.

---

## Symbol / Refactor / Search Guidance

- **Name paths:** `ClassName/methodName`; append `[0]` for overloads; prefix `/` for absolute path within file.
- **Depth:** Use `depth > 0` on `find_symbol` to include children (e.g., class methods).
- **Scope:** Pass `relative_path` to limit search to a file or directory.
- **Renames:** Prefer `rename_symbol` over manual search-replace for cross-file renames.
- **Deletes:** Use `safe_delete_symbol` to check references before removal.

Serena memory tools are for Serena-local navigation notes — **not** a substitute for Mimir durable memory.

---

## Cursor Adapter

`.cursor/rules/03-serena.mdc` — pointer only. Full tool tables in `AGENTS.md` § Code navigation MCPs.
