# Phase 1 Extended Table Specs (D-038a)

**Animus directive:** D-038a  
**Companion:** `backend/docs/PHASE_1_SCHEMA_GAP_REPORT.md`  
**Audit date:** 2026-07-08

## Net-new DDL verdict

Fresh-init diagnostics found **zero** `referenced-in-code-but-missing` SQLite tables and **zero** net-new Kuzu node types. **No new `CREATE TABLE` or `CREATE NODE TABLE` DDL is required** before Phase-1 avatar/birth/origin persistence can run non-stubbed against current schema.

| Proposed net-new | Count |
|------------------|------:|
| SQLite tables | 0 |
| Kuzu node types | 0 |
| **Total (cap = 6)** | **0** |

This document formalizes **existing** non-§10.2 tables and Kuzu objects that Phase-1 origin/birth/avatar code already consumes — for D-038b review and service-alignment work, not for new DDL in D-038a.

**§10.2 tables and D-031–D-033 Kuzu Phase-1 relationships are not re-specified here.**

---

## SQLite — existing Phase-1 avatar/birth/origin tables

Column style matches `SECTION_10_2_TABLE_SPECS`: table → column → type → nullable → notes.  
**Source of truth for live DDL:** `backend/app/schemas/sqlite_ddl.py` (`*_DDL` constants).

### `origin_sessions`

| Column | Type | Nullable | Notes |
|--------|------|----------|-------|
| `id` | TEXT | no (PK) | Session UUID |
| `status` | TEXT | no | Default `in_progress`; `completed` on finish |
| `step_index` | INTEGER | no | Default `0`; wizard progress |
| `selections_json` | TEXT | no | Default `{}`; serialized user choices |
| `result_json` | TEXT | yes | `OriginCompletionResult` JSON when done |
| `created_at` | TEXT | no | ISO-8601 UTC |
| `updated_at` | TEXT | no | ISO-8601 UTC |

**Consumers:** `app/services/origin_service.py`  
**Immutability:** mutable (session state updates allowed)

### `avatar_genomes`

| Column | Type | Nullable | Notes |
|--------|------|----------|-------|
| `id` | TEXT | no (PK) | Genome UUID |
| `agent_id` | TEXT | no | FK → `agents(id)` |
| `genome_json` | TEXT | no | Serialized `AvatarGenome` |
| `avatar_prompt` | TEXT | no | Deterministic prompt string |
| `version` | INTEGER | no | Default `1` |
| `created_at` | TEXT | no | ISO-8601 UTC |

**Consumers:** `app/services/origin_service.py`, `app/api/agent.py`  
**Immutability:** append-style by version (no UPDATE trigger; new rows for new versions)

### `birth_certificates`

| Column | Type | Nullable | Notes |
|--------|------|----------|-------|
| `id` | TEXT | no (PK) | Certificate UUID |
| `agent_id` | TEXT | no | FK → `agents(id)` |
| `name` | TEXT | no | Agent display name at birth |
| `species` | TEXT | no | Species label |
| `born_date` | TEXT | no | ISO date string |
| `starting_type` | TEXT | no | Origin starting type |
| `nature` | TEXT | no | Personality nature label |
| `starter_moves_json` | TEXT | no | JSON array of starter moves |
| `original_form_json` | TEXT | no | Serialized original form snapshot |
| `locked_visual_traits_json` | TEXT | no | Serialized locked traits |
| `creator_preferences_json` | TEXT | no | Serialized creator prefs |
| `first_avatar_prompt` | TEXT | no | Prompt at birth |
| `personality_genome_id` | TEXT | no | Synthetic id (`{agent_id}:personality`); no separate `personality_genomes` table |
| `avatar_genome_id` | TEXT | no | FK logical → `avatar_genomes(id)` |
| `created_at` | TEXT | no | ISO-8601 UTC |

**Consumers:** `app/services/birth_certificate_service.py`, `app/services/origin_service.py`, `app/api/agent.py`  
**Immutability:** append-only — triggers `prevent_birth_cert_update`, `prevent_birth_cert_delete` on fresh init

### `agents` (avatar/birth columns only — §10.2 table, subset documented for origin path)

| Column | Type | Nullable | Notes |
|--------|------|----------|-------|
| `current_avatar_genome_id` | TEXT | yes | Points to active `avatar_genomes.id` |
| `personality_genome_json` | TEXT | no | Default `{}`; embedded `PersonalityGenome` (no separate table) |
| `evolution_stage` | TEXT | no | Default `Hatchling` at origin |

**Consumers:** `app/services/origin_service.py`, `app/api/agent.py`

### Tables explicitly **not** spec'd as net-new

| Table | Reason |
|-------|--------|
| `avatar_images` | Zero SQL references under `backend/app/`; not required for Phase-1 |
| `personality_genomes` | Personality stored in `agents.personality_genome_json` |

---

## Kuzu Phase 1 — existing objects (no net-new DDL)

All nodes and Phase-1 relationships below are **already created** by `initialize_kuzu()` on fresh init. D-038b should focus on **writers**, not new graph DDL.

### Nodes used by origin / avatar path

#### `Agent`

| Property | Type | Notes |
|----------|------|-------|
| `id` | STRING | PK |
| `name` | STRING | |
| `level` | INT64 | Default 1 at origin |
| `total_xp` | INT64 | Default 0 |
| `current_level_xp` | INT64 | Default 0 |
| `evolution_stage` | STRING | Migrated column; set `Hatchling` at origin |
| `status` | STRING | e.g. `active` |
| `created_at` | STRING | ISO-8601 |

**Writer:** `origin_service._persist_kuzu`

#### `AvatarGenome`

| Property | Type | Notes |
|----------|------|-------|
| `id` | STRING | PK; matches SQLite `avatar_genomes.id` |
| `agent_id` | STRING | |
| `base_species` | STRING | From locked traits |
| `primary_color` | STRING | |
| `signature_mark` | STRING | |
| `style_lock` | STRING | |
| `avatar_prompt` | STRING | |
| `created_at` | STRING | |

**Writer:** `origin_service._persist_kuzu`

#### `AvatarImage` (DDL only — Phase 2+ population)

| Property | Type | Notes |
|----------|------|-------|
| `id` | STRING | PK |
| `agent_id` | STRING | |
| `genome_id` | STRING | |
| `image_path` | STRING | |
| `created_at` | STRING | |
| + §10.3 metadata | STRING/INT64 | `source`, `confidence`, `updated_at`, … |

**Writer:** none in Phase-1 services  
**Deferral:** image render pipeline (Phase 2+)

### Relationships — origin / avatar path

| Relationship | Endpoints | Properties | Phase-1 writer | D-038b note |
|--------------|-----------|------------|----------------|-------------|
| `AGENT_HAS_AVATAR` | Agent → AvatarGenome | `linked_at` | `origin_service` | Extra rel (not in 16-rel checklist) |
| `AVATAR_GENOME_DERIVED_FROM` | AvatarGenome → Agent | `derived_at` | **none** | Canonical Phase-1 rel exists; align or document duplicate semantics |
| `AVATAR_IMAGE_GENERATED_FROM` | AvatarImage → AvatarGenome | `generated_at` | **none** | Deferred until `AvatarImage` nodes exist |

### Orphan-edge pull-forwards

**None.** `initialize_kuzu` reports `skipped_phase1_rels: []` — all Phase-1 relationship endpoints exist on fresh init.

---

## D-038b implementation checklist (documentation only)

1. **No SQLite/Kuzu DDL** unless a future directive discovers new consumer references.
2. **Service alignment:** wire `AVATAR_GENOME_DERIVED_FROM` or formally adopt `AGENT_HAS_AVATAR` as the origin edge.
3. **Optional:** `registry.py` entries for `golden_fixtures` / `golden_eval_runs`.
4. **Optional:** regression test for `birth_certificates` immutability triggers (triggers already on fresh init).
