# §10.2 SQLite Consumer Audit (D-035 / D-036)

**Audit date:** 2026-07-08
**Canonical column dictionary:** `backend/app/schemas/sqlite_ddl.py` → `SECTION_10_2_TABLE_SPECS`
**Project directives:** D-035 (initial audit), D-036 (coverage closure), D-037 (core-table manifest enforcement)
**Agent directive:** D-20260708-1200-core-manifest

## Scan / enforcement method

1. **Scan roots:** `backend/app/`, `backend/tests/` (all `*.py`, exclude `app/schemas/sqlite_ddl.py`).
2. **AST extraction:** `tests/sqlite_consumer_audit_helpers.py` walks string literals, detects project-table SQL (`FROM`/`INTO`/`UPDATE`/`JOIN`/`DELETE FROM`).
3. **Auto-discovery:** `discover_raw_sql_consumers()` → every file with project-table DML/SELECT.
4. **Must-include override (D-036):** always unioned into the enforced inventory:
   - `app/api/audit_ledger.py`
   - `app/api/golden.py`
   - `app/db/kuzudb.py`
   - `tests/test_agent_summary.py`
5. **Core-table manifest (D-037):** `CORE_TABLE_SERVICE_MANIFEST` in `sqlite_consumer_audit_helpers.py` — minimum verified raw-SQL consumers per core table (`agents`, `tasks`, `skills`, `provider_configs`). Schema-change scope must follow `SCHEMA_CHANGE_SCOPE.md`.
6. **Enforced inventory:** `enforced_consumer_inventory() = discover ∪ MUST_INCLUDE`.
7. **Column validation:** alias-aware refs checked against `SECTION_10_2_TABLE_SPECS` + `SQLITE_LIVE_COLUMN_EXTENSIONS`.
8. **Artifact gate:** `test_enforced_inventory_is_documented_in_audit_artifact` fails if a new discovered consumer is absent from this document.

Regression:
```bash
cd backend && .venv/bin/python -m pytest tests/test_sqlite_consumer_column_audit.py -q
```

## Enforced consumer inventory

**Discovered (AST):** 51 files  
**Must-include union:** 4 files  
**Enforced total:** 56 files  
**Scan roots file count:** 74 `*.py` (excluding canonical DDL)

> D-094 update: added `app/services/remediation_learning_trace_service.py` and
> `tests/test_remediation_learning_effectiveness.py` (read-only learning trace).

> D-095 update: added `app/services/failure_lesson_service.py`,
> `app/services/failure_lesson_retrieval_service.py`, and `tests/test_failure_lessons.py`
> (canonical failure-lesson persistence, retrieval provenance, and proofs).

> D-096 update: added `app/services/main_agent_prompt_contract_audit_service.py`,
> `app/services/remediation_behavior_metrics_service.py`, and
> `tests/test_adaptive_golden_eval_remediation.py` (adaptive remediation contract audit,
> behavior metrics, wave campaign proofs).

> D-097 update: added `app/services/routerbot_capability_comparison_service.py` and
> `tests/test_routerbot_capability_comparison.py` (RouterBot shadow frontier comparison,
> remediation-only authorization, LM Studio fail-safe proofs).
> D-098 update: added `app/services/contract_enforcement_comparison_service.py`
> (provider-native contract enforcement paired comparison).
> D-099 update: added `app/services/transport_adaptation_comparison_service.py`
> (three-arm exact transport adaptation comparison + authorization).
> D-100 update: added `app/services/semantic_framing_comparison_service.py`
> (three-arm semantic task framing comparison + authorization).
> D-101 update: added `app/services/semantic_answer_representation_comparison_service.py`
> and `tests/test_semantic_answer_representation.py` (typed semantic answer representation
> two-arm comparison + authorization).
> D-102 update: added `app/services/semantic_micro_operation_service.py`
> and `tests/test_semantic_micro_operations.py` (independently evaluated semantic
> micro-operation two-arm comparison + authorization).
> D-103 update: added `app/services/answerability_generation_comparison_service.py`
> and `tests/test_answerability_generation.py` (three-arm answerability-generation
> isolation comparison + authorization).
> D-104 update: added `tests/test_evaluator_calibration.py` (evaluator calibration
> concordance audit, frozen corpus replay, and authorization proofs).
> D-105 update: added `app/services/evaluator_candidate_selection_service.py` and
> `tests/test_evaluator_candidate_selection.py` (evaluator candidate screening,
> holdout confirmation, and pair authorization).
> D-106 update: added `app/services/authorized_evaluation_replay_service.py` and
> `tests/test_authorized_evaluation_replay.py` (authorized D-103 semantic evaluation
> replay with calibrated evaluator pair + authorization claim consumption).
> D-107 update: added `app/services/evaluator_transfer_audit_service.py`,
> `app/evaluator_transfer/pece_fixtures.py`, and `tests/test_evaluator_transfer_audit.py`
> (holdout/transfer falsification audit; append-only replay integrity; no replacement auth).
> D-109 update: added `tests/test_task_evaluator_reselection.py` (Task Evaluator
> reselection screen/challenge/pair-holdout acceptance proofs; no global promotion).
> D-110 update: added `app/services/hybrid_task_evaluator_service.py` (hybrid
> deterministic+semantic TE selection; hybrid_task_evaluator_* / hybrid_evaluator_pair_holdouts tables).
> D-110 wire update: added `tests/test_hybrid_task_evaluator.py`, hybrid API routes,
> CLI `scripts/run_hybrid_task_evaluator_selection.py`, and Provider Lab panel.
> D-111 update: added `app/services/task_obligation_adjudication_service.py` (task-obligation
> compiler + atomic semantic adjudication; task_obligation_evaluator_* / task_obligation_pair_holdouts).
> D-111 wire: `tests/test_task_obligation_adjudication.py`, API routes, CLI `scripts/run_task_obligation_evaluator_selection.py`, Provider Lab panel.
> D-112 update: added `app/services/task_verification_service.py` (evidence-producing task
> verification; task_verification_* tables) and `tests/test_task_verification.py`
> (plan/adapter/evidence/aggregation/benchmark mutation-safety proofs).
> D-113 update: added `app/services/task_outcome_shadow_governance_service.py` (shadow
> task-outcome governance; task_outcome_shadow_* tables),
> `app/task_outcome_shadow_governance/legacy.py` (legacy verdict/truth normalization),
> and `tests/test_task_outcome_shadow_governance.py` (shadow concordance/idempotency/
> mutation-safety proofs).
> D-114 update: added `app/services/verification_governance_readiness_service.py`
> (category-scoped verification governance readiness; verification_governance_* tables),
> `app/verification_governance_readiness/` (profiles/assignment/cohort/metrics/policy),
> and `tests/test_verification_governance_readiness.py` (profile/policy/mutation-safety proofs).
> D-115 update: added `app/services/exact_response_authority_trial_service.py`
> (isolated exact-response authority trial; exact_response_authority_* tables),
> `app/exact_response_authority_trial/` (eligibility/contract/evaluator/provenance/policy),
> and `tests/test_exact_response_authority_trial.py` (trial/eligibility/mutation-safety proofs).
> D-116 update: added `app/services/exact_response_authority_canary_service.py`
> (ordinary-pipeline exact-response authority canary; exact_response_authority_canary_* tables),
> `app/exact_response_authority_canary/` (cohort/eligibility/policy/kill-switch/quarantine),
> and `tests/test_exact_response_authority_canary.py` (canary/auth/mutation-safety proofs).
> D-117 update: added `app/services/exact_response_limited_production_service.py`
> (limited exact-response production authority; exact_response_production_* tables),
> `app/exact_response_limited_production/` (eligibility/policy/kill-switch/quarantine/cohort),
> and `tests/test_exact_response_limited_production.py` (deployment/activation/mutation-safety proofs).
> D-118W3 update: added `app/api/diagnostics.py`, `app/api/permissions.py`,
> `app/services/backup_restore_service.py`, and `tests/test_backup_restore.py`
> (release diagnostics, permissions state, backup/restore roundtrip consumers).

### Must-include (previously omitted)

| Path | Role | §10.2 tables referenced |
|------|------|-------------------------|
| `app/api/audit_ledger.py` | SELECT from xp_ledger (merged ledger API) | `xp_ledger` |
| `app/api/golden.py` | Route delegate — no inline SQL; GoldenEvalService owns fixtures/system_state | _(delegate / non-§10.2 only)_ |
| `app/db/kuzudb.py` | SQLite dual-write for skills / skill_usage / skill_tombstones (+ tasks lookup) | `skill_tombstones`, `skill_usage`, `skills`, `tasks` |
| `tests/test_agent_summary.py` | Seeds/queries agents, tasks, attempts, evaluations, truth_audits, xp_ledger, skills | `agents`, `evaluations`, `skills`, `task_attempts`, `tasks`, `truth_audits`, `xp_ledger` |

### Full enforced inventory

- `app/api/agent.py`
- `app/api/audit_ledger.py` **(must-include)**
- `app/api/diagnostics.py` — D-118 redacted diagnostic bundle
- `app/api/golden.py` **(must-include)** — SQL via `golden_eval_service.py` (non-§10.2 fixtures)
- `app/api/moves.py`
- `app/api/permissions.py` — D-118 permissions effective-state API
- `app/audit/logger.py`
- `app/db/kuzudb.py` **(must-include)**
- `app/services/agent_loop_service.py`
- `app/services/backup_restore_service.py` — D-118 backup/restore with checksums
- `app/services/birth_certificate_service.py`
- `app/services/golden_eval_service.py`
- `app/services/golden_eval_execution_service.py` — D-091 governed Golden Eval execution + PECE linkage
- `app/services/golden_eval_competency_gap_service.py` — D-093 competency gap derivation/resolution
- `app/services/golden_eval_remediation_task_service.py` — D-093 taxonomy task generation + overlap rejection
- `app/services/golden_eval_remediation_campaign_service.py` — D-093/D-096 remediation campaign orchestration (adaptive waves)
- `app/services/main_agent_prompt_contract_audit_service.py` — D-096 read-only prompt/response contract audit (tasks, attempts, remediation tasks, PECE)
- `app/services/remediation_behavior_metrics_service.py` — D-096 raw-output behavior metrics (task_attempts, evaluations, truth_audits, PECE)
- `app/services/remediation_learning_trace_service.py` — D-094 read-only learning-effectiveness trace (campaign tasks, tasks, task_attempts, evaluations, truth_audits, PECE, skill_usage, unknowns, skills, audit_log)
- `app/services/routerbot_capability_comparison_service.py` — D-097 RouterBot shadow comparison + remediation authorization (routerbot_* tables, PECE, agents, skills)
- `app/services/contract_enforcement_comparison_service.py` — D-098 contract enforcement paired comparison + authorization (contract_enforcement_* tables, PECE, agents)
- `app/services/transport_adaptation_comparison_service.py` — D-099 transport adaptation three-arm comparison + authorization (transport_adaptation_* tables, main_agent_transport_adaptations, PECE, agents)
- `app/services/semantic_framing_comparison_service.py` — D-100 semantic framing three-arm comparison + authorization (semantic_framing_* tables, PECE, agents)
- `app/services/semantic_answer_representation_comparison_service.py` — D-101 typed semantic answer representation two-arm comparison + authorization (semantic_answer_representation_* tables, PECE, agents)
- `app/services/semantic_micro_operation_service.py` — D-102 semantic micro-operation two-arm comparison + stage runs/evaluations + authorization (semantic_micro_operation_* tables, PECE, agents)
- `app/services/answerability_generation_comparison_service.py` — D-103 three-arm answerability-generation isolation comparison + oracle/decisions/concordance + authorization (answerability_generation_* tables, PECE, agents)
- `app/services/failure_lesson_service.py` — D-095 canonical failure-lesson persistence (failure_lessons, failure_lesson_evidence, tasks, evaluations, truth_audits, PECE, remediation tasks)
- `app/services/failure_lesson_retrieval_service.py` — D-095 bounded lesson retrieval + retrieval_events provenance
- `app/services/origin_service.py`
- `app/services/provider_service.py`
- `app/services/research_service.py`
- `app/services/search_service.py`
- `app/services/skill_lifecycle_service.py`
- `app/services/skill_usage_service.py`
- `app/services/duplicate_skill_auditor_service.py`
- `app/services/evolution_readiness_service.py`
- `app/services/evolution_brain_health_gate_service.py`
- `app/services/evolution_golden_eval_gate_service.py` — D-085/D-087 Golden Eval gate with PECE confidence validation
- `app/services/evolution_evaluation_confidence_gate_service.py` — read-only PECE trust validation (D-087/D-088)
- `app/services/evolution_task_performance_confidence_service.py` — D-088 task-performance PECE trust projection
- `app/services/evolution_truth_audit_confidence_service.py` — D-088 truth-audit PECE trust projection
- `app/services/evolution_domain_badge_evidence_service.py` — D-092 read-only domain-badge evidence projection (`domain_badge_awards`, `domain_badge_definitions`, golden_eval_runs, tasks/evaluations)
- `app/services/provider_evaluator_confidence_evidence_service.py`
- `app/services/evolution_signal_integration_audit_service.py`
- `app/services/living_state_service.py`
- `app/services/brain_health_service.py`
- `app/services/brain_repair_proposal_service.py`
- `app/services/brain_repair_execution_service.py`
- `app/services/brain_deduper_proposal_service.py`
- `app/services/brain_dedupe_execution_service.py`
- `app/services/dedupe_link_influence_readiness_service.py`
- `app/services/skill_archive_proposal_service.py`
- `app/services/skill_archive_execution_service.py`
- `app/services/skill_archive_outcome_review_service.py`
- `app/services/evolution_governance_service.py`
- `app/services/avatar_evolution_service.py`
- `app/services/avatar_image_regeneration_service.py`
- `app/services/librarian_decision_service.py`
- `app/services/probation_move_trial_service.py`
- `app/services/move_mastery_readiness_service.py`
- `app/services/move_mastery_governance_service.py`
- `app/services/probation_review_service.py`
- `app/services/post_battle_learning_service.py`
- `app/services/skillsmith_governance_service.py`
- `app/services/skillsmith_proposal_service.py`
- `app/services/xp_service.py`
- `tests/schema_foundation_helpers.py`
- `tests/test_agent_loop_evaluator_contract.py`
- `tests/test_agent_summary.py` **(must-include)**
- `tests/test_backup_restore.py` — D-118 backup/restore roundtrip proofs
- `tests/test_foundation.py`
- `tests/test_golden_eval.py`
- `tests/test_golden_eval_execution.py` — D-091 governed execution governance/idempotency/PECE proofs
- `tests/test_golden_eval_remediation.py` — D-093 remediation campaign acceptance proofs
- `tests/test_adaptive_golden_eval_remediation.py` — D-096 adaptive remediation contract/metrics/wave proofs
- `tests/test_routerbot_capability_comparison.py` — D-097 RouterBot frontier comparison + fail-safe proofs
- `tests/test_semantic_framing.py` — D-100 semantic framing comparison acceptance proofs
- `tests/test_semantic_answer_representation.py` — D-101 typed semantic answer representation acceptance proofs
- `tests/test_semantic_micro_operations.py` — D-102 semantic micro-operation acceptance proofs
- `tests/test_answerability_generation.py` — D-103 answerability-generation isolation acceptance proofs
- `tests/test_evaluator_calibration.py` — D-104 evaluator calibration concordance and policy proofs
- `app/services/evaluator_candidate_selection_service.py` — D-105 evaluator candidate screening/holdout/pair authorization
- `app/services/authorized_evaluation_replay_service.py` — D-106 authorized D-103 evaluation replay + authorization claims
- `app/services/evaluator_transfer_audit_service.py` — D-107 evaluator transfer validity / holdout representativeness audit
- `app/evaluator_transfer/pece_fixtures.py` — D-107 PECE schema-validation trust fixture helpers
- `tests/test_evaluator_candidate_selection.py` — D-105 evaluator candidate selection acceptance proofs
- `tests/test_authorized_evaluation_replay.py` — D-106 authorized evaluation replay acceptance proofs
- `tests/test_evaluator_transfer_audit.py` — D-107 transfer audit acceptance proofs
- `tests/test_task_evaluator_reselection.py` — D-109 Task Evaluator reselection acceptance proofs
- `app/services/hybrid_task_evaluator_service.py` — D-110 hybrid TE selection orchestrator
- `app/services/task_obligation_adjudication_service.py` — D-111 task-obligation atomic TE selection
- `app/services/task_verification_service.py` — D-112 evidence-producing task verification orchestrator
- `tests/test_task_verification.py` — D-112 plan/adapter/evidence/aggregation/benchmark proofs
- `app/services/task_outcome_shadow_governance_service.py` — D-113 shadow task-outcome governance orchestrator
- `app/task_outcome_shadow_governance/legacy.py` — D-113 legacy verdict/truth normalization helpers
- `tests/test_task_outcome_shadow_governance.py` — D-113 shadow concordance/idempotency/mutation-safety proofs
- `app/services/exact_response_authority_trial_service.py` — D-115 isolated exact-response authority trial
- `tests/test_exact_response_authority_trial.py` — D-115 trial/eligibility/mutation-safety proofs
- `app/services/exact_response_authority_canary_service.py` — D-116 ordinary-pipeline exact-response authority canary
- `tests/test_exact_response_authority_canary.py` — D-116 canary/auth/mutation-safety proofs
- `app/services/exact_response_limited_production_service.py` — D-117 limited exact-response production authority
- `tests/test_exact_response_limited_production.py` — D-117 deployment/activation/mutation-safety proofs
- `tests/test_remediation_learning_effectiveness.py` — D-094 deterministic learning-trace reconstruction/diagnosis proofs
- `tests/test_failure_lessons.py` — D-095 failure-lesson pipeline acceptance proofs
- `tests/evolution_pece_helpers.py` — shared PECE test helpers used by confidence/gate suites
- `tests/test_move_lifecycle_proposal.py`
- `tests/test_move_lifecycle_operator.py`
- `tests/test_move_readiness.py`
- `tests/test_move_mastery_readiness.py`
- `tests/test_move_mastery_governance.py`
- `tests/test_mastery_xp.py`
- `tests/test_probation_review.py`
- `tests/test_post_battle_learning.py`
- `tests/test_post_battle_evolution.py`
- `tests/test_autonomous_move_selector.py`
- `tests/test_evolution_readiness.py`
- `tests/test_evolution_brain_health_gate.py`
- `tests/test_evolution_golden_eval_gate.py`
- `tests/test_evolution_domain_badge_evidence.py`
- `tests/test_evolution_evaluation_confidence_gate.py`
- `tests/test_evolution_task_truth_confidence.py`
- `tests/test_provider_evaluator_confidence_evidence.py`
- `tests/test_evolution_signal_integration_audit.py`
- `tests/test_living_state.py`
- `tests/test_brain_health.py`
- `tests/test_brain_repair_proposals.py`
- `tests/test_brain_repair_execution.py`
- `tests/test_brain_dedupe_proposals.py`
- `tests/test_brain_dedupe_execution.py`
- `tests/test_dedupe_link_influence_readiness.py`
- `tests/test_dedupe_link_influence.py`
- `tests/test_skill_archive_proposals.py`
- `tests/test_skill_archive_execution.py`
- `tests/test_skill_archive_outcome_review.py`
- `tests/test_evolution_governance.py`
- `tests/test_avatar_evolution_genome.py`
- `tests/test_avatar_evolution_image.py`
- `tests/test_origin.py`
- `tests/test_research.py`
- `tests/test_research_evaluator_structured_output.py`
- `tests/test_schema_completeness.py`
- `tests/test_skill_lifecycle_service.py`
- `tests/test_skill_usage_telemetry.py`
- `tests/test_skillsmith_proposal.py`
- `tests/test_skillsmith_governance.py`
- `tests/test_skills_tombstones_schema.py`
- `tests/test_sqlite_consumer_column_audit.py`
- `tests/test_task_pipeline_determinism.py` — D-089 isolation/idempotency regression
- `tests/test_tasks.py`
- `tests/test_xp_ledger_triggers.py`
- `tests/test_xp_service.py`

## Mismatch summary

**Total `(table, column)` refs extracted:** 505  
**Mismatches against spec + live extensions:** 0  

**Fixes applied (D-036):** none — expanded coverage confirmed zero residual drift.

## Core table service consumers

Minimum verified raw-SQL consumers (`CORE_TABLE_SERVICE_MANIFEST` in `tests/sqlite_consumer_audit_helpers.py`). Column mismatches for these files: **0**.

### `agents`

- **Spec:** 11 spec columns
- **Manifest files:** 5

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/api/agent.py` | id |
| `app/services/agent_loop_service.py` | current_level_xp, level, total_xp, updated_at |
| `app/services/research_service.py` | current_level_xp, level, total_xp, updated_at |
| `app/services/xp_service.py` | current_level_xp, evolution_stage, level, total_xp, updated_at |
| `tests/test_agent_summary.py` | created_at, current_level_xp, evolution_stage, level, total_xp |

### `tasks`

- **Spec:** 9 spec columns
- **Manifest files:** 1

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/agent_loop_service.py` | completed_at, difficulty, domain, high_risk_domain, id, started_at, status, task_type, user_prompt |

### `skills`

- **Spec:** 21 spec columns
- **Manifest files:** 1

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/skill_lifecycle_service.py` | id, status |

### `provider_configs`

- **Spec:** 10 spec columns; live extensions: provider_role, timeout_seconds, max_retries
- **Manifest files:** 1

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/provider_service.py` | api_key_secret_ref, base_url, created_at, default_model, id, is_active, max_retries, provider_role, provider_type, structured_output_mode, timeout_seconds, updated_at |

## Per-§10.2-table consumer map

Each table lists every consuming file, referenced columns (when extractable), file count, and mismatch count.
Core risk tables (`agents`, `tasks`, `skills`, `provider_configs`) are tagged **CORE**.

### `agents` **CORE**

- **Spec columns (11):** `id`, `name`, `species_name`, `level`, `total_xp`, `current_level_xp`, `evolution_stage`, `current_avatar_genome_id`, `personality_genome_json`, `created_at`, `updated_at`
- **Consumer files:** 19
- **Extracted column-ref hits:** 72
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/api/agent.py` | `id` |
| `app/api/moves.py` | `level` |
| `app/services/agent_loop_service.py` | `current_level_xp`, `level`, `total_xp`, `updated_at` |
| `app/services/origin_service.py` | `created_at`, `current_avatar_genome_id`, `current_level_xp`, `evolution_stage`, `id`, `level`, `personality_genome_json`, `species_name`, `total_xp`, `updated_at` |
| `app/services/research_service.py` | `current_level_xp`, `level`, `total_xp`, `updated_at` |
| `app/services/xp_service.py` | `current_level_xp`, `evolution_stage`, `level`, `total_xp`, `updated_at` |
| `app/services/evolution_readiness_service.py` | `created_at`, `evolution_stage`, `id`, `level`, `total_xp` |
| `app/services/living_state_service.py` | `created_at`, `current_avatar_genome_id`, `current_level_xp`, `evolution_stage`, `id`, `level`, `name`, `species_name`, `total_xp` |
| `app/services/evolution_governance_service.py` | `evolution_stage`, `id`, `updated_at` |
| `app/services/avatar_evolution_service.py` | `current_avatar_genome_id`, `evolution_stage`, `id`, `updated_at` |
| `app/services/avatar_image_regeneration_service.py` | `current_avatar_genome_id`, `id` |
| `tests/schema_foundation_helpers.py` | `created_at`, `id`, `updated_at` |
| `tests/test_agent_summary.py` ★ | `created_at`, `current_level_xp`, `evolution_stage`, `level`, `total_xp` |
| `tests/test_foundation.py` | `created_at`, `id`, `updated_at` |
| `tests/test_origin.py` | `*` / COUNT / existence only |
| `tests/test_research.py` | `total_xp` |
| `tests/test_skill_lifecycle_service.py` | `created_at`, `id`, `updated_at` |
| `tests/test_skills_tombstones_schema.py` | `created_at`, `id`, `updated_at` |
| `tests/test_sqlite_consumer_column_audit.py` | `id` |
| `tests/test_tasks.py` | `created_at`, `id`, `updated_at` |
| `tests/test_post_battle_learning.py` | `current_avatar_genome_id`, `evolution_stage` |
| `tests/test_mastery_xp.py` | `current_avatar_genome_id`, `current_level_xp`, `evolution_stage`, `level`, `total_xp` |
| `tests/test_evolution_readiness.py` | `current_avatar_genome_id`, `evolution_stage`, `id`, `level`, `total_xp` |
| `tests/test_living_state.py` | `current_avatar_genome_id`, `evolution_stage`, `id`, `level`, `status`, `total_xp` |
| `tests/test_evolution_governance.py` | `current_avatar_genome_id`, `evolution_stage`, `id`, `total_xp` |
| `tests/test_avatar_evolution_genome.py` | `current_avatar_genome_id`, `id` |
| `tests/test_avatar_evolution_image.py` | `current_avatar_genome_id`, `id` |
| `tests/test_xp_service.py` | `created_at`, `current_level_xp`, `evolution_stage`, `level`, `total_xp` |

### `tasks` **CORE**

- **Spec columns (9):** `id`, `user_prompt`, `task_type`, `difficulty`, `domain`, `started_at`, `completed_at`, `status`, `high_risk_domain`
- **Consumer files:** 9
- **Extracted column-ref hits:** 45
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/db/kuzudb.py` ★ | `*` / COUNT / existence only |
| `app/services/agent_loop_service.py` | `completed_at`, `difficulty`, `domain`, `high_risk_domain`, `id`, `started_at`, `status`, `task_type`, `user_prompt` |
| `tests/test_agent_summary.py` ★ | `difficulty`, `domain`, `high_risk_domain`, `id`, `status`, `task_type`, `user_prompt` |
| `tests/test_foundation.py` | `id`, `started_at`, `status`, `user_prompt` |
| `tests/test_probation_review.py` | `difficulty`, `domain`, `id`, `started_at`, `status`, `task_type`, `user_prompt` |
| `tests/test_move_mastery_readiness.py` | `difficulty`, `domain`, `id`, `started_at`, `status`, `task_type`, `user_prompt` |
| `tests/test_post_battle_learning.py` | `difficulty`, `domain`, `id`, `started_at`, `status`, `task_type`, `user_prompt` |
| `tests/test_skill_lifecycle_service.py` | `domain`, `id`, `started_at`, `status`, `user_prompt` |
| `tests/test_skills_tombstones_schema.py` | `domain`, `id`, `started_at`, `status`, `user_prompt` |
| `tests/test_tasks.py` | `*` / COUNT / existence only |
| `tests/test_xp_service.py` | `difficulty`, `domain`, `high_risk_domain`, `id`, `status`, `task_type`, `user_prompt` |

### `task_attempts`

- **Spec columns (10):** `id`, `task_id`, `agent_id`, `output`, `used_skill_ids_json`, `model_used`, `provider_id`, `token_count`, `latency_ms`, `created_at`
- **Live extensions:** `status`
- **Consumer files:** 7
- **Extracted column-ref hits:** 30
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/api/agent.py` | `*` / COUNT / existence only |
| `app/services/agent_loop_service.py` | `agent_id`, `created_at`, `id`, `latency_ms`, `model_used`, `output`, `provider_id`, `status`, `task_id`, `used_skill_ids_json` |
| `app/services/xp_service.py` | `agent_id`, `id` |
| `tests/test_agent_loop_evaluator_contract.py` | `*` / COUNT / existence only |
| `tests/test_agent_summary.py` ★ | `agent_id`, `created_at`, `id`, `output`, `status`, `task_id` |
| `tests/test_tasks.py` | `*` / COUNT / existence only |
| `tests/test_skill_usage_telemetry.py` | `used_skill_ids_json` |
| `tests/test_autonomous_move_selector.py` | `evaluator_notes`, `event_type`, `evolution_stage`, `skill_id`, `status`, `task_id`, `trust_level` |
| `tests/test_xp_service.py` | `agent_id`, `created_at`, `id`, `output`, `status`, `task_id` |

### `evaluations`

- **Spec columns (11):** `id`, `task_attempt_id`, `evaluator_agent_id`, `completion_score`, `factuality_score`, `instruction_score`, `usefulness_score`, `conciseness_score`, `verdict`, `raw_json`, `created_at`
- **Consumer files:** 6
- **Extracted column-ref hits:** 39
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/agent_loop_service.py` | `completion_score`, `conciseness_score`, `created_at`, `factuality_score`, `id`, `instruction_score`, `raw_json`, `task_attempt_id`, `usefulness_score`, `verdict` |
| `app/services/xp_service.py` | `task_attempt_id`, `verdict` |
| `tests/test_agent_loop_evaluator_contract.py` | `id`, `task_attempt_id` |
| `tests/test_agent_summary.py` ★ | `completion_score`, `conciseness_score`, `created_at`, `factuality_score`, `id`, `instruction_score`, `task_attempt_id`, `usefulness_score`, `verdict` |
| `tests/test_tasks.py` | `*` / COUNT / existence only |
| `tests/test_xp_service.py` | `completion_score`, `conciseness_score`, `created_at`, `factuality_score`, `id`, `instruction_score`, `task_attempt_id`, `usefulness_score`, `verdict` |

### `truth_audits`

- **Spec columns (10):** `id`, `task_attempt_id`, `auditor_agent_id`, `unsupported_claims_json`, `hallucination_detected`, `fake_source_detected`, `uncertainty_handled_correctly`, `penalty_xp`, `raw_json`, `created_at`
- **Consumer files:** 6
- **Extracted column-ref hits:** 46
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/agent_loop_service.py` | `created_at`, `fake_source_detected`, `hallucination_detected`, `id`, `penalty_xp`, `raw_json`, `task_attempt_id`, `uncertainty_handled_correctly`, `unsupported_claims_json` |
| `app/services/xp_service.py` | `hallucination_detected`, `task_attempt_id` |
| `tests/test_agent_loop_evaluator_contract.py` | `id`, `task_attempt_id` |
| `tests/test_agent_summary.py` ★ | `created_at`, `fake_source_detected`, `hallucination_detected`, `id`, `penalty_xp`, `task_attempt_id`, `uncertainty_handled_correctly` |
| `tests/test_tasks.py` | `*` / COUNT / existence only |
| `tests/test_xp_service.py` | `created_at`, `fake_source_detected`, `hallucination_detected`, `id`, `penalty_xp`, `task_attempt_id`, `uncertainty_handled_correctly` |

### `xp_ledger`

- **Spec columns (9):** `id`, `agent_id`, `task_id`, `related_skill_id`, `event_type`, `xp_delta`, `reason`, `source_evaluation_id`, `created_at`
- **Consumer files:** 17
- **Extracted column-ref hits:** 111
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/api/audit_ledger.py` ★ | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `task_id`, `xp_delta` |
| `app/services/agent_loop_service.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `source_evaluation_id`, `task_id`, `xp_delta` |
| `app/services/research_service.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `task_id`, `xp_delta` |
| `app/services/xp_service.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `related_skill_id`, `task_id`, `xp_delta` |
| `tests/schema_foundation_helpers.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `xp_delta` |
| `tests/test_agent_loop_evaluator_contract.py` | `id` |
| `tests/test_agent_summary.py` ★ | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `xp_delta` |
| `tests/test_foundation.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `xp_delta` |
| `tests/test_research.py` | `event_type`, `xp_delta` |
| `tests/test_schema_completeness.py` | `xp_delta` |
| `tests/test_tasks.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `xp_delta` |
| `tests/test_move_lifecycle_proposal.py` | `*` / COUNT / existence only |
| `tests/test_move_lifecycle_operator.py` | `*` / COUNT / existence only |
| `tests/test_move_readiness.py` | `*` / COUNT / existence only |
| `tests/test_move_mastery_readiness.py` | `*` / COUNT / existence only |
| `tests/test_post_battle_learning.py` | `*` / COUNT / existence only |
| `tests/test_mastery_xp.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `related_skill_id`, `task_id`, `xp_delta` |
| `tests/test_xp_ledger_triggers.py` | `xp_delta` |
| `tests/test_xp_service.py` | `agent_id`, `created_at`, `event_type`, `id`, `reason`, `xp_delta` |

### `unknowns`

- **Spec columns (11):** `id`, `task_id`, `description`, `unknown_type`, `priority`, `researchable`, `skill_candidate`, `status`, `research_result_id`, `created_at`, `updated_at`
- **Consumer files:** 5
- **Extracted column-ref hits:** 41
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/agent_loop_service.py` | `created_at`, `description`, `id`, `priority`, `researchable`, `skill_candidate`, `status`, `task_id`, `unknown_type`, `updated_at` |
| `app/services/research_service.py` | `created_at`, `description`, `id`, `priority`, `research_result_id`, `researchable`, `skill_candidate`, `status`, `task_id`, `unknown_type`, `updated_at` |
| `tests/test_research.py` | `id`, `research_result_id`, `status` |
| `tests/test_research_evaluator_structured_output.py` | `id` |
| `tests/test_tasks.py` | `*` / COUNT / existence only |

### `skills` **CORE**

- **Spec columns (21):** `id`, `name`, `purpose`, `domain`, `version`, `status`, `trust_level`, `procedure`, `inputs_schema_json`, `outputs_schema_json`, `safety_notes`, `pinned`, `usage_count`, `success_count`, `failure_count`, `success_rate`, `avg_score_delta`, `token_cost_avg`, `created_at`, `updated_at`, `last_used_at`
- **Consumer files:** 9
- **Extracted column-ref hits:** 53
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/db/kuzudb.py` ★ | `avg_score_delta`, `created_at`, `domain`, `failure_count`, `id`, `inputs_schema_json`, `last_used_at`, `outputs_schema_json`, `pinned`, `procedure`, `purpose`, `safety_notes`, `status`, `success_count`, `success_rate`, `token_cost_avg`, `trust_level`, `updated_at`, `usage_count`, `version` |
| `app/services/probation_review_service.py` | `created_at`, `id`, `inputs_schema_json`, `name`, `status` |
| `app/services/move_mastery_governance_service.py` | `created_at`, `id`, `inputs_schema_json`, `name`, `status` |
| `app/services/skill_lifecycle_service.py` | `id`, `status` |
| `app/services/living_state_service.py` | `created_at`, `failure_count`, `id`, `name`, `status`, `updated_at` |
| `app/services/skillsmith_governance_service.py` | `created_at`, `id`, `inputs_schema_json`, `name`, `status` |
| `app/services/xp_service.py` | `*` / COUNT / existence only |
| `tests/test_agent_summary.py` ★ | `created_at`, `domain`, `id`, `purpose`, `status`, `updated_at` |
| `tests/test_foundation.py` | `created_at`, `domain`, `id`, `purpose`, `updated_at` |
| `tests/test_move_lifecycle_proposal.py` | `status`, `trust_level` |
| `tests/test_move_lifecycle_operator.py` | `status`, `trust_level` |
| `tests/test_move_readiness.py` | `status`, `trust_level` |
| `tests/test_move_mastery_readiness.py` | `status`, `*` / COUNT / existence only |
| `tests/test_move_mastery_governance.py` | `status`, `*` / COUNT / existence only |
| `tests/test_probation_review.py` | `created_at`, `domain`, `id`, `status` |
| `tests/test_post_battle_learning.py` | `status` |
| `tests/test_skill_lifecycle_service.py` | `created_at`, `domain`, `id`, `last_used_at`, `pinned`, `purpose`, `status`, `trust_level`, `updated_at` |
| `tests/test_xp_service.py` | `created_at`, `domain`, `id`, `purpose`, `status`, `updated_at` |

### `skill_usage`

- **Spec columns (12):** `id`, `skill_id`, `task_id`, `selected`, `applied`, `helped`, `hurt`, `irrelevant`, `score_before`, `score_after`, `evaluator_notes`, `created_at`
- **Consumer files:** 7
- **Extracted column-ref hits:** 24
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/db/kuzudb.py` ★ | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `id`, `irrelevant`, `score_after`, `score_before`, `selected`, `skill_id`, `task_id` |
| `app/services/probation_move_trial_service.py` | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `irrelevant`, `score_after`, `skill_id`, `task_id` |
| `app/services/move_mastery_readiness_service.py` | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `irrelevant`, `skill_id`, `task_id` |
| `app/services/skill_usage_service.py` | `created_at`, `helped`, `hurt`, `irrelevant`, `skill_id`, `task_id` |
| `tests/test_foundation.py` | `created_at`, `id`, `skill_id`, `task_id` |
| `tests/test_probation_review.py` | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `id`, `irrelevant`, `score_after`, `selected`, `skill_id`, `task_id` |
| `tests/test_move_mastery_readiness.py` | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `id`, `irrelevant`, `score_after`, `selected`, `skill_id`, `task_id` |
| `tests/test_post_battle_learning.py` | `applied`, `created_at`, `evaluator_notes`, `helped`, `hurt`, `id`, `irrelevant`, `score_after`, `selected`, `skill_id`, `task_id` |
| `tests/test_autonomous_move_selector.py` | `applied`, `evaluator_notes`, `helped`, `hurt`, `id`, `irrelevant`, `score_after`, `score_before`, `selected`, `skill_id`, `task_id` |

### `skill_tombstones`

- **Spec columns (6):** `id`, `old_skill_name`, `old_skill_purpose`, `removal_reason`, `embedding_hash`, `archived_at`
- **Consumer files:** 2
- **Extracted column-ref hits:** 6
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/db/kuzudb.py` ★ | `archived_at`, `embedding_hash`, `id`, `old_skill_name`, `old_skill_purpose`, `removal_reason` |
| `tests/test_skill_lifecycle_service.py` | `*` / COUNT / existence only |

### `provider_configs` **CORE**

- **Spec columns (10):** `id`, `provider_type`, `name`, `base_url`, `api_key_secret_ref`, `default_model`, `structured_output_mode`, `is_active`, `created_at`, `updated_at`
- **Live extensions:** `provider_role`, `timeout_seconds`, `max_retries`
- **Consumer files:** 1
- **Extracted column-ref hits:** 12
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/provider_service.py` | `api_key_secret_ref`, `base_url`, `created_at`, `default_model`, `id`, `is_active`, `max_retries`, `provider_role`, `provider_type`, `structured_output_mode`, `timeout_seconds`, `updated_at` |

### `provider_capability_tests`

- **Spec columns (8):** `id`, `provider_id`, `model_name`, `test_name`, `passed`, `raw_result_json`, `notes`, `tested_at`
- **Live extensions:** `latency_ms`, `capability_tier`
- **Consumer files:** 1
- **Extracted column-ref hits:** 10
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

| Consumer file | Referenced columns |
|---------------|--------------------|
| `app/services/provider_service.py` | `capability_tier`, `id`, `latency_ms`, `model_name`, `notes`, `passed`, `provider_id`, `raw_result_json`, `test_name`, `tested_at` |

### `backups`

- **Spec columns (5):** `id`, `backup_path`, `manifest_json`, `created_at`, `status`
- **Consumer files:** 0
- **Extracted column-ref hits:** 0
- **Mismatch count:** 0
- **Method:** AST string-literal walk + alias-aware column extraction (`sqlite_consumer_audit_helpers`)

_No consumer SQL references found (DDL/registry only)._

## Non-§10.2 tables (appendix — out of §10.2 drift enforcement)

| Table | Consumer files |
|-------|----------------|
| `audit_log` | `app/api/audit_ledger.py`, `app/audit/logger.py`, `tests/test_agent_summary.py`, `tests/test_move_lifecycle_operator.py` |
## Avatar / origin

| `avatar_genomes` | `app/api/agent.py`, `app/services/avatar_evolution_service.py`, `app/services/avatar_image_regeneration_service.py`, `app/services/origin_service.py`, `tests/test_avatar_evolution_genome.py`, `tests/test_avatar_evolution_image.py`, `tests/test_origin.py` |
| `avatar_images` | `app/services/avatar_image_regeneration_service.py`, `app/services/origin_service.py`, `tests/test_avatar_evolution_genome.py`, `tests/test_avatar_evolution_image.py`, `tests/test_origin.py` |
| `birth_certificates` | `app/api/agent.py`, `app/services/birth_certificate_service.py`, `tests/test_origin.py` |
| `domain_badge_definitions` | `app/domain_badges/definitions.py` (seed), `app/services/evolution_domain_badge_evidence_service.py` (read-only projection) |
| `domain_badge_awards` | `app/services/evolution_domain_badge_evidence_service.py` (read-only projection; evolution readiness/governance/audit consumers) |
| `golden_eval_runs` | `app/services/golden_eval_service.py`, `app/services/golden_eval_execution_service.py`, `app/services/evolution_domain_badge_evidence_service.py`, `app/services/golden_eval_competency_gap_service.py`, `app/services/golden_eval_remediation_campaign_service.py`, `tests/test_golden_eval_execution.py` |
| `golden_eval_competency_gaps` | `app/services/golden_eval_competency_gap_service.py`, `app/services/golden_eval_remediation_campaign_service.py` |
| `golden_eval_remediation_campaigns` | `app/services/golden_eval_remediation_campaign_service.py`, `app/services/main_agent_prompt_contract_audit_service.py`, `app/api/agent.py`, `scripts/run_golden_eval_remediation.py` |
| `golden_eval_remediation_campaign_tasks` | `app/services/golden_eval_remediation_campaign_service.py`, `app/services/golden_eval_remediation_task_service.py`, `app/services/failure_lesson_service.py`, `app/services/main_agent_prompt_contract_audit_service.py` |
| `failure_lessons` | `app/services/failure_lesson_service.py`, `app/services/failure_lesson_retrieval_service.py`, `app/api/agent.py`, `app/services/remediation_learning_trace_service.py`, `scripts/backfill_failure_lessons.py` |
| `failure_lesson_evidence` | `app/services/failure_lesson_service.py`, `app/services/failure_lesson_retrieval_service.py`, `app/services/remediation_learning_trace_service.py` |
| `failure_lesson_retrieval_events` | `app/services/failure_lesson_retrieval_service.py`, `app/services/agent_loop_service.py`, `app/services/remediation_learning_trace_service.py`, `app/api/agent.py` |
| `routerbot_capability_comparisons` | `app/services/routerbot_capability_comparison_service.py`, `app/api/agent.py`, `scripts/run_routerbot_capability_comparison.py` |
| `routerbot_capability_comparison_candidates` | `app/services/routerbot_capability_comparison_service.py` |
| `routerbot_capability_comparison_tasks` | `app/services/routerbot_capability_comparison_service.py` |
| `routerbot_capability_comparison_results` | `app/services/routerbot_capability_comparison_service.py` |
| `routerbot_remediation_authorizations` | `app/services/routerbot_capability_comparison_service.py`, `app/api/agent.py` |
| `golden_fixtures` | `app/services/golden_eval_service.py`, `tests/test_golden_eval.py` |
| `origin_sessions` | `app/services/origin_service.py` |
| `system_state` | `app/services/golden_eval_service.py`, `app/services/golden_eval_execution_service.py`, `app/services/search_service.py`, `tests/test_golden_eval.py` |

`app/api/golden.py` is listed in the enforced inventory as a must-include route module; its SQL lives in `golden_eval_service.py` against `golden_fixtures` / `golden_eval_runs` / `system_state` (non-§10.2).

## Closure

**Zero unresolved §10.2 column mismatches remain** as of this audit date.
Enforced consumer coverage is auto-discovered under `backend/app/` and `backend/tests/`, with explicit must-include for `kuzudb.py`, `audit_ledger.py`, `golden.py`, and `test_agent_summary.py`. Core-table schema work must use `CORE_TABLE_SERVICE_MANIFEST` and `SCHEMA_CHANGE_SCOPE.md`.

