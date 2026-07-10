# Schema Verification Report (D-033)

**Directive:** D-033 — database foundation verification before SkillLifecycleService / `/api/moves`  
**Audit date:** 2026-07-08  
**Canonical SQLite checklist:** `backend/app/schemas/sqlite_ddl.py` → `SECTION_10_2_TABLE_SPECS`  
**Canonical Kuzu Phase-1 rels:** `backend/app/db/kuzudb.py` → `KUZU_PHASE_1_REL_TABLES`  
**Evidence method:** fresh `initialize_sqlite()` + `bootstrap_kuzu()` on empty temp paths; `sqlite_master` / `PRAGMA table_info` / `PRAGMA index_list`; Kuzu `CALL show_tables()` via `initialize_kuzu` summary.

## Executive summary

| Area | Required | Present at audit | Gaps closed in D-033 |
|------|----------|----------------|----------------------|
| §10.2 SQLite tables | 13 | 13 | None — all complete on fresh init |
| xp_ledger append-only triggers | 2 | 2 | None |
| Kuzu Phase-1 relationship tables | 16 | 16 | None |

**Conclusion:** D-030/D-031/D-032 foundation is verified complete. No DDL or migration changes were required in D-033.

---

## 1. Section 10.2 SQLite tables

**Checklist source:** `SECTION_10_2_TABLE_SPECS` (13 tables, 133 spec columns total).

**Provisioning paths:**

| Path | Tables |
|------|--------|
| Full `CREATE TABLE IF NOT EXISTS` on fresh init | 9 foundation tables (`source: d031_foundation`) |
| Legacy table + `SECTION_10_2_FORWARD_MIGRATIONS` (`ADD COLUMN`) | 4 tables (`source: upgraded_via_forward_migration`) |

**Indexes:** No explicit `CREATE INDEX` statements exist in §10.2 DDL. Fresh init shows only `sqlite_autoindex_*` (primary-key) indexes per table.

### Table inventory

| Table | Status | Spec source | Spec columns | Live columns | Evidence |
|-------|--------|-------------|--------------|--------------|----------|
| `agents` | **present** | `d031_foundation` | 11 | 11 | `sqlite_master` row + `PRAGMA table_info` |
| `tasks` | **present** | `d031_foundation` | 9 | 9 | `sqlite_master` row + `PRAGMA table_info` |
| `task_attempts` | **present** | `d031_foundation` | 10 | 11 | spec columns complete; live extension `status` via `SQLITE_FORWARD_MIGRATIONS` |
| `evaluations` | **present** | `d031_foundation` | 11 | 11 | `sqlite_master` row + `PRAGMA table_info` |
| `truth_audits` | **present** | `d031_foundation` | 10 | 10 | `sqlite_master` row + `PRAGMA table_info` |
| `xp_ledger` | **present** | `d031_foundation` | 9 | 9 | `sqlite_master` row + `PRAGMA table_info` |
| `unknowns` | **present** | `d031_foundation` | 11 | 11 | `sqlite_master` row + `PRAGMA table_info` |
| `skills` | **present** | `upgraded_via_forward_migration` | 21 | 21 | `CREATE TABLE` + `SECTION_10_2_FORWARD_MIGRATIONS` |
| `skill_usage` | **present** | `upgraded_via_forward_migration` | 12 | 12 | `CREATE TABLE` + `SECTION_10_2_FORWARD_MIGRATIONS` |
| `skill_tombstones` | **present** | `upgraded_via_forward_migration` | 6 | 6 | `CREATE TABLE` + `SECTION_10_2_FORWARD_MIGRATIONS` |
| `provider_configs` | **present** | `d031_foundation` | 10 | 13 | spec columns complete; live extensions `provider_role`, `timeout_seconds`, `max_retries` |
| `provider_capability_tests` | **present** | `d031_foundation` | 8 | 10 | spec columns complete; live extensions `latency_ms`, `capability_tier` |
| `backups` | **present** | `upgraded_via_forward_migration` | 5 | 5 | `CREATE TABLE` + `SECTION_10_2_FORWARD_MIGRATIONS` |

**Live extensions** (beyond Master Brief §10.2 inventory, documented in `SQLITE_LIVE_COLUMN_EXTENSIONS` / `DRIFT_NOTES`): not treated as §10.2 gaps.

**Non-§10.2 tables** on fresh init (intentionally excluded from this checklist): `audit_log`, `system_state`, `birth_certificates`, `origin_sessions`, `avatar_genomes`, `golden_fixtures`, `golden_eval_runs`, etc.

---

## 2. xp_ledger append-only triggers

**DDL source:** `XP_LEDGER_IMMUTABILITY_TRIGGERS` in `sqlite_ddl.py`  
**Attached table:** `xp_ledger`

| Trigger name | Timing | Status | sqlite_master evidence |
|--------------|--------|--------|------------------------|
| `prevent_xp_ledger_update` | `BEFORE UPDATE` | **present** | `type=trigger`, `tbl_name=xp_ledger` |
| `prevent_xp_ledger_delete` | `BEFORE DELETE` | **present** | `type=trigger`, `tbl_name=xp_ledger` |

**Behavior proof:** `UPDATE xp_ledger` and `DELETE FROM xp_ledger` raise SQLite error matching `append-only` (see automated tests below).

---

## 3. Kuzu Phase-1 relationship tables (16)

**Canonical list:** `KUZU_PHASE_1_REL_TABLES` in `kuzudb.py`  
**Creation pattern:** `initialize_kuzu()` creates endpoint node tables from `CORE_NODE_DDL`, then executes `KUZU_PHASE_1_REL_DDL[rel]` when both endpoints exist. Fresh init: `skipped_phase1_rels == []`.

| Relationship table | FROM → TO | Status | Created in D-033 |
|--------------------|-----------|--------|------------------|
| `AGENT_COMPLETED_TASK` | Agent → Task | **present** | No (pre-existing) |
| `TASK_HAS_ATTEMPT` | Task → TaskAttempt | **present** | No |
| `TASK_USED_SKILL` | Task → Skill | **present** | No |
| `TASK_PRODUCED_UNKNOWN` | Task → Unknown | **present** | No |
| `TASK_EARNED_XP` | Task → XPEvent | **present** | No |
| `EVALUATION_SCORED_ATTEMPT` | Evaluation → TaskAttempt | **present** | No |
| `TRUTH_AUDIT_FLAGGED_CLAIM` | TruthAudit → KnowledgeClaim | **present** | No |
| `UNKNOWN_RESOLVED_BY_RESEARCH` | Unknown → ResearchResult | **present** | No |
| `RESEARCH_CREATED_KNOWLEDGE` | ResearchResult → KnowledgeClaim | **present** | No |
| `SKILL_HAS_TOMBSTONE` | Skill → SkillTombstone | **present** | No |
| `SKILL_USED_IN_TASK` | Skill → Task | **present** | No |
| `EVOLUTION_TRIGGERED_BY` | EvolutionEvent → Agent | **present** | No |
| `AVATAR_IMAGE_GENERATED_FROM` | AvatarImage → AvatarGenome | **present** | No |
| `AVATAR_GENOME_DERIVED_FROM` | AvatarGenome → Agent | **present** | No |
| `PROVIDER_RUNS_MODEL` | Provider → Model | **present** | No |
| `MODEL_ASSIGNED_TO_ROLE` | Model → Provider | **present** | No |

**Note:** Fresh Kuzu init also creates 3 non–Phase-1 rel tables (`AGENT_HAS_AVATAR`, `AGENT_EARNED_BADGE`, `KNOWLEDGE_SUPPORTED_BY_SOURCE`) from `KUZU_EXTRA_REL_DDL`; these are outside the 16-rel Phase-1 checklist.

---

## 4. Automated test coverage (regression)

| Concern | Test module | Key assertions |
|---------|-------------|----------------|
| §10.2 SQLite tables + column types | `tests/test_schema_completeness.py` | `assert_section_10_2_sqlite` via live introspection |
| Legacy partial DB upgrade | `tests/test_schema_completeness.py` | `test_sqlite_legacy_partial_tables_upgrade_to_section_10_2` |
| §10.2 index policy | `tests/test_schema_completeness.py` | `test_section_10_2_sqlite_has_no_custom_indexes_beyond_autoincrement` |
| xp_ledger triggers (sqlite_master) | `tests/test_xp_ledger_triggers.py` | named triggers, BEFORE UPDATE vs BEFORE DELETE |
| xp_ledger append-only behavior | `tests/test_xp_ledger_triggers.py` | UPDATE/DELETE rejected with `append-only` |
| Kuzu 16 rel tables | `tests/test_kuzu_relationship_tables.py` | count=16, all active, zero skips on fresh init |
| Shared helpers | `tests/schema_foundation_helpers.py` | reused by completeness + trigger tests |

**Run:** `cd backend && .venv/bin/python -m pytest -q`

---

## 5. Out of scope (deferred)

- SkillLifecycleService
- `/api/moves` route replacement
- Moves frontend
- Dual-write / tombstone business logic
- New sync coordinator or two-phase commit

**Completion gate:** Foundation verified — moves/skills lifecycle work may proceed.
