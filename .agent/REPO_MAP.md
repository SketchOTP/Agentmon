# REPO_MAP.md — AgentMon

## Governance
- `.agent/PROJECT_GOAL.md` — product and architecture source of truth
- `AGENTS.md` — agent governance (symlinked by CLAUDE.md, GEMINI.md)
- `.cursor/rules/` — Cursor rule adapters (governance, Mimir, Serena, cocoindex)

## Agent memory
- `.agent/CURRENT.md` — mutable working state
- `.agent/DIRECTIVES.md` — append-only task log
- `.agent/OUTCOMES.md` — append-only results
- `.agent/LEARNINGS.md` — repo-specific lessons
- `.agent/REPO_MAP.md` — this file

## Tooling
- `.cursor/mcp.json` — cocoindex-code MCP config
- `.cocoindex_code/` — cocoindex index (gitignored; run `ccc init` + `ccc index`)
- `.serena/project.yml` — Serena project `Agentmon`

## Backend
- `backend/docs/schema_verification_report.md` — D-033 §10.2 SQLite + trigger + Kuzu rel audit proof
- `backend/docs/SECTION_10_2_CONSUMER_AUDIT.md` — D-035/D-036 §10.2 consumer audit artifact (auto-discovery)
- `backend/app/main.py` — FastAPI app, lifespan DB bootstrap, provider probes
- `backend/app/config.py` — settings, provider config schemas
- `backend/app/db/sqlite.py` — SQLite connection, §10.2 init, forward migrations
- `backend/app/db/kuzudb.py` — Kuzu Phase 1 DDL, skill sync + dual_write_avatar_image helpers
- `backend/app/schemas/sqlite_ddl.py` — §10.2 DDL, avatar_images, forward migrations, xp_ledger triggers
- `backend/app/api/provider_lab.py` — Provider Lab REST routes
- `backend/app/api/origin.py` — Origin Sequence REST routes
- `backend/app/api/tasks.py` — Task submit + list endpoints
- `backend/app/api/golden.py` — Golden Eval Suite REST routes (+ GET /status)
- `backend/app/api/research.py` — Research unknowns list + resolve endpoints
- `backend/app/api/audit_ledger.py` — Merged XP ledger + audit log timeline
- `backend/app/api/knowledge_dex.py` — KuzuDB claims and sources
- `backend/app/api/moves.py` — Stub moves and level-based slot capacity
- `backend/app/api/agent.py` — Agent summary with SQLite profile + Kuzu neighborhood
- `backend/app/api/brain_map.py` — Brain Map scoped Kuzu graph views
- `backend/app/services/provider_service.py` — provider CRUD, capability probes, StructuredOutputError contract
- `backend/app/services/skill_evaluator_service.py` — Skill Evaluator structured-output path (pre-HTTP)
- `backend/app/services/origin_service.py` — origin wizard flow, genome + avatar_images dual-write
- `backend/app/services/birth_certificate_service.py` — immutable birth cert writes (deferred commit option)
- `backend/app/services/agent_loop_service.py` — main agent loop and eval pipeline
- `backend/app/services/xp_service.py` — XP formula, ledger replay, level recompute, sequential evolution gates
- `backend/app/api/agent.py` — GET summary + POST recompute-level
- `backend/app/services/golden_eval_service.py` — calibration fixtures, suite runner, reliability
- `backend/app/services/research_service.py` — 3-agent research pipeline, Kuzu commit, +15 XP
- `backend/app/services/avatar_prompt.py` — deterministic avatar prompt builder
- `backend/app/services/avatar_genome_hash.py` — canonical SHA-256 hash for AvatarGenome cache keys
- `backend/app/schemas/genomes.py` — PersonalityGenome, AvatarGenome, BirthCertificate
- `backend/app/schemas/origin.py` — origin API request/response models
- `backend/app/schemas/tasks.py` — task submit/list API models
- `backend/app/services/search_service.py` — semantic vs keyword-only search mode
- `backend/app/schemas/validation_schemas.py` — injection guard, structured output registry
- `backend/app/schemas/registry.py` — schema catalog (implemented vs stub)
- `backend/app/schemas/sqlite_ddl.py` — SQLite DDL including golden_fixtures tables
- `backend/app/schemas/golden_eval.py` — Golden Eval API models
- `backend/app/schemas/research.py` — Unknown quest API models
- `backend/app/schemas/audit_ledger.py` — Audit ledger merged timeline models
- `backend/app/schemas/knowledge_dex.py` — Knowledge Dex API models
- `backend/app/schemas/moves.py` — Moves API models
- `backend/app/schemas/agent.py` — Agent Summary API models
- `backend/app/schemas/brain_map.py` — Brain Map API models
- `backend/app/permissions/models.py` — permission scopes and defaults
- `backend/app/audit/logger.py` — append-only audit log
- `backend/tests/test_foundation.py` — Phase 0 foundation tests
- `backend/tests/test_provider_lab.py` — Provider Lab milestone tests
- `backend/tests/test_origin.py` — Origin Sequence API tests
- `backend/tests/test_tasks.py` — task submit, eval schemas, XP triggers
- `backend/tests/test_golden_eval.py` — Golden Eval DDL, seed, suite, XP scaling tests
- `backend/tests/test_research.py` — Research schemas, Kuzu DDL, resolve pipeline tests
- `backend/tests/test_dashboard_apis.py` — Audit ledger, knowledge dex, moves API tests
- `backend/tests/test_agent_summary.py` — Agent summary API tests
- `backend/tests/test_xp_service.py` — XP level curve, evolution gates, recompute sync tests
- `backend/tests/test_schema_completeness.py` — §10.2 SQLite + Phase 1 Kuzu schema completeness
- `backend/tests/test_sqlite_consumer_column_audit.py` — D-035/D-036 consumer column + inventory guard
- `backend/tests/sqlite_consumer_audit_helpers.py` — AST auto-discovery + CORE_TABLE_SERVICE_MANIFEST + §10.2 column audit
- `backend/docs/PHASE_1_SCHEMA_GAP_REPORT.md` — D-038a non-§10.2 schema gap classification + raw diagnostics
- `backend/docs/PHASE_1_EXTENDED_TABLE_SPECS.md` — D-038a canonical specs for existing avatar/birth/origin tables
- `backend/tests/test_xp_ledger_triggers.py` — xp_ledger append-only trigger regression (D-033)
- `backend/tests/test_kuzu_relationship_tables.py` — Kuzu Phase-1 rel table regression (D-033)
- `backend/tests/schema_foundation_helpers.py` — shared schema-foundation assertion helpers
- `backend/tests/test_brain_map.py` — Brain Map API tests
- `backend/tests/test_avatar_genome_hash.py` — AvatarGenome hash/prompt determinism tests
- `backend/tests/conftest.py` — shared fixtures with Kuzu gc cleanup

## Frontend
- `frontend/src/app/layout.tsx` — dashboard shell, nav, theme toggle
- `frontend/src/app/provider-lab/page.tsx` — Provider Lab live status UI
- `frontend/src/app/battle-console/page.tsx` — Battle Console prompt submit and history
- `frontend/src/app/battle-console/battle.css` — Battle Console page styles
- `frontend/src/app/unknown-quests/page.tsx` — Unknown Quests board and research details
- `frontend/src/app/unknown-quests/quests.css` — Unknown Quests page styles
- `backend/app/api/moves.py` — GET/POST/PATCH/archive moves via SkillLifecycleService
- `backend/app/services/skill_lifecycle_service.py` — SQLite+Kuzu skill lifecycle orchestration
- `frontend/src/app/moves/moves.css` — Moves page styles
- `frontend/src/app/knowledge-dex/page.tsx` — Searchable knowledge claims grid
- `frontend/src/app/knowledge-dex/knowledge.css` — Knowledge Dex page styles
- `frontend/src/app/audit-ledger/page.tsx` — Merged ledger timeline with filters
- `frontend/src/app/audit-ledger/ledger.css` — Audit Ledger page styles
- `frontend/src/app/agent-summary/page.tsx` — Agent profile, cert, XP, mini graph
- `frontend/src/app/agent-summary/summary.css` — Agent Summary page styles
- `frontend/src/app/brain-map/page.tsx` — Brain Map D3 graph, filters, node drawer
- `frontend/src/app/brain-map/brain-map.css` — Brain Map page styles
- `frontend/tests/brain-map.spec.ts` — Brain Map Playwright E2E tests
- `frontend/src/components/LoadingState.tsx` — shared loading UI
- `frontend/src/components/EmptyState.tsx` — shared empty UI
- `frontend/src/components/ErrorState.tsx` — shared error UI with retry
- `frontend/src/components/TaskHistoryList.tsx` — expandable task history list
- `frontend/src/lib/api.ts` — backend API client for dashboard pages
- `frontend/src/lib/routes.ts` — 16 dashboard route definitions
- `frontend/src/components/PlaceholderPage.tsx` — generic page shell
- `frontend/src/app/globals.css` — vanilla CSS theme variables

- `docs/cocoindex-code.md` — semantic search reference
- `docs/serena-tools.md` — symbol navigation reference
- `docs/mimir-tools.md` — Mimir memory reference
- `docs/project-continuity.md` — Mimir fallback continuity
