# Phase 1 Schema Gap Report (D-038a)

**Animus directive:** D-038a (discovery + specification only)  
**Local directive:** D-20260708-1315-schema-gap-discovery  
**Audit date:** 2026-07-08  
**Evidence method:** Fresh `bootstrap_sqlite()` + `bootstrap_kuzu()` on empty temp paths; `sqlite_master` / `PRAGMA table_info`; Kuzu `CALL show_tables()`; repo grep inventories.

## Executive summary

| Metric | Count |
|--------|------:|
| §10.2 SQLite tables (D-031–D-033) | 13 — **all implemented** (out of scope for re-spec) |
| Non-§10.2 SQLite tables referenced under `backend/app/` | 7 — **all implemented** on fresh init |
| Net-new SQLite tables required for Phase-1 avatar/birth/origin | **0** |
| Kuzu Phase-1 node types (D-030/D-033) | 21 — **all present** on fresh init |
| Kuzu Phase-1 relationship tables (16) | 16 — **all present**; `skipped_phase1_rels: []` |
| Net-new Kuzu node types required | **0** |
| **Net-new SQLite + Kuzu node cap (6)** | **0 — cap not exceeded** |

**Conclusion:** Prior assumption that non-§10.2 SQLite tables and avatar/birth Kuzu nodes lack real DDL is **not supported** by fresh-init diagnostics. Phase-1 persistence for origin/birth/avatar genomes is **not blocked by missing DDL**. Remaining gaps are **service/graph alignment** (deferred to D-038b), not schema creation.

**Explicit exclusion:** §10.2 tables, `xp_ledger` append-only triggers, and the 16 Phase-1 Kuzu relationship tables delivered in D-031–D-033 were **not** re-implemented or re-specified in this directive.

**DDL path note:** Canonical SQLite DDL lives at `backend/app/schemas/sqlite_ddl.py` (not `backend/app/db/sqlite_ddl.py`).

---

## Step 1 — Diagnostic evidence (raw)

### 1.1 SQLite `sqlite_master` (full, fresh init)

```
type='index' | name='sqlite_autoindex_agents_1' | tbl_name='agents'
type='index' | name='sqlite_autoindex_avatar_genomes_1' | tbl_name='avatar_genomes'
type='index' | name='sqlite_autoindex_backups_1' | tbl_name='backups'
type='index' | name='sqlite_autoindex_birth_certificates_1' | tbl_name='birth_certificates'
type='index' | name='sqlite_autoindex_evaluations_1' | tbl_name='evaluations'
type='index' | name='sqlite_autoindex_golden_eval_runs_1' | tbl_name='golden_eval_runs'
type='index' | name='sqlite_autoindex_golden_fixtures_1' | tbl_name='golden_fixtures'
type='index' | name='sqlite_autoindex_origin_sessions_1' | tbl_name='origin_sessions'
type='index' | name='sqlite_autoindex_provider_capability_tests_1' | tbl_name='provider_capability_tests'
type='index' | name='sqlite_autoindex_provider_configs_1' | tbl_name='provider_configs'
type='index' | name='sqlite_autoindex_skill_tombstones_1' | tbl_name='skill_tombstones'
type='index' | name='sqlite_autoindex_skill_usage_1' | tbl_name='skill_usage'
type='index' | name='sqlite_autoindex_skills_1' | tbl_name='skills'
type='index' | name='sqlite_autoindex_system_state_1' | tbl_name='system_state'
type='index' | name='sqlite_autoindex_task_attempts_1' | tbl_name='task_attempts'
type='index' | name='sqlite_autoindex_tasks_1' | tbl_name='tasks'
type='index' | name='sqlite_autoindex_truth_audits_1' | tbl_name='truth_audits'
type='index' | name='sqlite_autoindex_unknowns_1' | tbl_name='unknowns'
type='index' | name='sqlite_autoindex_xp_ledger_1' | tbl_name='xp_ledger'
type='table' | name='agents' | tbl_name='agents'
type='table' | name='audit_log' | tbl_name='audit_log'
type='table' | name='avatar_genomes' | tbl_name='avatar_genomes'
type='table' | name='backups' | tbl_name='backups'
type='table' | name='birth_certificates' | tbl_name='birth_certificates'
type='table' | name='evaluations' | tbl_name='evaluations'
type='table' | name='golden_eval_runs' | tbl_name='golden_eval_runs'
type='table' | name='golden_fixtures' | tbl_name='golden_fixtures'
type='table' | name='origin_sessions' | tbl_name='origin_sessions'
type='table' | name='provider_capability_tests' | tbl_name='provider_capability_tests'
type='table' | name='provider_configs' | tbl_name='provider_configs'
type='table' | name='skill_tombstones' | tbl_name='skill_tombstones'
type='table' | name='skill_usage' | tbl_name='skill_usage'
type='table' | name='skills' | tbl_name='skills'
type='table' | name='sqlite_sequence' | tbl_name='sqlite_sequence'
type='table' | name='system_state' | tbl_name='system_state'
type='table' | name='task_attempts' | tbl_name='task_attempts'
type='table' | name='tasks' | tbl_name='tasks'
type='table' | name='truth_audits' | tbl_name='truth_audits'
type='table' | name='unknowns' | tbl_name='unknowns'
type='table' | name='xp_ledger' | tbl_name='xp_ledger'
type='trigger' | name='prevent_birth_cert_delete' | tbl_name='birth_certificates'
type='trigger' | name='prevent_birth_cert_update' | tbl_name='birth_certificates'
type='trigger' | name='prevent_xp_ledger_delete' | tbl_name='xp_ledger'
type='trigger' | name='prevent_xp_ledger_update' | tbl_name='xp_ledger'
```

**Table count:** 21 user tables (+ `sqlite_sequence` internal).

### 1.2 `PRAGMA table_info` — non-§10.2 tables referenced under `backend/app/`

#### `audit_log`

```
cid=0 | name='id' | type='INTEGER' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='actor' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=2 | name='action' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=3 | name='resource' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=4 | name='details_json' | type='TEXT' | notnull=1 | dflt_value='{}' | pk=0
cid=5 | name='outcome' | type='TEXT' | notnull=1 | dflt_value='success' | pk=0
cid=6 | name='created_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

#### `avatar_genomes`

```
cid=0 | name='id' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='agent_id' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=2 | name='genome_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=3 | name='avatar_prompt' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=4 | name='version' | type='INTEGER' | notnull=1 | dflt_value=1 | pk=0
cid=5 | name='created_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

#### `birth_certificates`

```
cid=0 | name='id' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='agent_id' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=2 | name='name' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=3 | name='species' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=4 | name='born_date' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=5 | name='starting_type' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=6 | name='nature' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=7 | name='starter_moves_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=8 | name='original_form_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=9 | name='locked_visual_traits_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=10 | name='creator_preferences_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=11 | name='first_avatar_prompt' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=12 | name='personality_genome_id' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=13 | name='avatar_genome_id' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=14 | name='created_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

**Triggers on `birth_certificates`:**

```
prevent_birth_cert_delete — BEFORE DELETE — RAISE(ABORT, 'birth certificates are immutable')
prevent_birth_cert_update — BEFORE UPDATE — RAISE(ABORT, 'birth certificates are immutable')
```

#### `golden_eval_runs`

```
cid=0 | name='id' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='status' | type='TEXT' | notnull=1 | dflt_value='running' | pk=0
cid=2 | name='provider_id' | type='TEXT' | notnull=0 | dflt_value=None | pk=0
cid=3 | name='model_name' | type='TEXT' | notnull=1 | dflt_value='' | pk=0
cid=4 | name='reliability_score' | type='REAL' | notnull=1 | dflt_value=0 | pk=0
cid=5 | name='fixtures_passed' | type='INTEGER' | notnull=1 | dflt_value=0 | pk=0
cid=6 | name='fixtures_total' | type='INTEGER' | notnull=1 | dflt_value=0 | pk=0
cid=7 | name='results_json' | type='TEXT' | notnull=1 | dflt_value='[]' | pk=0
cid=8 | name='started_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=9 | name='completed_at' | type='TEXT' | notnull=0 | dflt_value=None | pk=0
```

#### `golden_fixtures`

```
cid=0 | name='id' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='category' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=2 | name='name' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=3 | name='prompt' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=4 | name='reference_output' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=5 | name='expectations_json' | type='TEXT' | notnull=1 | dflt_value='{}' | pk=0
cid=6 | name='active' | type='INTEGER' | notnull=1 | dflt_value=1 | pk=0
cid=7 | name='created_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

#### `origin_sessions`

```
cid=0 | name='id' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='status' | type='TEXT' | notnull=1 | dflt_value='in_progress' | pk=0
cid=2 | name='step_index' | type='INTEGER' | notnull=1 | dflt_value=0 | pk=0
cid=3 | name='selections_json' | type='TEXT' | notnull=1 | dflt_value='{}' | pk=0
cid=4 | name='result_json' | type='TEXT' | notnull=0 | dflt_value=None | pk=0
cid=5 | name='created_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=6 | name='updated_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

#### `system_state`

```
cid=0 | name='key' | type='TEXT' | notnull=0 | dflt_value=None | pk=1
cid=1 | name='value_json' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
cid=2 | name='updated_at' | type='TEXT' | notnull=1 | dflt_value=None | pk=0
```

### 1.3 Kuzu `CALL show_tables()` (fresh init)

**Node tables (21):**

```
Agent, AvatarGenome, AvatarImage, Badge, Domain, Evaluation, EvolutionEvent,
KnowledgeClaim, Model, Provider, ResearchResult, Skill, SkillTombstone,
SkillUsage, SkillVersion, Source, Task, TaskAttempt, TruthAudit, Unknown, XPEvent
```

**Relationship tables (19):**

```
AGENT_COMPLETED_TASK, AGENT_EARNED_BADGE, AGENT_HAS_AVATAR,
AVATAR_GENOME_DERIVED_FROM, AVATAR_IMAGE_GENERATED_FROM,
EVALUATION_SCORED_ATTEMPT, EVOLUTION_TRIGGERED_BY, KNOWLEDGE_SUPPORTED_BY_SOURCE,
MODEL_ASSIGNED_TO_ROLE, PROVIDER_RUNS_MODEL, RESEARCH_CREATED_KNOWLEDGE,
SKILL_HAS_TOMBSTONE, SKILL_USED_IN_TASK, TASK_EARNED_XP, TASK_HAS_ATTEMPT,
TASK_PRODUCED_UNKNOWN, TASK_USED_SKILL, TRUTH_AUDIT_FLAGGED_CLAIM,
UNKNOWN_RESOLVED_BY_RESEARCH
```

**Raw `show_tables()` rows:**

```
[32, 'EVALUATION_SCORED_ATTEMPT', 'REL', 'local(kuzu)', '']
[28, 'TASK_PRODUCED_UNKNOWN', 'REL', 'local(kuzu)', '']
[13, 'SkillTombstone', 'NODE', 'local(kuzu)', '']
[36, 'UNKNOWN_RESOLVED_BY_RESEARCH', 'REL', 'local(kuzu)', '']
[24, 'TASK_HAS_ATTEMPT', 'REL', 'local(kuzu)', '']
[9, 'KnowledgeClaim', 'NODE', 'local(kuzu)', '']
[34, 'TRUTH_AUDIT_FLAGGED_CLAIM', 'REL', 'local(kuzu)', '']
[30, 'TASK_EARNED_XP', 'REL', 'local(kuzu)', '']
[19, 'Provider', 'NODE', 'local(kuzu)', '']
[56, 'AGENT_EARNED_BADGE', 'REL', 'local(kuzu)', '']
[17, 'EvolutionEvent', 'NODE', 'local(kuzu)', '']
[22, 'AGENT_COMPLETED_TASK', 'REL', 'local(kuzu)', '']
[5, 'Evaluation', 'NODE', 'local(kuzu)', '']
[10, 'Source', 'NODE', 'local(kuzu)', '']
[12, 'Skill', 'NODE', 'local(kuzu)', '']
[40, 'SKILL_HAS_TOMBSTONE', 'REL', 'local(kuzu)', '']
[38, 'RESEARCH_CREATED_KNOWLEDGE', 'REL', 'local(kuzu)', '']
[52, 'MODEL_ASSIGNED_TO_ROLE', 'REL', 'local(kuzu)', '']
[48, 'AVATAR_GENOME_DERIVED_FROM', 'REL', 'local(kuzu)', '']
[7, 'Unknown', 'NODE', 'local(kuzu)', '']
[8, 'ResearchResult', 'NODE', 'local(kuzu)', '']
[42, 'SKILL_USED_IN_TASK', 'REL', 'local(kuzu)', '']
[50, 'PROVIDER_RUNS_MODEL', 'REL', 'local(kuzu)', '']
[54, 'AGENT_HAS_AVATAR', 'REL', 'local(kuzu)', '']
[15, 'SkillUsage', 'NODE', 'local(kuzu)', '']
[26, 'TASK_USED_SKILL', 'REL', 'local(kuzu)', '']
[20, 'Model', 'NODE', 'local(kuzu)', '']
[44, 'EVOLUTION_TRIGGERED_BY', 'REL', 'local(kuzu)', '']
[4, 'TaskAttempt', 'NODE', 'local(kuzu)', '']
[46, 'AVATAR_IMAGE_GENERATED_FROM', 'REL', 'local(kuzu)', '']
[3, 'AvatarGenome', 'NODE', 'local(kuzu)', '']
[58, 'KNOWLEDGE_SUPPORTED_BY_SOURCE', 'REL', 'local(kuzu)', '']
[2, 'XPEvent', 'NODE', 'local(kuzu)', '']
[1, 'Task', 'NODE', 'local(kuzu)', '']
[6, 'TruthAudit', 'NODE', 'local(kuzu)', '']
[11, 'Badge', 'NODE', 'local(kuzu)', '']
[18, 'AvatarImage', 'NODE', 'local(kuzu)', '']
[0, 'Agent', 'NODE', 'local(kuzu)', '']
[14, 'SkillVersion', 'NODE', 'local(kuzu)', '']
[16, 'Domain', 'NODE', 'local(kuzu)', '']
```

**`initialize_kuzu` skipped Phase-1 rels:** `[]` (no orphan-edge pull-forwards required).

### 1.4 Repo DDL inventory — `CREATE TABLE IF NOT EXISTS` in `backend/app/schemas/sqlite_ddl.py`

```
53:CREATE TABLE IF NOT EXISTS agents (
69:CREATE TABLE IF NOT EXISTS tasks (
83:CREATE TABLE IF NOT EXISTS xp_ledger (
99:CREATE TABLE IF NOT EXISTS audit_log (
111:CREATE TABLE IF NOT EXISTS provider_configs (
129:CREATE TABLE IF NOT EXISTS provider_capability_tests (
145:CREATE TABLE IF NOT EXISTS system_state (
153:CREATE TABLE IF NOT EXISTS origin_sessions (
165:CREATE TABLE IF NOT EXISTS avatar_genomes (
177:CREATE TABLE IF NOT EXISTS birth_certificates (
212:CREATE TABLE IF NOT EXISTS task_attempts (
230:CREATE TABLE IF NOT EXISTS evaluations (
247:CREATE TABLE IF NOT EXISTS truth_audits (
263:CREATE TABLE IF NOT EXISTS unknowns (
280:CREATE TABLE IF NOT EXISTS skills (
306:CREATE TABLE IF NOT EXISTS skill_usage (
325:CREATE TABLE IF NOT EXISTS skill_tombstones (
336:CREATE TABLE IF NOT EXISTS backups (
360:CREATE TABLE IF NOT EXISTS golden_fixtures (
373:CREATE TABLE IF NOT EXISTS golden_eval_runs (
```

### 1.5 Repo DDL inventory — `CREATE NODE TABLE` / `CREATE REL TABLE` in `backend/app/db/kuzudb.py`

```
41:CREATE NODE TABLE IF NOT EXISTS Agent(
60:CREATE NODE TABLE IF NOT EXISTS Badge(
70:CREATE REL TABLE IF NOT EXISTS AGENT_EARNED_BADGE(
77:CREATE NODE TABLE IF NOT EXISTS Task(
87:CREATE NODE TABLE IF NOT EXISTS XPEvent(
98:CREATE REL TABLE IF NOT EXISTS AGENT_COMPLETED_TASK(
105:CREATE REL TABLE IF NOT EXISTS TASK_EARNED_XP(
112:CREATE NODE TABLE IF NOT EXISTS AvatarGenome(
126:CREATE REL TABLE IF NOT EXISTS AGENT_HAS_AVATAR(
133:CREATE NODE TABLE IF NOT EXISTS TaskAttempt(
144:CREATE NODE TABLE IF NOT EXISTS Evaluation(
155:CREATE NODE TABLE IF NOT EXISTS TruthAudit(
165:CREATE NODE TABLE IF NOT EXISTS Unknown(
177:CREATE REL TABLE IF NOT EXISTS TASK_HAS_ATTEMPT(
184:CREATE REL TABLE IF NOT EXISTS EVALUATION_SCORED_ATTEMPT(
191:CREATE REL TABLE IF NOT EXISTS TASK_PRODUCED_UNKNOWN(
198:CREATE NODE TABLE IF NOT EXISTS ResearchResult(
212:CREATE NODE TABLE IF NOT EXISTS KnowledgeClaim(
223:CREATE NODE TABLE IF NOT EXISTS Source(
235:CREATE NODE TABLE IF NOT EXISTS Skill(
262:CREATE NODE TABLE IF NOT EXISTS SkillTombstone(
274:CREATE NODE TABLE IF NOT EXISTS SkillVersion(
286:CREATE NODE TABLE IF NOT EXISTS SkillUsage(
299:CREATE NODE TABLE IF NOT EXISTS Domain(
309:CREATE NODE TABLE IF NOT EXISTS EvolutionEvent(
321:CREATE NODE TABLE IF NOT EXISTS AvatarImage(
333:CREATE NODE TABLE IF NOT EXISTS Provider(
345:CREATE NODE TABLE IF NOT EXISTS Model(
357:CREATE REL TABLE IF NOT EXISTS UNKNOWN_RESOLVED_BY_RESEARCH(
364:CREATE REL TABLE IF NOT EXISTS RESEARCH_CREATED_KNOWLEDGE(
371:CREATE REL TABLE IF NOT EXISTS KNOWLEDGE_SUPPORTED_BY_SOURCE(
378:CREATE REL TABLE IF NOT EXISTS TASK_USED_SKILL(
385:CREATE REL TABLE IF NOT EXISTS SKILL_HAS_TOMBSTONE(
392:CREATE REL TABLE IF NOT EXISTS TRUTH_AUDIT_FLAGGED_CLAIM(
399:CREATE REL TABLE IF NOT EXISTS SKILL_USED_IN_TASK(
406:CREATE REL TABLE IF NOT EXISTS EVOLUTION_TRIGGERED_BY(
413:CREATE REL TABLE IF NOT EXISTS AVATAR_IMAGE_GENERATED_FROM(
420:CREATE REL TABLE IF NOT EXISTS AVATAR_GENOME_DERIVED_FROM(
427:CREATE REL TABLE IF NOT EXISTS PROVIDER_RUNS_MODEL(
434:CREATE REL TABLE IF NOT EXISTS MODEL_ASSIGNED_TO_ROLE(
```

### 1.6 Consumer grep — `backend/app/services/` for `birth_certificate`, `avatar_genome`, `avatar_image`

```
backend/app/services/avatar_prompt.py:6:from app.services.avatar_genome_hash import hash_avatar_genome
backend/app/services/avatar_prompt.py:8:__all__ = ["build_avatar_prompt", "hash_avatar_genome"]
backend/app/services/avatar_genome_hash.py:43:def canonical_avatar_genome_dict(genome: AvatarGenome) -> dict[str, Any]:
backend/app/services/avatar_genome_hash.py:48:def hash_avatar_genome(genome: AvatarGenome) -> str:
backend/app/services/origin_service.py:28:from app.services.birth_certificate_service import BirthCertificateService
backend/app/services/origin_service.py:344:        avatar = build_avatar_genome(selections)
backend/app/services/origin_service.py:348:        avatar_genome_id = str(uuid.uuid4())
backend/app/services/origin_service.py:358:                evolution_stage, current_avatar_genome_id, personality_genome_json,
backend/app/services/origin_service.py:366:                avatar_genome_id,
backend/app/services/origin_service.py:374:            INSERT INTO avatar_genomes (
backend/app/services/origin_service.py:379:                avatar_genome_id,
backend/app/services/origin_service.py:417:            avatar_genome_id=avatar_genome_id,
backend/app/services/origin_service.py:423:            avatar_genome_id=avatar_genome_id,
backend/app/services/origin_service.py:432:            birth_certificate_id=cert.id,
backend/app/services/origin_service.py:434:            avatar_genome_id=avatar_genome_id,
backend/app/services/origin_service.py:444:        avatar_genome_id: str,
backend/app/services/origin_service.py:463:                "id": avatar_genome_id,
backend/app/services/origin_service.py:478:            {"agent_id": agent_id, "genome_id": avatar_genome_id, "ts": created_at},
backend/app/services/origin_service.py:518:def build_avatar_genome(selections: dict[str, str]) -> AvatarGenome:
backend/app/services/birth_certificate_service.py:39:            avatar_genome_id=fields["avatar_genome_id"],
backend/app/services/birth_certificate_service.py:44:            INSERT INTO birth_certificates (
backend/app/services/birth_certificate_service.py:48:                personality_genome_id, avatar_genome_id, created_at
backend/app/services/birth_certificate_service.py:65:                record.avatar_genome_id,
backend/app/services/birth_certificate_service.py:74:            "SELECT * FROM birth_certificates WHERE id = ?", (cert_id,)
backend/app/services/birth_certificate_service.py:102:            avatar_genome_id=row["avatar_genome_id"],
```

**`avatar_image`:** zero matches under `backend/app/services/`.

**Additional consumers outside `services/` (for mapping):**

| Concept | Path | SQL / graph |
|---------|------|-------------|
| `birth_certificate` | `app/api/agent.py` | `SELECT * FROM birth_certificates WHERE agent_id = ?` |
| `avatar_genome` | `app/api/agent.py` | `SELECT genome_json FROM avatar_genomes WHERE id = ?` |
| `avatar_image` | _(none)_ | — |

---

## Step 2 — Gap classification

### 2.1 SQLite tables

| Table | §10.2? | Classification | Consumers | Phase-1 avatar/birth/origin required? |
|-------|--------|----------------|-----------|--------------------------------------|
| `agents` | yes | **implemented** (D-031–D-033) | many | yes |
| `tasks` | yes | **implemented** | many | no |
| `task_attempts` | yes | **implemented** | agent_loop, xp, agent API | no |
| `evaluations` | yes | **implemented** | agent_loop | no |
| `truth_audits` | yes | **implemented** | agent_loop, xp | no |
| `xp_ledger` | yes | **implemented** (+ triggers) | agent_loop, research, audit | no |
| `unknowns` | yes | **implemented** | agent_loop, research | no |
| `skills` | yes | **implemented** | skill_lifecycle, agent_loop | no |
| `skill_usage` | yes | **implemented** | kuzudb sync | no |
| `skill_tombstones` | yes | **implemented** | kuzudb sync | no |
| `provider_configs` | yes | **implemented** | provider_service | no |
| `provider_capability_tests` | yes | **implemented** | provider_service | no |
| `backups` | yes | **implemented** | DDL/registry only | no |
| `audit_log` | no | **implemented** | `audit/logger.py`, `api/audit_ledger.py` | no |
| `system_state` | no | **implemented** | golden_eval, search_service | no |
| `origin_sessions` | no | **implemented** | `origin_service.py` | **yes** (wizard state) |
| `avatar_genomes` | no | **implemented** | `origin_service.py`, `api/agent.py` | **yes** |
| `birth_certificates` | no | **implemented** (+ immutability triggers) | `birth_certificate_service.py`, `origin_service.py`, `api/agent.py` | **yes** |
| `golden_fixtures` | no | **implemented** | `golden_eval_service.py` | no |
| `golden_eval_runs` | no | **implemented** | `golden_eval_service.py` | no |
| `personality_genomes` | no | **not referenced in SQL** | personality stored in `agents.personality_genome_json`; `personality_genome_id` is synthetic (`{agent_id}:personality`) | no separate table required |
| `avatar_images` | no | **not referenced in code** | no service/API SQL | **no** — no diagnostic proof of Phase-1 SQLite need |

**`referenced-in-code-but-missing` (SQLite):** **none**.

### 2.2 Kuzu nodes

| Node | Classification | Phase-1 code writes? | Notes |
|------|----------------|---------------------|-------|
| `Agent` | **implemented** | yes (`origin_service`, `agent_loop`, `research`) | |
| `AvatarGenome` | **implemented** | yes (`origin_service`) | |
| `AvatarImage` | **implemented** (DDL) | **no** | Deferred: no Phase-1 image render pipeline |
| `Task`, `TaskAttempt`, `Evaluation`, `TruthAudit`, `Unknown`, `XPEvent` | **implemented** | yes (`agent_loop`) | |
| `Skill`, `SkillTombstone` | **implemented** | yes (`kuzudb` sync) | |
| `ResearchResult`, `KnowledgeClaim`, `Source` | **implemented** | yes (`research_service`) | Phase-2 research graph; DDL present for pipeline |
| `Provider`, `Model` | **implemented** | no service writes yet | DDL only |
| `SkillVersion`, `SkillUsage`, `Domain`, `EvolutionEvent`, `Badge` | **implemented** | partial / none | DDL present; limited Phase-1 writers |

**`referenced-in-code-but-missing` (Kuzu nodes):** **none** (`skipped_phase1_rels: []`).

### 2.3 Kuzu relationships

| Relationship | Classification | Phase-1 writer | Orphan-edge policy |
|--------------|----------------|----------------|-------------------|
| 16 × `KUZU_PHASE_1_REL_TABLES` | **implemented** (D-031–D-033) | various | endpoints present |
| `AGENT_HAS_AVATAR` | **implemented** (extra rel) | `origin_service` | Agent + AvatarGenome exist |
| `AGENT_EARNED_BADGE` | **implemented** (extra rel) | read in `xp_service` | Agent + Badge exist |
| `KNOWLEDGE_SUPPORTED_BY_SOURCE` | **implemented** (extra rel) | `research_service` | endpoints exist |
| `AVATAR_GENOME_DERIVED_FROM` | **implemented** (Phase-1 rel) | **no writer** | AvatarGenome + Agent exist — **service alignment gap**, not DDL |
| `AVATAR_IMAGE_GENERATED_FROM` | **implemented** (Phase-1 rel) | **no writer** | AvatarImage + AvatarGenome exist — **deferred** until image pipeline |

**Orphan-edge pull-forwards required:** **none**.

### 2.4 Explicitly deferred to Phase 2+

| Item | Justification |
|------|---------------|
| `avatar_images` SQLite table | Zero SQL references under `backend/app/`; no Phase-1 service consumer |
| `AvatarImage` Kuzu node population | DDL exists; no Phase-1 service creates nodes |
| `AVATAR_IMAGE_GENERATED_FROM` edge writes | Depends on image generation pipeline (Phase 2+) |
| `personality_genomes` dedicated SQLite table | Personality embedded in `agents.personality_genome_json` by current design |
| Full `Provider`/`Model` graph sync | No Phase-1 service writes; provider data in SQLite only |
| `Permission`, full codebase graph, `Conflict` nodes | Not referenced by Phase-1 code paths |

### 2.5 Service alignment gaps (D-038b scope — not DDL)

| Gap | Evidence | Classification |
|-----|----------|----------------|
| `origin_service` uses `AGENT_HAS_AVATAR` but not canonical `AVATAR_GENOME_DERIVED_FROM` | `origin_service.py:476` vs `kuzudb.py` Phase-1 rel list | alignment — both rels exist in DDL |
| No `BirthCertificate` Kuzu node / edge | birth data SQLite-only + API models | by design unless brief requires graph mirror |
| `golden_fixtures` / `golden_eval_runs` absent from `registry.py` `SQLITE_SCHEMAS` | DDL + services exist | registry catalog gap only |

### 2.6 Scope cap

**Net-new SQLite tables proposed:** 0  
**Net-new Kuzu node types proposed:** 0  
**Total:** 0 ≤ 6 — **extended specs may proceed** (see `PHASE_1_EXTENDED_TABLE_SPECS.md`).

---

## D-031–D-033 exclusion statement

This directive did **not** re-implement, alter, or re-specify:

- The 13 §10.2 SQLite tables in `SECTION_10_2_TABLE_SPECS`
- `xp_ledger` append-only triggers
- The 16 Phase-1 Kuzu relationship tables in `KUZU_PHASE_1_REL_TABLES`

No edits were made to `backend/app/schemas/sqlite_ddl.py`, `backend/app/db/kuzudb.py`, or any file under `backend/app/services/`.

---

## Recommended D-038b follow-up (out of scope here)

1. Align `origin_service` Kuzu writes with canonical `AVATAR_GENOME_DERIVED_FROM` (or document `AGENT_HAS_AVATAR` as intentional duplicate semantics).
2. Add `golden_fixtures` / `golden_eval_runs` to `registry.py` if catalog parity is desired.
3. Regression tests for non-§10.2 `birth_certificates` immutability triggers (triggers exist; dedicated test optional).
