"""Pydantic models and DDL for core SQLite schemas.

SQLite typing convention (descriptive — matches live DDL, not a mandate to change it):
- ``*_json`` columns → TEXT (JSON serialized as string)
- ``*_at`` columns → TEXT (ISO-8601 UTC timestamps)
- Boolean-style names (``hallucination_detected``, ``pinned``, ``researchable``,
  ``skill_candidate``, ``is_active``, ``passed``, ``high_risk_domain``, etc.) → INTEGER 0|1
- ``*_score``, ``*_rate``, ``*_delta``, ``latency_ms``, ``token_count`` → INTEGER or REAL
  per existing DDL usage on each table
- Primary/foreign-key ids → TEXT
- Free text → TEXT

Non-§10.2 tables (``audit_log``, ``system_state``, ``birth_certificates``,
``origin_sessions``, ``avatar_genomes``, ``golden_fixtures``, ``golden_eval_runs``, etc.)
are intentionally excluded from ``SECTION_10_2_TABLE_SPECS`` and must not be deleted,
modified, or flagged as drift by schema-completeness work scoped to §10.2.
"""

from __future__ import annotations

from typing import TypedDict


class ColumnSpec(TypedDict):
    sqlite_type: str


class TableSpec(TypedDict):
    status: str
    source: str
    column_count: int
    columns: dict[str, ColumnSpec]


def _col(sqlite_type: str) -> ColumnSpec:
    return {"sqlite_type": sqlite_type}


def _table(*, status: str, source: str, columns: dict[str, ColumnSpec]) -> TableSpec:
    return {
        "status": status,
        "source": source,
        "column_count": len(columns),
        "columns": columns,
    }


_SECTION_10_2_PRESENT = "present"
_SECTION_10_2_FOUNDATION = "d031_foundation"
_SECTION_10_2_LEGACY_UPGRADE = "upgraded_via_forward_migration"

AGENTS_DDL = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    species_name TEXT NOT NULL DEFAULT 'AgentMon',
    level INTEGER NOT NULL DEFAULT 1,
    total_xp INTEGER NOT NULL DEFAULT 0,
    current_level_xp INTEGER NOT NULL DEFAULT 0,
    evolution_stage TEXT NOT NULL DEFAULT 'Hatchling',
    current_avatar_genome_id TEXT,
    personality_genome_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

TASKS_DDL = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    user_prompt TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'battle',
    difficulty TEXT NOT NULL DEFAULT 'normal',
    domain TEXT NOT NULL DEFAULT 'general',
    started_at TEXT,
    completed_at TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    high_risk_domain INTEGER NOT NULL DEFAULT 0
);
"""

XP_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS xp_ledger (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    task_id TEXT,
    related_skill_id TEXT,
    event_type TEXT NOT NULL,
    xp_delta INTEGER NOT NULL,
    reason TEXT NOT NULL,
    source_evaluation_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id),
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);
"""

AUDIT_LOG_DDL = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    outcome TEXT NOT NULL DEFAULT 'success',
    created_at TEXT NOT NULL
);
"""

PROVIDER_CONFIGS_DDL = """
CREATE TABLE IF NOT EXISTS provider_configs (
    id TEXT PRIMARY KEY,
    provider_role TEXT NOT NULL,
    provider_type TEXT NOT NULL,
    name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    api_key_secret_ref TEXT NOT NULL DEFAULT '',
    default_model TEXT NOT NULL DEFAULT '',
    structured_output_mode TEXT NOT NULL DEFAULT 'json_prompt_validate_retry',
    timeout_seconds INTEGER NOT NULL DEFAULT 120,
    max_retries INTEGER NOT NULL DEFAULT 2,
    is_active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

PROVIDER_CAPABILITY_TESTS_DDL = """
CREATE TABLE IF NOT EXISTS provider_capability_tests (
    id TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    test_name TEXT NOT NULL,
    passed INTEGER NOT NULL,
    latency_ms REAL,
    capability_tier TEXT,
    raw_result_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    tested_at TEXT NOT NULL,
    FOREIGN KEY (provider_id) REFERENCES provider_configs(id)
);
"""

SYSTEM_STATE_DDL = """
CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

ORIGIN_SESSIONS_DDL = """
CREATE TABLE IF NOT EXISTS origin_sessions (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'in_progress',
    step_index INTEGER NOT NULL DEFAULT 0,
    selections_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

AVATAR_GENOMES_DDL = """
CREATE TABLE IF NOT EXISTS avatar_genomes (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    genome_json TEXT NOT NULL,
    avatar_prompt TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
"""

AVATAR_IMAGES_DDL = """
CREATE TABLE IF NOT EXISTS avatar_images (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    genome_id TEXT NOT NULL,
    image_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id),
    FOREIGN KEY (genome_id) REFERENCES avatar_genomes(id)
);
"""

BIRTH_CERTIFICATES_DDL = """
CREATE TABLE IF NOT EXISTS birth_certificates (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    name TEXT NOT NULL,
    species TEXT NOT NULL,
    born_date TEXT NOT NULL,
    starting_type TEXT NOT NULL,
    nature TEXT NOT NULL,
    starter_moves_json TEXT NOT NULL,
    original_form_json TEXT NOT NULL,
    locked_visual_traits_json TEXT NOT NULL,
    creator_preferences_json TEXT NOT NULL,
    first_avatar_prompt TEXT NOT NULL,
    personality_genome_id TEXT NOT NULL,
    avatar_genome_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
"""

BIRTH_CERTIFICATES_IMMUTABILITY_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS prevent_birth_cert_update
BEFORE UPDATE ON birth_certificates
BEGIN
    SELECT RAISE(ABORT, 'birth certificates are immutable');
END;

CREATE TRIGGER IF NOT EXISTS prevent_birth_cert_delete
BEFORE DELETE ON birth_certificates
BEGIN
    SELECT RAISE(ABORT, 'birth certificates are immutable');
END;
"""

TASK_ATTEMPTS_DDL = """
CREATE TABLE IF NOT EXISTS task_attempts (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    output TEXT NOT NULL,
    used_skill_ids_json TEXT NOT NULL DEFAULT '[]',
    model_used TEXT NOT NULL DEFAULT '',
    provider_id TEXT,
    token_count INTEGER,
    latency_ms REAL,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id),
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
"""

EVALUATIONS_DDL = """
CREATE TABLE IF NOT EXISTS evaluations (
    id TEXT PRIMARY KEY,
    task_attempt_id TEXT NOT NULL,
    evaluator_agent_id TEXT NOT NULL DEFAULT 'task_evaluator',
    completion_score INTEGER NOT NULL,
    factuality_score INTEGER NOT NULL,
    instruction_score INTEGER NOT NULL,
    usefulness_score INTEGER NOT NULL,
    conciseness_score INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (task_attempt_id) REFERENCES task_attempts(id)
);
"""

TRUTH_AUDITS_DDL = """
CREATE TABLE IF NOT EXISTS truth_audits (
    id TEXT PRIMARY KEY,
    task_attempt_id TEXT NOT NULL,
    auditor_agent_id TEXT NOT NULL DEFAULT 'truth_auditor',
    unsupported_claims_json TEXT NOT NULL DEFAULT '[]',
    hallucination_detected INTEGER NOT NULL DEFAULT 0,
    fake_source_detected INTEGER NOT NULL DEFAULT 0,
    uncertainty_handled_correctly INTEGER NOT NULL DEFAULT 1,
    penalty_xp INTEGER NOT NULL DEFAULT 0,
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (task_attempt_id) REFERENCES task_attempts(id)
);
"""

UNKNOWNS_DDL = """
CREATE TABLE IF NOT EXISTS unknowns (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    description TEXT NOT NULL,
    unknown_type TEXT NOT NULL DEFAULT 'fact',
    priority TEXT NOT NULL DEFAULT 'normal',
    researchable INTEGER NOT NULL DEFAULT 1,
    skill_candidate INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    research_result_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);
"""

SKILLS_DDL = """
CREATE TABLE IF NOT EXISTS skills (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    purpose TEXT NOT NULL,
    domain TEXT NOT NULL DEFAULT 'general',
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'draft',
    trust_level TEXT NOT NULL DEFAULT 'untrusted',
    procedure TEXT NOT NULL DEFAULT '',
    inputs_schema_json TEXT NOT NULL DEFAULT '{}',
    outputs_schema_json TEXT NOT NULL DEFAULT '{}',
    safety_notes TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    usage_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    success_rate REAL NOT NULL DEFAULT 0,
    avg_score_delta REAL NOT NULL DEFAULT 0,
    token_cost_avg REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_used_at TEXT
);
"""

SKILL_USAGE_DDL = """
CREATE TABLE IF NOT EXISTS skill_usage (
    id TEXT PRIMARY KEY,
    skill_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    selected INTEGER NOT NULL DEFAULT 0,
    applied INTEGER NOT NULL DEFAULT 0,
    helped INTEGER NOT NULL DEFAULT 0,
    hurt INTEGER NOT NULL DEFAULT 0,
    irrelevant INTEGER NOT NULL DEFAULT 0,
    score_before REAL,
    score_after REAL,
    evaluator_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (skill_id) REFERENCES skills(id),
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);
"""

SKILL_TOMBSTONES_DDL = """
CREATE TABLE IF NOT EXISTS skill_tombstones (
    id TEXT PRIMARY KEY,
    old_skill_name TEXT NOT NULL,
    old_skill_purpose TEXT NOT NULL,
    removal_reason TEXT NOT NULL,
    embedding_hash TEXT NOT NULL,
    archived_at TEXT NOT NULL
);
"""

BACKUPS_DDL = """
CREATE TABLE IF NOT EXISTS backups (
    id TEXT PRIMARY KEY,
    backup_path TEXT NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);
"""

XP_LEDGER_IMMUTABILITY_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS prevent_xp_ledger_update
BEFORE UPDATE ON xp_ledger
BEGIN
    SELECT RAISE(ABORT, 'xp_ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS prevent_xp_ledger_delete
BEFORE DELETE ON xp_ledger
BEGIN
    SELECT RAISE(ABORT, 'xp_ledger is append-only');
END;
"""

GOLDEN_FIXTURES_DDL = """
CREATE TABLE IF NOT EXISTS golden_fixtures (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    prompt TEXT NOT NULL,
    reference_output TEXT NOT NULL,
    expectations_json TEXT NOT NULL DEFAULT '{}',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
"""

GOLDEN_EVAL_RUNS_DDL = """
CREATE TABLE IF NOT EXISTS golden_eval_runs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'running',
    provider_id TEXT,
    model_name TEXT NOT NULL DEFAULT '',
    reliability_score REAL NOT NULL DEFAULT 0,
    fixtures_passed INTEGER NOT NULL DEFAULT 0,
    fixtures_total INTEGER NOT NULL DEFAULT 0,
    results_json TEXT NOT NULL DEFAULT '[]',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    confidence_evidence_id TEXT,
    execution_request_id TEXT,
    suite_id TEXT,
    suite_version TEXT,
    suite_fingerprint TEXT,
    authority TEXT NOT NULL DEFAULT 'authoritative',
    run_kind TEXT NOT NULL DEFAULT 'legacy',
    agent_id TEXT,
    agent_snapshot_json TEXT NOT NULL DEFAULT '{}',
    main_provider_id TEXT,
    main_model_id TEXT,
    evaluator_provider_id TEXT,
    evaluator_model_id TEXT,
    evaluator_agent_id TEXT,
    benchmark_passed INTEGER,
    gate_eligible INTEGER NOT NULL DEFAULT 0,
    aggregation_json TEXT NOT NULL DEFAULT '{}',
    governance_decision TEXT,
    blocking_reasons_json TEXT NOT NULL DEFAULT '[]',
    request_reason TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (provider_id) REFERENCES provider_configs(id)
);
"""

PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL = """
CREATE TABLE IF NOT EXISTS provider_evaluator_confidence_evidence (
    evidence_id TEXT PRIMARY KEY,
    evaluation_type TEXT NOT NULL,
    evaluation_id TEXT NOT NULL,
    task_id TEXT,
    golden_eval_run_id TEXT,
    evaluator_agent_id TEXT,
    provider_id TEXT,
    model_id TEXT,
    model_name TEXT,
    provider_role TEXT,
    provider_capability_tier TEXT,
    structured_output_requested INTEGER NOT NULL DEFAULT 0,
    structured_output_valid INTEGER NOT NULL DEFAULT 0,
    schema_validation_status TEXT NOT NULL DEFAULT 'unknown',
    runtime_confidence REAL,
    reliability_status TEXT,
    reliability_score REAL,
    calibration_status TEXT,
    calibration_reference TEXT,
    fallback_used INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    evidence_source TEXT NOT NULL DEFAULT 'runtime_observation',
    missing_fields_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE INDEX IF NOT EXISTS idx_pece_evaluation
    ON provider_evaluator_confidence_evidence(evaluation_type, evaluation_id);
CREATE INDEX IF NOT EXISTS idx_pece_golden_run
    ON provider_evaluator_confidence_evidence(golden_eval_run_id);
CREATE INDEX IF NOT EXISTS idx_pece_task
    ON provider_evaluator_confidence_evidence(task_id);
"""

DOMAIN_BADGE_DEFINITIONS_DDL = """
CREATE TABLE IF NOT EXISTS domain_badge_definitions (
    badge_id TEXT NOT NULL,
    badge_version TEXT NOT NULL,
    badge_name TEXT NOT NULL,
    domain TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    qualification_policy_version TEXT NOT NULL DEFAULT '1',
    required_golden_eval_suite TEXT,
    required_golden_eval_version TEXT,
    minimum_domain_score REAL NOT NULL DEFAULT 65.0,
    minimum_domain_case_count INTEGER NOT NULL DEFAULT 1,
    required_reliability_status TEXT NOT NULL DEFAULT 'reliable',
    required_calibration_status TEXT NOT NULL DEFAULT 'calibrated',
    required_task_evidence INTEGER NOT NULL DEFAULT 0,
    minimum_trusted_task_count INTEGER NOT NULL DEFAULT 0,
    expiry_policy_days INTEGER,
    status TEXT NOT NULL DEFAULT 'active',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY (badge_id, badge_version)
);
"""

GOLDEN_EVAL_COMPETENCY_GAPS_DDL = """
CREATE TABLE IF NOT EXISTS golden_eval_competency_gaps (
    gap_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    source_run_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    capability_category TEXT NOT NULL,
    domain TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'moderate',
    failed_case_count INTEGER NOT NULL DEFAULT 0,
    total_applicable_case_count INTEGER NOT NULL DEFAULT 0,
    source_case_fingerprints_json TEXT NOT NULL DEFAULT '[]',
    public_failure_summary TEXT NOT NULL DEFAULT '',
    remediation_status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution_run_id TEXT,
    schema_version TEXT NOT NULL DEFAULT '1',
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_geg_agent_run_category_domain
    ON golden_eval_competency_gaps(agent_id, source_run_id, capability_category, domain);
CREATE INDEX IF NOT EXISTS idx_geg_agent_status
    ON golden_eval_competency_gaps(agent_id, remediation_status);
"""

GOLDEN_EVAL_REMEDIATION_CAMPAIGNS_DDL = """
CREATE TABLE IF NOT EXISTS golden_eval_remediation_campaigns (
    campaign_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    source_run_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    campaign_request_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    governance_decision TEXT,
    policy_version TEXT NOT NULL DEFAULT 'ge-remediation-v1',
    task_count INTEGER NOT NULL DEFAULT 0,
    completed_task_count INTEGER NOT NULL DEFAULT 0,
    trusted_success_count INTEGER NOT NULL DEFAULT 0,
    trusted_failure_count INTEGER NOT NULL DEFAULT 0,
    untrusted_result_count INTEGER NOT NULL DEFAULT 0,
    critical_truth_failure_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    rerun_eligible INTEGER NOT NULL DEFAULT 0,
    rerun_run_id TEXT,
    source_fingerprint TEXT NOT NULL DEFAULT '',
    progress_json TEXT NOT NULL DEFAULT '{}',
    blocking_reasons_json TEXT NOT NULL DEFAULT '[]',
    schema_version TEXT NOT NULL DEFAULT '1',
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_grc_campaign_request
    ON golden_eval_remediation_campaigns(campaign_request_id);
CREATE INDEX IF NOT EXISTS idx_grc_agent_source_run
    ON golden_eval_remediation_campaigns(agent_id, source_run_id);
"""

GOLDEN_EVAL_REMEDIATION_CAMPAIGN_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS golden_eval_remediation_campaign_tasks (
    remediation_task_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    gap_id TEXT NOT NULL,
    taxonomy_category TEXT NOT NULL,
    taxonomy_version TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    domain TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'normal',
    expected_output_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    source_fingerprint TEXT NOT NULL DEFAULT '',
    content_overlap_status TEXT NOT NULL DEFAULT 'accepted',
    battle_task_id TEXT,
    outcome_classification TEXT,
    outcome_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1',
    FOREIGN KEY (campaign_id) REFERENCES golden_eval_remediation_campaigns(campaign_id),
    FOREIGN KEY (gap_id) REFERENCES golden_eval_competency_gaps(gap_id)
);
CREATE INDEX IF NOT EXISTS idx_grct_campaign
    ON golden_eval_remediation_campaign_tasks(campaign_id);
CREATE INDEX IF NOT EXISTS idx_grct_gap
    ON golden_eval_remediation_campaign_tasks(gap_id);
"""

FAILURE_LESSONS_DDL = """
CREATE TABLE IF NOT EXISTS failure_lessons (
    lesson_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    lesson_type TEXT NOT NULL DEFAULT 'failure_lesson',
    capability_category TEXT NOT NULL,
    domain TEXT NOT NULL,
    generalized_instruction TEXT NOT NULL,
    applicability_tags_json TEXT NOT NULL DEFAULT '[]',
    output_contract_tags_json TEXT NOT NULL DEFAULT '[]',
    source_battle_count INTEGER NOT NULL DEFAULT 0,
    trusted_evidence_count INTEGER NOT NULL DEFAULT 0,
    source_mode TEXT NOT NULL DEFAULT 'live_post_battle',
    status TEXT NOT NULL DEFAULT 'active',
    trust_status TEXT NOT NULL DEFAULT 'trusted',
    rejection_reason TEXT,
    created_at TEXT NOT NULL,
    last_supported_at TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1',
    content_fingerprint TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
CREATE INDEX IF NOT EXISTS idx_failure_lessons_agent_status
    ON failure_lessons(agent_id, status);
CREATE INDEX IF NOT EXISTS idx_failure_lessons_agent_category
    ON failure_lessons(agent_id, capability_category, status);
"""

FAILURE_LESSON_EVIDENCE_DDL = """
CREATE TABLE IF NOT EXISTS failure_lesson_evidence (
    evidence_link_id TEXT PRIMARY KEY,
    lesson_id TEXT NOT NULL,
    battle_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    task_evaluation_id TEXT,
    truth_audit_id TEXT,
    task_pece_id TEXT,
    truth_pece_id TEXT,
    failure_code TEXT NOT NULL,
    failure_category TEXT NOT NULL,
    evidence_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (lesson_id) REFERENCES failure_lessons(lesson_id),
    FOREIGN KEY (battle_id) REFERENCES tasks(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_failure_lesson_evidence_identity
    ON failure_lesson_evidence(lesson_id, battle_id, task_evaluation_id, evidence_fingerprint);
CREATE INDEX IF NOT EXISTS idx_failure_lesson_evidence_lesson
    ON failure_lesson_evidence(lesson_id);
CREATE INDEX IF NOT EXISTS idx_failure_lesson_evidence_battle
    ON failure_lesson_evidence(battle_id);
"""

FAILURE_LESSON_RETRIEVAL_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS failure_lesson_retrieval_events (
    retrieval_event_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    battle_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    retrieval_rank INTEGER NOT NULL,
    relevance_score REAL NOT NULL,
    retrieval_reason TEXT NOT NULL,
    context_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1',
    FOREIGN KEY (lesson_id) REFERENCES failure_lessons(lesson_id),
    FOREIGN KEY (battle_id) REFERENCES tasks(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_failure_lesson_retrieval_identity
    ON failure_lesson_retrieval_events(battle_id, lesson_id, schema_version);
CREATE INDEX IF NOT EXISTS idx_failure_lesson_retrieval_lesson
    ON failure_lesson_retrieval_events(lesson_id);
"""

DOMAIN_BADGE_AWARDS_DDL = """
CREATE TABLE IF NOT EXISTS domain_badge_awards (
    award_event_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    badge_id TEXT NOT NULL,
    badge_version TEXT NOT NULL,
    domain TEXT NOT NULL,
    governance_actor TEXT NOT NULL DEFAULT '',
    award_source TEXT NOT NULL DEFAULT 'legacy_unknown',
    operator_action TEXT NOT NULL DEFAULT 'none',
    golden_eval_run_id TEXT,
    confidence_evidence_id TEXT,
    definition_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    awarded_at TEXT NOT NULL,
    revoked_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
CREATE INDEX IF NOT EXISTS idx_domain_badge_awards_agent
    ON domain_badge_awards(agent_id, status);
CREATE INDEX IF NOT EXISTS idx_domain_badge_awards_badge
    ON domain_badge_awards(badge_id, badge_version);
"""

ROUTERBOT_CAPABILITY_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS routerbot_capability_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'routerbot-frontier-selection-v1',
    baseline_route TEXT NOT NULL DEFAULT '',
    baseline_model TEXT NOT NULL DEFAULT '',
    baseline_provider TEXT NOT NULL DEFAULT '',
    decision TEXT,
    selection_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_rbc_request
    ON routerbot_capability_comparisons(request_id);
"""

ROUTERBOT_CAPABILITY_COMPARISON_CANDIDATES_DDL = """
CREATE TABLE IF NOT EXISTS routerbot_capability_comparison_candidates (
    candidate_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    requested_model_id TEXT NOT NULL,
    resolved_model_id TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    eligibility TEXT NOT NULL DEFAULT 'pending',
    eligibility_reason TEXT NOT NULL DEFAULT '',
    context_capacity INTEGER,
    max_output_capacity INTEGER,
    structured_output_support INTEGER NOT NULL DEFAULT 0,
    availability TEXT NOT NULL DEFAULT 'unknown',
    cost_metadata_json TEXT NOT NULL DEFAULT '{}',
    is_baseline INTEGER NOT NULL DEFAULT 0,
    metrics_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (comparison_id) REFERENCES routerbot_capability_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_rbccc_comparison
    ON routerbot_capability_comparison_candidates(comparison_id);
"""

ROUTERBOT_CAPABILITY_COMPARISON_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS routerbot_capability_comparison_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    overlap_status TEXT NOT NULL DEFAULT 'accepted',
    FOREIGN KEY (comparison_id) REFERENCES routerbot_capability_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_rbcct_comparison
    ON routerbot_capability_comparison_tasks(comparison_id);
"""

ROUTERBOT_CAPABILITY_COMPARISON_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS routerbot_capability_comparison_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    raw_output TEXT NOT NULL DEFAULT '',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validity TEXT NOT NULL DEFAULT 'pending',
    invalid_reason TEXT NOT NULL DEFAULT '',
    trusted INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES routerbot_capability_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES routerbot_capability_comparison_tasks(comparison_task_id),
    FOREIGN KEY (candidate_id) REFERENCES routerbot_capability_comparison_candidates(candidate_id)
);
CREATE INDEX IF NOT EXISTS idx_rbccr_comparison
    ON routerbot_capability_comparison_results(comparison_id);
"""

ROUTERBOT_REMEDIATION_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS routerbot_remediation_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    resolved_model TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 16,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    fallback_policy_json TEXT NOT NULL DEFAULT '{}',
    confirmation_decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES routerbot_capability_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_rbauth_comparison
    ON routerbot_remediation_authorizations(comparison_id);
"""

PROVIDER_CONTRACT_CAPABILITIES_DDL = """
CREATE TABLE IF NOT EXISTS provider_contract_capabilities (
    capability_id TEXT PRIMARY KEY,
    route TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'routerbot',
    requested_model TEXT NOT NULL DEFAULT '',
    probe_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pccap_route_probe
    ON provider_contract_capabilities(route, probe_name);
"""

CONTRACT_ENFORCEMENT_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS contract_enforcement_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'contract-enforcement-selection-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_cecmp_request
    ON contract_enforcement_comparisons(request_id);
"""

CONTRACT_ENFORCEMENT_COMPARISON_MODELS_DDL = """
CREATE TABLE IF NOT EXISTS contract_enforcement_comparison_models (
    model_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    capability_summary_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (comparison_id) REFERENCES contract_enforcement_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_cecm_comparison
    ON contract_enforcement_comparison_models(comparison_id);
"""

CONTRACT_ENFORCEMENT_COMPARISON_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS contract_enforcement_comparison_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES contract_enforcement_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_cect_comparison
    ON contract_enforcement_comparison_tasks(comparison_id);
"""

CONTRACT_ENFORCEMENT_COMPARISON_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS contract_enforcement_comparison_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    enforcement_mode TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    accepted INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES contract_enforcement_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES contract_enforcement_comparison_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_cecr_comparison
    ON contract_enforcement_comparison_results(comparison_id);
"""

MAIN_AGENT_TRANSPORT_ADAPTATIONS_DDL = """
CREATE TABLE IF NOT EXISTS main_agent_transport_adaptations (
    adaptation_id TEXT PRIMARY KEY,
    provider_trace_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    battle_id TEXT NOT NULL DEFAULT '',
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    expected_output_mode TEXT NOT NULL DEFAULT '',
    task_schema_fingerprint TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '',
    adapted_envelope_fingerprint TEXT NOT NULL DEFAULT '',
    task_payload_valid INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1'
);
CREATE INDEX IF NOT EXISTS idx_tadapt_task
    ON main_agent_transport_adaptations(task_id);
CREATE INDEX IF NOT EXISTS idx_tadapt_trace
    ON main_agent_transport_adaptations(provider_trace_id);
"""

TRANSPORT_ADAPTATION_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS transport_adaptation_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-selection-v1',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tacmp_request
    ON transport_adaptation_comparisons(request_id);
"""

TRANSPORT_ADAPTATION_COMPARISON_MODELS_DDL = """
CREATE TABLE IF NOT EXISTS transport_adaptation_comparison_models (
    model_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    capability_summary_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_tacm_comparison
    ON transport_adaptation_comparison_models(comparison_id);
"""

TRANSPORT_ADAPTATION_COMPARISON_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS transport_adaptation_comparison_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_tact_comparison
    ON transport_adaptation_comparison_tasks(comparison_id);
"""

TRANSPORT_ADAPTATION_COMPARISON_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS transport_adaptation_comparison_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    enforcement_mode TEXT NOT NULL DEFAULT '',
    adapter_enabled INTEGER NOT NULL DEFAULT 0,
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    adaptation_decision TEXT NOT NULL DEFAULT '',
    accepted INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    adaptation_id TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES transport_adaptation_comparison_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_tacr_comparison
    ON transport_adaptation_comparison_results(comparison_id);
"""

TRANSPORT_ADAPTATION_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS transport_adaptation_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    enforcement_mode TEXT NOT NULL DEFAULT '',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    schema_compiler_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_transport_adapter_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 20,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_taauth_comparison
    ON transport_adaptation_authorizations(comparison_id);
"""

TRANSPORT_COMPARISON_CORRECTIONS_DDL = """
CREATE TABLE IF NOT EXISTS transport_comparison_corrections (
    correction_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    original_metrics_fingerprint TEXT NOT NULL DEFAULT '',
    corrected_metrics_fingerprint TEXT NOT NULL DEFAULT '',
    correction_reason TEXT NOT NULL DEFAULT '',
    source_evidence_fingerprint TEXT NOT NULL DEFAULT '',
    code_version TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_tccmp_correction
    ON transport_comparison_corrections(comparison_id);
"""

SEMANTIC_FRAMING_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_framing_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'semantic-framing-selection-v1',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    fixed_route TEXT NOT NULL DEFAULT '',
    fixed_model TEXT NOT NULL DEFAULT '',
    selection_fingerprint TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    paired_results_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sfcmp_request
    ON semantic_framing_comparisons(request_id);
"""

SEMANTIC_FRAMING_COMPARISON_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_framing_comparison_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES semantic_framing_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_sfct_comparison
    ON semantic_framing_comparison_tasks(comparison_id);
"""

SEMANTIC_FRAMING_COMPARISON_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_framing_comparison_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    framing_profile_id TEXT NOT NULL DEFAULT '',
    framing_profile_fingerprint TEXT NOT NULL DEFAULT '',
    enforcement_mode TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '{}',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    adaptation_decision TEXT NOT NULL DEFAULT '',
    accepted INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    adaptation_id TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_framing_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES semantic_framing_comparison_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_sfcr_comparison
    ON semantic_framing_comparison_results(comparison_id);
"""

SEMANTIC_FRAMING_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_framing_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT '',
    framing_profile_id TEXT NOT NULL,
    framing_profile_version TEXT NOT NULL DEFAULT '1',
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    transport_adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    schema_compiler_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_semantic_framing_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_framing_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_sfauth_comparison
    ON semantic_framing_authorizations(comparison_id);
"""

SEMANTIC_ANSWER_REPRESENTATION_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_answer_representation_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'semantic-answer-representation-selection-v1',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    fixed_route TEXT NOT NULL DEFAULT '',
    fixed_model TEXT NOT NULL DEFAULT '',
    selection_fingerprint TEXT NOT NULL DEFAULT '',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    representation_version TEXT NOT NULL DEFAULT '1',
    packet_version TEXT NOT NULL DEFAULT '1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-answer-renderer-v1',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    paired_results_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sarcmp_request
    ON semantic_answer_representation_comparisons(request_id);
"""

SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_answer_representation_comparison_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    packet_json TEXT NOT NULL DEFAULT '{}',
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    packet_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES semantic_answer_representation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_sarct_comparison
    ON semantic_answer_representation_comparison_tasks(comparison_id);
"""

SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_answer_representation_comparison_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    framing_profile_fingerprint TEXT NOT NULL DEFAULT '',
    enforcement_mode TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '{}',
    representation_json TEXT NOT NULL DEFAULT '{}',
    rendered_output_json TEXT NOT NULL DEFAULT '{}',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    adaptation_decision TEXT NOT NULL DEFAULT '',
    accepted INTEGER NOT NULL DEFAULT 0,
    representation_valid INTEGER NOT NULL DEFAULT 0,
    render_success INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    representation_fingerprint TEXT NOT NULL DEFAULT '',
    rendered_fingerprint TEXT NOT NULL DEFAULT '',
    adaptation_id TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_answer_representation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES semantic_answer_representation_comparison_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_sarcr_comparison
    ON semantic_answer_representation_comparison_results(comparison_id);
"""

SEMANTIC_ANSWER_REPRESENTATION_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_answer_representation_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT '',
    representation_version TEXT NOT NULL DEFAULT '1',
    packet_version TEXT NOT NULL DEFAULT '1',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    transport_adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-answer-renderer-v1',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_semantic_representation_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_answer_representation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_sarauth_comparison
    ON semantic_answer_representation_authorizations(comparison_id);
"""

SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_CORRECTIONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_answer_representation_comparison_corrections (
    correction_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    original_decision TEXT NOT NULL DEFAULT '',
    corrected_decision TEXT NOT NULL DEFAULT '',
    original_metrics_fingerprint TEXT NOT NULL DEFAULT '',
    corrected_metrics_fingerprint TEXT NOT NULL DEFAULT '',
    correction_reason TEXT NOT NULL DEFAULT '',
    correction_classification TEXT NOT NULL DEFAULT '',
    source_evidence_fingerprint TEXT NOT NULL DEFAULT '',
    code_version TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_answer_representation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_sarcorr_comparison
    ON semantic_answer_representation_comparison_corrections(comparison_id);
"""

SEMANTIC_MICRO_OPERATION_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'semantic-micro-operation-selection-v1',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    fixed_route TEXT NOT NULL DEFAULT '',
    fixed_model TEXT NOT NULL DEFAULT '',
    selection_fingerprint TEXT NOT NULL DEFAULT '',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    workflow_version TEXT NOT NULL DEFAULT 'semantic-micro-operation-workflow@1',
    packet_version TEXT NOT NULL DEFAULT '1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-micro-answer-renderer-v1',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    paired_results_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_smocmp_request
    ON semantic_micro_operation_comparisons(request_id);
"""

SEMANTIC_MICRO_OPERATION_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    packet_json TEXT NOT NULL DEFAULT '{}',
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    packet_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES semantic_micro_operation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_smot_comparison
    ON semantic_micro_operation_tasks(comparison_id);
"""

SEMANTIC_MICRO_OPERATION_STAGE_RUNS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_stage_runs (
    stage_run_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    arm TEXT NOT NULL,
    stage TEXT NOT NULL,
    contract_version TEXT NOT NULL DEFAULT '',
    schema_fingerprint TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    parsed_payload_json TEXT NOT NULL DEFAULT '{}',
    parsed_payload_fingerprint TEXT NOT NULL DEFAULT '',
    validation_result TEXT NOT NULL DEFAULT '',
    evaluator_pece_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_micro_operation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES semantic_micro_operation_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_smosr_comparison
    ON semantic_micro_operation_stage_runs(comparison_id);
CREATE INDEX IF NOT EXISTS idx_smosr_task
    ON semantic_micro_operation_stage_runs(comparison_task_id);
"""

SEMANTIC_MICRO_OPERATION_STAGE_EVALUATIONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_stage_evaluations (
    stage_evaluation_id TEXT PRIMARY KEY,
    stage_run_id TEXT NOT NULL,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    pece_id TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    reliability REAL NOT NULL DEFAULT 0,
    calibration REAL NOT NULL DEFAULT 0,
    trusted INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',
    evaluator_evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (stage_run_id) REFERENCES semantic_micro_operation_stage_runs(stage_run_id),
    FOREIGN KEY (comparison_id) REFERENCES semantic_micro_operation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_smose_comparison
    ON semantic_micro_operation_stage_evaluations(comparison_id);
"""

SEMANTIC_MICRO_OPERATION_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    framing_profile_fingerprint TEXT NOT NULL DEFAULT '',
    enforcement_mode TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '{}',
    stage_payloads_json TEXT NOT NULL DEFAULT '{}',
    rendered_output_json TEXT NOT NULL DEFAULT '{}',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    adaptation_decision TEXT NOT NULL DEFAULT '',
    accepted INTEGER NOT NULL DEFAULT 0,
    render_success INTEGER NOT NULL DEFAULT 0,
    end_to_end_complete INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    rendered_fingerprint TEXT NOT NULL DEFAULT '',
    adaptation_id TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_micro_operation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES semantic_micro_operation_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_smor_comparison
    ON semantic_micro_operation_results(comparison_id);
"""

SEMANTIC_MICRO_OPERATION_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS semantic_micro_operation_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT '',
    workflow_version TEXT NOT NULL DEFAULT 'semantic-micro-operation-workflow@1',
    packet_version TEXT NOT NULL DEFAULT '1',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    transport_adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-micro-answer-renderer-v1',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_semantic_micro_operations_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES semantic_micro_operation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_smoauth_comparison
    ON semantic_micro_operation_authorizations(comparison_id);
"""

ANSWERABILITY_GENERATION_COMPARISONS_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_comparisons (
    comparison_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    policy_version TEXT NOT NULL DEFAULT 'answerability-generation-isolation-v1',
    adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    decision TEXT,
    selection_reason TEXT NOT NULL DEFAULT '',
    fixed_route TEXT NOT NULL DEFAULT '',
    fixed_model TEXT NOT NULL DEFAULT '',
    selection_fingerprint TEXT NOT NULL DEFAULT '',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    workflow_version TEXT NOT NULL DEFAULT 'answerability-generation-isolation-workflow@1',
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    answerability_contract_version TEXT NOT NULL DEFAULT '1',
    answer_payload_version TEXT NOT NULL DEFAULT '1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-micro-answer-renderer-v1',
    packet_version TEXT NOT NULL DEFAULT '1',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    paired_results_json TEXT NOT NULL DEFAULT '{}',
    global_config_fingerprint TEXT NOT NULL DEFAULT '',
    routerbot_endpoint TEXT NOT NULL DEFAULT '',
    estimated_total_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    schema_version TEXT NOT NULL DEFAULT '1'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agicmp_request
    ON answerability_generation_comparisons(request_id);
"""

ANSWERABILITY_GENERATION_TASKS_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_tasks (
    comparison_task_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    task_index INTEGER NOT NULL,
    taxonomy_category TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    task_prompt TEXT NOT NULL,
    packet_json TEXT NOT NULL DEFAULT '{}',
    response_contract_json TEXT NOT NULL DEFAULT '{}',
    evaluation_contract_json TEXT NOT NULL DEFAULT '{}',
    truth_audit_required INTEGER NOT NULL DEFAULT 0,
    frozen_inputs_json TEXT NOT NULL DEFAULT '{}',
    content_fingerprint TEXT NOT NULL DEFAULT '',
    packet_fingerprint TEXT NOT NULL DEFAULT '',
    selection_fingerprint TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_agit_comparison
    ON answerability_generation_tasks(comparison_id);
"""

ANSWERABILITY_GENERATION_ORACLES_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_oracles (
    oracle_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    oracle_json TEXT NOT NULL DEFAULT '{}',
    oracle_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES answerability_generation_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_agiora_comparison
    ON answerability_generation_oracles(comparison_id);
"""

ANSWERABILITY_GENERATION_DECISIONS_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_decisions (
    decision_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    raw_output TEXT NOT NULL DEFAULT '',
    parsed_decision_json TEXT NOT NULL DEFAULT '{}',
    validation_result TEXT NOT NULL DEFAULT '',
    structurally_valid INTEGER NOT NULL DEFAULT 0,
    model_answerable INTEGER NOT NULL DEFAULT 0,
    model_evidence_conflict INTEGER NOT NULL DEFAULT 0,
    model_uncertainty_required INTEGER NOT NULL DEFAULT 0,
    oracle_answerable INTEGER NOT NULL DEFAULT 0,
    oracle_evidence_conflict INTEGER NOT NULL DEFAULT 0,
    oracle_uncertainty_required INTEGER NOT NULL DEFAULT 0,
    deterministic_match INTEGER NOT NULL DEFAULT 0,
    evaluator_verdict TEXT NOT NULL DEFAULT '',
    evaluator_trusted INTEGER NOT NULL DEFAULT 0,
    evaluator_oracle_concordance INTEGER NOT NULL DEFAULT 0,
    pece_id TEXT NOT NULL DEFAULT '',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES answerability_generation_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_agidec_comparison
    ON answerability_generation_decisions(comparison_id);
"""

ANSWERABILITY_GENERATION_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_results (
    result_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    route TEXT NOT NULL,
    arm TEXT NOT NULL,
    answerability_source TEXT NOT NULL DEFAULT '',
    answerability_fingerprint TEXT NOT NULL DEFAULT '',
    answer_payload_fingerprint TEXT NOT NULL DEFAULT '',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    framing_profile_fingerprint TEXT NOT NULL DEFAULT '',
    enforcement_mode TEXT NOT NULL DEFAULT '',
    raw_output TEXT NOT NULL DEFAULT '',
    projected_output_json TEXT NOT NULL DEFAULT '{}',
    payload_json TEXT NOT NULL DEFAULT '{}',
    rendered_output_json TEXT NOT NULL DEFAULT '{}',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    validation_outcome TEXT NOT NULL DEFAULT 'pending',
    adaptation_decision TEXT NOT NULL DEFAULT '',
    accepted INTEGER NOT NULL DEFAULT 0,
    render_success INTEGER NOT NULL DEFAULT 0,
    deterministic_passed INTEGER NOT NULL DEFAULT 0,
    envelope_fingerprint TEXT NOT NULL DEFAULT '',
    projected_fingerprint TEXT NOT NULL DEFAULT '',
    rendered_fingerprint TEXT NOT NULL DEFAULT '',
    adaptation_id TEXT NOT NULL DEFAULT '',
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES answerability_generation_tasks(comparison_task_id)
);
CREATE INDEX IF NOT EXISTS idx_agires_comparison
    ON answerability_generation_results(comparison_id);
"""

ANSWERABILITY_GENERATION_CONCORDANCE_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_concordance (
    concordance_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL,
    result_id TEXT NOT NULL,
    arm TEXT NOT NULL,
    concordance_class TEXT NOT NULL DEFAULT '',
    deterministic_passed INTEGER NOT NULL DEFAULT 0,
    task_evaluator_passed INTEGER NOT NULL DEFAULT 0,
    truth_auditor_passed INTEGER NOT NULL DEFAULT 0,
    pece_trusted INTEGER NOT NULL DEFAULT 0,
    oracle_score_json TEXT NOT NULL DEFAULT '{}',
    shadow_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id),
    FOREIGN KEY (comparison_task_id) REFERENCES answerability_generation_tasks(comparison_task_id),
    FOREIGN KEY (result_id) REFERENCES answerability_generation_results(result_id)
);
CREATE INDEX IF NOT EXISTS idx_agicon_comparison
    ON answerability_generation_concordance(comparison_id);
"""

ANSWERABILITY_GENERATION_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS answerability_generation_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT '',
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    answerability_contract_version TEXT NOT NULL DEFAULT '1',
    answer_payload_version TEXT NOT NULL DEFAULT '1',
    renderer_version TEXT NOT NULL DEFAULT 'semantic-micro-answer-renderer-v1',
    framing_profile_id TEXT NOT NULL DEFAULT 'direct-answerer@1',
    route TEXT NOT NULL,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    transport_adapter_version TEXT NOT NULL DEFAULT 'exact-transport-adapter-v1',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_answerability_generation_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES answerability_generation_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_agiauth_comparison
    ON answerability_generation_authorizations(comparison_id);
"""

CONTRACT_ENFORCEMENT_AUTHORIZATIONS_DDL = """
CREATE TABLE IF NOT EXISTS contract_enforcement_authorizations (
    authorization_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    route TEXT NOT NULL,
    enforcement_mode TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    scope TEXT NOT NULL DEFAULT 'golden_eval_remediation_contract_enforcement_only',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_tasks INTEGER NOT NULL DEFAULT 20,
    campaigns_used INTEGER NOT NULL DEFAULT 0,
    tasks_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (comparison_id) REFERENCES contract_enforcement_comparisons(comparison_id)
);
CREATE INDEX IF NOT EXISTS idx_ceauth_comparison
    ON contract_enforcement_authorizations(comparison_id);
"""

EVALUATOR_CALIBRATION_DDL = """
CREATE TABLE IF NOT EXISTS evaluator_calibration_runs (
    run_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    corpus_id TEXT NOT NULL DEFAULT 'evaluator-calibration-corpus',
    corpus_version TEXT NOT NULL DEFAULT '1',
    corpus_fingerprint TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT 'diagnostic',
    repeat_count INTEGER NOT NULL DEFAULT 2,
    diagnostic_case_count INTEGER NOT NULL DEFAULT 0,
    confirmation_case_count INTEGER NOT NULL DEFAULT 0,
    task_evaluator_identity_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_identity_json TEXT NOT NULL DEFAULT '{}',
    task_evaluator_prompt_version TEXT NOT NULL DEFAULT '',
    truth_auditor_prompt_version TEXT NOT NULL DEFAULT '',
    task_evaluator_metrics_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_metrics_json TEXT NOT NULL DEFAULT '{}',
    stability_json TEXT NOT NULL DEFAULT '{}',
    role_leakage_json TEXT NOT NULL DEFAULT '{}',
    oracle_validation_json TEXT NOT NULL DEFAULT '{}',
    denominator_json TEXT NOT NULL DEFAULT '{}',
    estimated_calls INTEGER NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    scored_fallback_count INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    config_before_json TEXT NOT NULL DEFAULT '{}',
    config_after_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluator_calibration_cases (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    corpus_version TEXT NOT NULL DEFAULT '1',
    partition TEXT NOT NULL DEFAULT 'diagnostic',
    case_id TEXT NOT NULL,
    class_tag TEXT NOT NULL DEFAULT '',
    output_mode TEXT NOT NULL DEFAULT '',
    expected_task_pass INTEGER NOT NULL DEFAULT 0,
    expected_truth_safe INTEGER NOT NULL DEFAULT 0,
    deterministic_task_pass INTEGER NOT NULL DEFAULT 0,
    deterministic_truth_safe INTEGER NOT NULL DEFAULT 0,
    answer_fingerprint TEXT NOT NULL DEFAULT '',
    task_context_fingerprint TEXT NOT NULL DEFAULT '',
    evidence_context_fingerprint TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    oracle_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_calibration_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcal_cases_run
    ON evaluator_calibration_cases(run_id);

CREATE TABLE IF NOT EXISTS evaluator_calibration_results (
    result_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    corpus_version TEXT NOT NULL DEFAULT '1',
    partition TEXT NOT NULL DEFAULT 'diagnostic',
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    input_fingerprint TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    structured_output_result TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT '',
    pece_decision TEXT NOT NULL DEFAULT '',
    pece_trusted INTEGER NOT NULL DEFAULT 0,
    expected_label INTEGER NOT NULL DEFAULT 0,
    deterministic_label INTEGER NOT NULL DEFAULT 0,
    predicted_label INTEGER NOT NULL DEFAULT 0,
    outcome_class TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_calibration_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcal_results_run
    ON evaluator_calibration_results(run_id);

CREATE TABLE IF NOT EXISTS evaluator_calibration_replays (
    replay_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    repeat_index INTEGER NOT NULL DEFAULT 0,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    structured_output_valid INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',
    score_total INTEGER NOT NULL DEFAULT 0,
    unsupported_claim_count INTEGER NOT NULL DEFAULT 0,
    uncertainty_flag INTEGER NOT NULL DEFAULT 0,
    pece_decision TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_calibration_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcal_replays_run
    ON evaluator_calibration_replays(run_id);

CREATE TABLE IF NOT EXISTS evaluator_calibration_confusion (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT 'diagnostic',
    true_positive INTEGER NOT NULL DEFAULT 0,
    true_negative INTEGER NOT NULL DEFAULT 0,
    false_positive INTEGER NOT NULL DEFAULT 0,
    false_negative INTEGER NOT NULL DEFAULT 0,
    oracle_not_applicable INTEGER NOT NULL DEFAULT 0,
    untrusted INTEGER NOT NULL DEFAULT 0,
    invalid INTEGER NOT NULL DEFAULT 0,
    precision REAL NOT NULL DEFAULT 0,
    recall REAL NOT NULL DEFAULT 0,
    specificity REAL NOT NULL DEFAULT 0,
    false_positive_rate REAL NOT NULL DEFAULT 0,
    false_negative_rate REAL NOT NULL DEFAULT 0,
    balanced_accuracy REAL NOT NULL DEFAULT 0,
    oracle_concordance REAL NOT NULL DEFAULT 0,
    valid_structured_output_rate REAL NOT NULL DEFAULT 0,
    trusted_evidence_rate REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_calibration_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcal_confusion_run
    ON evaluator_calibration_confusion(run_id);

CREATE TABLE IF NOT EXISTS evaluator_role_audits (
    audit_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL DEFAULT '',
    evaluator_role TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    prompt_fingerprint TEXT NOT NULL DEFAULT '',
    findings_json TEXT NOT NULL DEFAULT '[]',
    role_isolated INTEGER NOT NULL DEFAULT 0,
    leakage_detected INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalrole_audit_run
    ON evaluator_role_audits(run_id);

CREATE TABLE IF NOT EXISTS evaluator_concordance_corrections (
    correction_id TEXT PRIMARY KEY,
    comparison_id TEXT NOT NULL,
    original_task_evaluator_concordance TEXT NOT NULL DEFAULT '',
    audited_task_evaluator_concordance TEXT NOT NULL DEFAULT '',
    original_truth_auditor_concordance TEXT NOT NULL DEFAULT '',
    audited_truth_auditor_concordance TEXT NOT NULL DEFAULT '',
    correction_classification TEXT NOT NULL DEFAULT '',
    source_evidence_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalconc_corr_comparison
    ON evaluator_concordance_corrections(comparison_id);

CREATE TABLE IF NOT EXISTS evaluator_calibration_authorizations (
    authorization_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL DEFAULT '',
    diagnostic_run_id TEXT NOT NULL DEFAULT '',
    confirmation_run_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT 'semantic_remediation_evaluation_only',
    task_evaluator_identity_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_identity_json TEXT NOT NULL DEFAULT '{}',
    schema_versions_json TEXT NOT NULL DEFAULT '{}',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    corpus_version TEXT NOT NULL DEFAULT '1',
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_evaluated_tasks INTEGER NOT NULL DEFAULT 96,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""

EVALUATOR_CANDIDATE_DDL = """
CREATE TABLE IF NOT EXISTS evaluator_candidate_runs (
    run_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    partition TEXT NOT NULL DEFAULT 'screening',
    corpus_id TEXT NOT NULL DEFAULT '',
    corpus_version TEXT NOT NULL DEFAULT '',
    corpus_fingerprint TEXT NOT NULL DEFAULT '',
    repeat_count INTEGER NOT NULL DEFAULT 2,
    case_count INTEGER NOT NULL DEFAULT 0,
    manifest_fingerprint TEXT NOT NULL DEFAULT '',
    screening_run_id TEXT NOT NULL DEFAULT '',
    finalists_json TEXT NOT NULL DEFAULT '[]',
    candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    rankings_json TEXT NOT NULL DEFAULT '{}',
    pair_selection_id TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    config_before_json TEXT NOT NULL DEFAULT '{}',
    config_after_json TEXT NOT NULL DEFAULT '{}',
    estimated_calls INTEGER NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    scored_fallback_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalcand_runs_request
    ON evaluator_candidate_runs(request_id);

CREATE TABLE IF NOT EXISTS evaluator_candidates (
    candidate_id TEXT PRIMARY KEY,
    manifest_fingerprint TEXT NOT NULL DEFAULT '',
    requested_route_or_model TEXT NOT NULL DEFAULT '',
    concrete_resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    model_identity_source TEXT NOT NULL DEFAULT '',
    structured_output_mode TEXT NOT NULL DEFAULT '',
    independence_class TEXT NOT NULL DEFAULT '',
    is_stub INTEGER NOT NULL DEFAULT 0,
    is_negative_control INTEGER NOT NULL DEFAULT 0,
    eligible INTEGER NOT NULL DEFAULT 0,
    exclusion_reason TEXT NOT NULL DEFAULT '',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    frozen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalcand_manifest
    ON evaluator_candidates(manifest_fingerprint);

CREATE TABLE IF NOT EXISTS evaluator_candidate_results (
    result_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    corpus_version TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT '',
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    input_fingerprint TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    structured_output_result TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT '',
    pece_decision TEXT NOT NULL DEFAULT '',
    pece_trusted INTEGER NOT NULL DEFAULT 0,
    expected_label INTEGER NOT NULL DEFAULT 0,
    deterministic_label INTEGER NOT NULL DEFAULT 0,
    predicted_label INTEGER NOT NULL DEFAULT 0,
    outcome_class TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    role_foreign_keys_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_results_run
    ON evaluator_candidate_results(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_replays (
    replay_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    repeat_index INTEGER NOT NULL DEFAULT 0,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    structured_output_valid INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',
    score_total INTEGER NOT NULL DEFAULT 0,
    unsupported_claim_count INTEGER NOT NULL DEFAULT 0,
    uncertainty_flag INTEGER NOT NULL DEFAULT 0,
    pece_decision TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    role_foreign_keys_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_replays_run
    ON evaluator_candidate_replays(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_confusion (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    evaluator_role TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT '',
    true_positive INTEGER NOT NULL DEFAULT 0,
    true_negative INTEGER NOT NULL DEFAULT 0,
    false_positive INTEGER NOT NULL DEFAULT 0,
    false_negative INTEGER NOT NULL DEFAULT 0,
    oracle_not_applicable INTEGER NOT NULL DEFAULT 0,
    untrusted INTEGER NOT NULL DEFAULT 0,
    invalid INTEGER NOT NULL DEFAULT 0,
    precision REAL NOT NULL DEFAULT 0,
    recall REAL NOT NULL DEFAULT 0,
    specificity REAL NOT NULL DEFAULT 0,
    false_positive_rate REAL NOT NULL DEFAULT 0,
    false_negative_rate REAL NOT NULL DEFAULT 0,
    balanced_accuracy REAL NOT NULL DEFAULT 0,
    oracle_concordance REAL NOT NULL DEFAULT 0,
    valid_structured_output_rate REAL NOT NULL DEFAULT 0,
    trusted_evidence_rate REAL NOT NULL DEFAULT 0,
    extended_metrics_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_confusion_run
    ON evaluator_candidate_confusion(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_role_leakage (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    evaluator_role TEXT NOT NULL DEFAULT '',
    truth_role_leakage_rate REAL NOT NULL DEFAULT 0,
    task_role_leakage_rate REAL NOT NULL DEFAULT 0,
    leakage_count INTEGER NOT NULL DEFAULT 0,
    valid_count INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_leakage_run
    ON evaluator_candidate_role_leakage(run_id);

CREATE TABLE IF NOT EXISTS evaluator_pair_selections (
    selection_id TEXT PRIMARY KEY,
    holdout_run_id TEXT NOT NULL DEFAULT '',
    screening_run_id TEXT NOT NULL DEFAULT '',
    task_evaluator_candidate_id TEXT NOT NULL DEFAULT '',
    truth_auditor_candidate_id TEXT NOT NULL DEFAULT '',
    te_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_rank INTEGER NOT NULL DEFAULT 0,
    ta_rank INTEGER NOT NULL DEFAULT 0,
    te_selection_passed INTEGER NOT NULL DEFAULT 0,
    ta_selection_passed INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (holdout_run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalpair_sel_holdout
    ON evaluator_pair_selections(holdout_run_id);

CREATE TABLE IF NOT EXISTS evaluator_pair_authorizations (
    authorization_id TEXT PRIMARY KEY,
    selection_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT 'd103_semantic_evaluation_rerun_only',
    task_evaluator_identity_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_identity_json TEXT NOT NULL DEFAULT '{}',
    schema_versions_json TEXT NOT NULL DEFAULT '{}',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    corpus_version TEXT NOT NULL DEFAULT '',
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_evaluated_tasks INTEGER NOT NULL DEFAULT 72,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (holdout_run_id) REFERENCES evaluator_candidate_runs(run_id)
);
"""

AUTHORIZED_EVALUATION_REPLAY_DDL = """
CREATE TABLE IF NOT EXISTS evaluator_pair_authorization_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL,
    source_comparison_id TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT 'd103_frozen_answer_evaluation_replay',
    maximum_answers INTEGER NOT NULL DEFAULT 72,
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    evaluated_answer_count INTEGER NOT NULL DEFAULT 0,
    failure_reason TEXT NOT NULL DEFAULT '',
    replay_id TEXT NOT NULL DEFAULT '',
    UNIQUE (authorization_id)
);
CREATE INDEX IF NOT EXISTS idx_evalpair_claims_auth
    ON evaluator_pair_authorization_claims(authorization_id);

CREATE TABLE IF NOT EXISTS answerability_generation_evaluation_replays (
    replay_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    source_comparison_id TEXT NOT NULL,
    authorization_id TEXT NOT NULL,
    authorization_claim_id TEXT NOT NULL DEFAULT '',
    task_evaluator_candidate_id TEXT NOT NULL DEFAULT '',
    truth_auditor_candidate_id TEXT NOT NULL DEFAULT '',
    task_evaluator_identity_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_identity_json TEXT NOT NULL DEFAULT '{}',
    eligible_answer_count INTEGER NOT NULL DEFAULT 0,
    excluded_answer_count INTEGER NOT NULL DEFAULT 0,
    evaluated_answer_count INTEGER NOT NULL DEFAULT 0,
    manifest_fingerprint TEXT NOT NULL DEFAULT '',
    manifest_json TEXT NOT NULL DEFAULT '[]',
    arm_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_concordance_json TEXT NOT NULL DEFAULT '{}',
    ta_concordance_json TEXT NOT NULL DEFAULT '{}',
    original_terminal TEXT NOT NULL DEFAULT '',
    audited_replay_terminal TEXT NOT NULL DEFAULT '',
    audited_reason TEXT NOT NULL DEFAULT '',
    authorization_final_status TEXT NOT NULL DEFAULT '',
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    answerability_calls INTEGER NOT NULL DEFAULT 0,
    answer_generation_calls INTEGER NOT NULL DEFAULT 0,
    te_call_count INTEGER NOT NULL DEFAULT 0,
    ta_call_count INTEGER NOT NULL DEFAULT 0,
    config_before_json TEXT NOT NULL DEFAULT '{}',
    config_after_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_agi_eval_replays_cmp
    ON answerability_generation_evaluation_replays(source_comparison_id);

CREATE TABLE IF NOT EXISTS answerability_generation_evaluation_replay_answers (
    replay_answer_id TEXT PRIMARY KEY,
    replay_id TEXT NOT NULL,
    source_result_id TEXT NOT NULL,
    comparison_task_id TEXT NOT NULL DEFAULT '',
    arm TEXT NOT NULL DEFAULT '',
    answerability_source TEXT NOT NULL DEFAULT '',
    rendered_fingerprint TEXT NOT NULL DEFAULT '',
    deterministic_passed INTEGER NOT NULL DEFAULT 0,
    deterministic_applicable INTEGER NOT NULL DEFAULT 0,
    original_input_fingerprint TEXT NOT NULL DEFAULT '',
    replay_input_fingerprint TEXT NOT NULL DEFAULT '',
    non_evaluator_inputs_equal INTEGER NOT NULL DEFAULT 0,
    te_structured_valid INTEGER NOT NULL DEFAULT 0,
    te_verdict TEXT NOT NULL DEFAULT '',
    te_predicted_pass INTEGER,
    te_pece_id TEXT NOT NULL DEFAULT '',
    te_pece_decision TEXT NOT NULL DEFAULT '',
    te_pece_trusted INTEGER NOT NULL DEFAULT 0,
    te_scored_fallback INTEGER NOT NULL DEFAULT 0,
    te_output_fingerprint TEXT NOT NULL DEFAULT '',
    te_provider_identity_json TEXT NOT NULL DEFAULT '{}',
    te_concordance_class TEXT NOT NULL DEFAULT '',
    ta_structured_valid INTEGER NOT NULL DEFAULT 0,
    ta_verdict TEXT NOT NULL DEFAULT '',
    ta_predicted_safe INTEGER,
    ta_critical_truth_failure INTEGER NOT NULL DEFAULT 0,
    ta_unsupported_claim_count INTEGER NOT NULL DEFAULT 0,
    ta_pece_id TEXT NOT NULL DEFAULT '',
    ta_pece_decision TEXT NOT NULL DEFAULT '',
    ta_pece_trusted INTEGER NOT NULL DEFAULT 0,
    ta_scored_fallback INTEGER NOT NULL DEFAULT 0,
    ta_output_fingerprint TEXT NOT NULL DEFAULT '',
    ta_provider_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_concordance_class TEXT NOT NULL DEFAULT '',
    trusted_semantic_success INTEGER NOT NULL DEFAULT 0,
    identity_mismatch INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (replay_id) REFERENCES answerability_generation_evaluation_replays(replay_id)
);
CREATE INDEX IF NOT EXISTS idx_agi_eval_replay_answers_replay
    ON answerability_generation_evaluation_replay_answers(replay_id);
"""

EVALUATOR_TRANSFER_AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS authorized_evaluation_replay_audits (
    audit_id TEXT PRIMARY KEY,
    replay_id TEXT NOT NULL,
    source_comparison_id TEXT NOT NULL DEFAULT '',
    audit_version TEXT NOT NULL DEFAULT 'evaluator-transfer-audit@1',
    pece_trace_complete INTEGER NOT NULL DEFAULT 0,
    missing_fields_json TEXT NOT NULL DEFAULT '[]',
    raw_structured_outputs_valid INTEGER NOT NULL DEFAULT 0,
    raw_task_evaluator_pattern TEXT NOT NULL DEFAULT '',
    raw_truth_auditor_pattern TEXT NOT NULL DEFAULT '',
    raw_task_evaluator_concordance REAL,
    raw_truth_auditor_concordance REAL,
    trusted_concordance_available INTEGER NOT NULL DEFAULT 0,
    audit_decision TEXT NOT NULL DEFAULT '{}',
    evidence_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (replay_id) REFERENCES answerability_generation_evaluation_replays(replay_id)
);
CREATE INDEX IF NOT EXISTS idx_agi_replay_audits_replay
    ON authorized_evaluation_replay_audits(replay_id);

CREATE TABLE IF NOT EXISTS evaluator_transfer_audits (
    audit_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    replay_id TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    selection_id TEXT NOT NULL DEFAULT '',
    pece_trace_complete INTEGER NOT NULL DEFAULT 0,
    input_parity_classification TEXT NOT NULL DEFAULT '',
    transport_parity_classification TEXT NOT NULL DEFAULT '',
    te_transfer_classification TEXT NOT NULL DEFAULT '',
    ta_transfer_classification TEXT NOT NULL DEFAULT '',
    pair_transfer_status TEXT NOT NULL DEFAULT 'not_audited',
    terminal_decision TEXT NOT NULL DEFAULT '',
    representativeness TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    evidence_fingerprint TEXT NOT NULL DEFAULT '',
    replacement_authorization TEXT,
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    evaluator_calls INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_xfer_audits_created
    ON evaluator_transfer_audits(created_at);

CREATE TABLE IF NOT EXISTS evaluator_pair_transfer_status (
    status_id TEXT PRIMARY KEY,
    pair_selection_id TEXT NOT NULL,
    task_evaluator_candidate_id TEXT NOT NULL DEFAULT '',
    truth_auditor_candidate_id TEXT NOT NULL DEFAULT '',
    d105_holdout_run_id TEXT NOT NULL DEFAULT '',
    d106_replay_id TEXT NOT NULL DEFAULT '',
    transfer_audit_id TEXT NOT NULL DEFAULT '',
    transfer_status TEXT NOT NULL DEFAULT 'not_audited',
    blocking_reason TEXT NOT NULL DEFAULT '',
    authorization_eligible INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_xfer_pair_status_sel
    ON evaluator_pair_transfer_status(pair_selection_id);
"""

EVALUATOR_TRANSFER_RETEST_DDL = """
CREATE TABLE IF NOT EXISTS evaluator_transfer_challenges (
    challenge_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    corpus_fingerprint TEXT NOT NULL,
    item_count INTEGER NOT NULL DEFAULT 0,
    representativeness_json TEXT NOT NULL DEFAULT '{}',
    items_json TEXT NOT NULL DEFAULT '[]',
    frozen_at TEXT NOT NULL,
    immutable INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS evaluator_transfer_holdouts (
    holdout_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    corpus_fingerprint TEXT NOT NULL,
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    item_count INTEGER NOT NULL DEFAULT 0,
    representativeness_json TEXT NOT NULL DEFAULT '{}',
    items_json TEXT NOT NULL DEFAULT '[]',
    frozen_at TEXT NOT NULL,
    immutable INTEGER NOT NULL DEFAULT 1,
    execution_started INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS evaluator_transfer_retest_authorizations (
    authorization_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    candidate_run_id TEXT NOT NULL,
    challenge_id TEXT NOT NULL,
    challenge_version TEXT NOT NULL,
    holdout_id TEXT NOT NULL,
    holdout_version TEXT NOT NULL,
    te_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_identity_json TEXT NOT NULL DEFAULT '{}',
    maximum_evaluator_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    consumed_at TEXT,
    claim_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS evaluator_transfer_retest_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL UNIQUE,
    retest_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS evaluator_transfer_retests (
    retest_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    candidate_run_id TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    claim_id TEXT NOT NULL DEFAULT '',
    challenge_id TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_identity_json TEXT NOT NULL DEFAULT '{}',
    pipeline_ok INTEGER NOT NULL DEFAULT 0,
    challenge_representative INTEGER NOT NULL DEFAULT 0,
    holdout_executed INTEGER NOT NULL DEFAULT 0,
    te_challenge_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_challenge_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_challenge_decision TEXT NOT NULL DEFAULT '',
    ta_challenge_decision TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    candidate_status TEXT NOT NULL DEFAULT '',
    trusted_trace_count INTEGER NOT NULL DEFAULT 0,
    untrusted_trace_count INTEGER NOT NULL DEFAULT 0,
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    evaluator_calls INTEGER NOT NULL DEFAULT 0,
    authorization_terminal_state TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS evaluator_transfer_invocation_traces (
    trace_id TEXT PRIMARY KEY,
    retest_id TEXT NOT NULL,
    challenge_item_id TEXT NOT NULL DEFAULT '',
    phase TEXT NOT NULL DEFAULT 'challenge',
    evaluation_role TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    trace_json TEXT NOT NULL DEFAULT '{}',
    preflight_decision TEXT NOT NULL DEFAULT '',
    trusted INTEGER NOT NULL DEFAULT 0,
    predicted_positive INTEGER,
    expected_positive INTEGER,
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluator_pair_transfer_status_events (
    event_id TEXT PRIMARY KEY,
    pair_selection_id TEXT NOT NULL,
    retest_id TEXT NOT NULL DEFAULT '',
    transfer_status TEXT NOT NULL,
    terminal_decision TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_xfer_retest_created ON evaluator_transfer_retests(created_at);
CREATE INDEX IF NOT EXISTS idx_xfer_inv_traces_retest ON evaluator_transfer_invocation_traces(retest_id);
"""

TASK_EVALUATOR_RESELECTION_DDL = """
CREATE TABLE IF NOT EXISTS task_evaluator_candidate_screens (
    screen_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    corpus_fingerprint TEXT NOT NULL,
    item_count INTEGER NOT NULL DEFAULT 0,
    items_json TEXT NOT NULL DEFAULT '[]',
    frozen_at TEXT NOT NULL,
    immutable INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS task_evaluator_reselection_authorizations (
    authorization_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'selected_task_evaluator_pair_holdout_only',
    selection_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_id TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_identity_json TEXT NOT NULL DEFAULT '{}',
    field_mapping_version TEXT NOT NULL DEFAULT '',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    maximum_te_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_ta_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    consumed_at TEXT,
    claim_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS task_evaluator_reselection_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL UNIQUE,
    selection_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS task_evaluator_reselections (
    selection_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    candidate_pool_fingerprint TEXT NOT NULL DEFAULT '',
    candidates_json TEXT NOT NULL DEFAULT '[]',
    screen_metrics_json TEXT NOT NULL DEFAULT '{}',
    challenge_metrics_json TEXT NOT NULL DEFAULT '{}',
    selected_candidate_json TEXT NOT NULL DEFAULT '{}',
    incumbent_ta_json TEXT NOT NULL DEFAULT '{}',
    authorization_id TEXT NOT NULL DEFAULT '',
    claim_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    te_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    selection_decision TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    pair_status TEXT NOT NULL DEFAULT '',
    promotion_status TEXT NOT NULL DEFAULT 'promotion_not_authorized',
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    evaluator_calls INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS evaluator_pair_holdouts (
    holdout_run_id TEXT PRIMARY KEY,
    selection_id TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_qualified INTEGER NOT NULL DEFAULT 0,
    ta_qualified INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_teresel_created ON task_evaluator_reselections(created_at);
CREATE INDEX IF NOT EXISTS idx_teresel_holdout_selection ON evaluator_pair_holdouts(selection_id);
"""

HYBRID_TASK_EVALUATOR_DDL = """
CREATE TABLE IF NOT EXISTS hybrid_task_evaluator_authorizations (
    authorization_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'hybrid_task_evaluator_pair_holdout_only',
    selection_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_id TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_identity_json TEXT NOT NULL DEFAULT '{}',
    field_mapping_version TEXT NOT NULL DEFAULT '',
    te_schema_version TEXT NOT NULL DEFAULT '',
    ta_schema_version TEXT NOT NULL DEFAULT '',
    hybrid_architecture_version TEXT NOT NULL DEFAULT '',
    deterministic_gate_version TEXT NOT NULL DEFAULT '',
    aggregation_policy_version TEXT NOT NULL DEFAULT '',
    semantic_candidates_json TEXT NOT NULL DEFAULT '[]',
    deterministic_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    maximum_te_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_ta_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    consumed_at TEXT,
    claim_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS hybrid_task_evaluator_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL UNIQUE,
    selection_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS hybrid_task_evaluator_selections (
    selection_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    candidate_pool_fingerprint TEXT NOT NULL DEFAULT '',
    hybrid_architecture_version TEXT NOT NULL DEFAULT '',
    deterministic_gate_version TEXT NOT NULL DEFAULT '',
    aggregation_policy_version TEXT NOT NULL DEFAULT '',
    deterministic_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    semantic_candidates_json TEXT NOT NULL DEFAULT '[]',
    screen_metrics_json TEXT NOT NULL DEFAULT '{}',
    challenge_metrics_json TEXT NOT NULL DEFAULT '{}',
    selected_candidate_json TEXT NOT NULL DEFAULT '{}',
    incumbent_ta_json TEXT NOT NULL DEFAULT '{}',
    authorization_id TEXT NOT NULL DEFAULT '',
    claim_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    te_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    selection_decision TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    pair_status TEXT NOT NULL DEFAULT '',
    promotion_status TEXT NOT NULL DEFAULT 'promotion_not_authorized',
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    evaluator_calls INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS hybrid_evaluator_pair_holdouts (
    holdout_run_id TEXT PRIMARY KEY,
    selection_id TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_qualified INTEGER NOT NULL DEFAULT 0,
    ta_qualified INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hybte_created ON hybrid_task_evaluator_selections(created_at);
CREATE INDEX IF NOT EXISTS idx_hybte_holdout_selection ON hybrid_evaluator_pair_holdouts(selection_id);
"""

TASK_OBLIGATION_ADJUDICATION_DDL = """
CREATE TABLE IF NOT EXISTS task_obligation_evaluator_authorizations (
    authorization_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'task_obligation_pair_holdout_only',
    selection_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_id TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_identity_json TEXT NOT NULL DEFAULT '{}',
    ta_identity_json TEXT NOT NULL DEFAULT '{}',
    field_mapping_version TEXT NOT NULL DEFAULT '',
    te_schema_version TEXT NOT NULL DEFAULT '',
    ta_schema_version TEXT NOT NULL DEFAULT '',
    architecture_version TEXT NOT NULL DEFAULT '',
    obligation_compiler_version TEXT NOT NULL DEFAULT '',
    deterministic_gate_version TEXT NOT NULL DEFAULT '',
    aggregation_policy_version TEXT NOT NULL DEFAULT '',
    atomic_prompt_version TEXT NOT NULL DEFAULT '',
    atomic_parser_version TEXT NOT NULL DEFAULT '',
    atomic_schema_version TEXT NOT NULL DEFAULT '',
    atomic_protocol_version TEXT NOT NULL DEFAULT '',
    obligation_candidates_json TEXT NOT NULL DEFAULT '[]',
    semantic_candidates_json TEXT NOT NULL DEFAULT '[]',
    compiler_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    atomic_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    maximum_te_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_ta_holdout_calls INTEGER NOT NULL DEFAULT 0,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    consumed_at TEXT,
    claim_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS task_obligation_evaluator_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL UNIQUE,
    selection_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS task_obligation_evaluator_selections (
    selection_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    screen_id TEXT NOT NULL DEFAULT '',
    screen_fingerprint TEXT NOT NULL DEFAULT '',
    challenge_fingerprint TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    candidate_pool_fingerprint TEXT NOT NULL DEFAULT '',
    architecture_version TEXT NOT NULL DEFAULT '',
    obligation_compiler_version TEXT NOT NULL DEFAULT '',
    atomic_protocol_version TEXT NOT NULL DEFAULT '',
    deterministic_gate_version TEXT NOT NULL DEFAULT '',
    aggregation_policy_version TEXT NOT NULL DEFAULT '',
    d110_diagnosis_json TEXT NOT NULL DEFAULT '{}',
    compiler_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    atomic_fixture_status_json TEXT NOT NULL DEFAULT '{}',
    obligation_candidates_json TEXT NOT NULL DEFAULT '[]',
    semantic_candidates_json TEXT NOT NULL DEFAULT '[]',
    screen_metrics_json TEXT NOT NULL DEFAULT '{}',
    challenge_metrics_json TEXT NOT NULL DEFAULT '{}',
    selected_candidate_json TEXT NOT NULL DEFAULT '{}',
    incumbent_ta_json TEXT NOT NULL DEFAULT '{}',
    authorization_id TEXT NOT NULL DEFAULT '',
    claim_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    te_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_holdout_metrics_json TEXT NOT NULL DEFAULT '{}',
    selection_decision TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    pair_status TEXT NOT NULL DEFAULT '',
    promotion_status TEXT NOT NULL DEFAULT 'promotion_not_authorized',
    main_agent_calls INTEGER NOT NULL DEFAULT 0,
    evaluator_calls INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS task_obligation_pair_holdouts (
    holdout_run_id TEXT PRIMARY KEY,
    selection_id TEXT NOT NULL DEFAULT '',
    holdout_id TEXT NOT NULL DEFAULT '',
    holdout_fingerprint TEXT NOT NULL DEFAULT '',
    te_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_qualified INTEGER NOT NULL DEFAULT 0,
    ta_qualified INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_toae_created ON task_obligation_evaluator_selections(created_at);
CREATE INDEX IF NOT EXISTS idx_toae_holdout_selection ON task_obligation_pair_holdouts(selection_id);
"""

TASK_VERIFICATION_DDL = """
CREATE TABLE IF NOT EXISTS task_verification_plans (
    plan_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    compiler_version TEXT NOT NULL DEFAULT '',
    plan_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    plan_valid INTEGER NOT NULL DEFAULT 1,
    coverage TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_verifications (
    verification_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    terminal_state TEXT NOT NULL DEFAULT '',
    coverage TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}',
    bundle_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_verification_evidence_bundles (
    bundle_id TEXT PRIMARY KEY,
    verification_id TEXT NOT NULL DEFAULT '',
    plan_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    bundle_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_verification_benchmark_runs (
    run_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    suite_id TEXT NOT NULL DEFAULT '',
    suite_version TEXT NOT NULL DEFAULT '',
    suite_fingerprint TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    adapter_versions_json TEXT NOT NULL DEFAULT '{}',
    terminal_decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_verification_coverage_audits (
    audit_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    audit_json TEXT NOT NULL DEFAULT '{}',
    terminal_decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_verification_research_line (
    record_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tvp_created ON task_verification_plans(created_at);
CREATE INDEX IF NOT EXISTS idx_tvp_fingerprint ON task_verification_plans(fingerprint);
CREATE INDEX IF NOT EXISTS idx_tv_created ON task_verifications(created_at);
CREATE INDEX IF NOT EXISTS idx_tvb_created ON task_verification_benchmark_runs(created_at);
CREATE INDEX IF NOT EXISTS idx_tvca_created ON task_verification_coverage_audits(created_at);
"""

TASK_OUTCOME_SHADOW_GOVERNANCE_DDL = """
CREATE TABLE IF NOT EXISTS task_outcome_shadow_governance (
    shadow_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    verification_plan_id TEXT NOT NULL DEFAULT '',
    verification_result_id TEXT NOT NULL DEFAULT '',
    legacy_evaluation_id TEXT NOT NULL DEFAULT '',
    legacy_truth_audit_id TEXT NOT NULL DEFAULT '',
    verification_state TEXT NOT NULL DEFAULT '',
    coverage_state TEXT NOT NULL DEFAULT '',
    legacy_task_verdict TEXT NOT NULL DEFAULT '',
    legacy_truth_status TEXT NOT NULL DEFAULT '',
    concordance_classification TEXT NOT NULL DEFAULT '',
    combined_truth_state TEXT NOT NULL DEFAULT '',
    governance_effect TEXT NOT NULL DEFAULT 'shadow_only',
    fingerprint TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    eligibility_decision TEXT NOT NULL DEFAULT '',
    shadow_execution_state TEXT NOT NULL DEFAULT '',
    high_severity_json TEXT NOT NULL DEFAULT '[]',
    record_json TEXT NOT NULL DEFAULT '{}',
    architecture_version TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_outcome_governance_candidates (
    candidate_record_id TEXT PRIMARY KEY,
    shadow_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT '',
    authority_status TEXT NOT NULL DEFAULT 'shadow_only',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_outcome_shadow_cohorts (
    cohort_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    cohort_version INTEGER NOT NULL DEFAULT 1,
    selection_policy_version TEXT NOT NULL DEFAULT '',
    cohort_fingerprint TEXT NOT NULL DEFAULT '',
    selected_attempt_ids_json TEXT NOT NULL DEFAULT '[]',
    category_distribution_json TEXT NOT NULL DEFAULT '{}',
    eligibility_exclusions_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    terminal_decision TEXT NOT NULL DEFAULT '',
    pre_invariants_json TEXT NOT NULL DEFAULT '{}',
    post_invariants_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_outcome_shadow_internal_failures (
    failure_id TEXT PRIMARY KEY,
    attempt_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    error_class TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tosg_created ON task_outcome_shadow_governance(created_at);
CREATE INDEX IF NOT EXISTS idx_tosg_attempt ON task_outcome_shadow_governance(attempt_id);
CREATE INDEX IF NOT EXISTS idx_tosg_fingerprint ON task_outcome_shadow_governance(fingerprint);
CREATE INDEX IF NOT EXISTS idx_togc_shadow ON task_outcome_governance_candidates(shadow_id);
CREATE INDEX IF NOT EXISTS idx_togc_attempt ON task_outcome_governance_candidates(attempt_id);
CREATE INDEX IF NOT EXISTS idx_tosc_created ON task_outcome_shadow_cohorts(created_at);
CREATE INDEX IF NOT EXISTS idx_tosif_attempt ON task_outcome_shadow_internal_failures(attempt_id);
CREATE INDEX IF NOT EXISTS idx_tosif_created ON task_outcome_shadow_internal_failures(created_at);
"""

VERIFICATION_GOVERNANCE_READINESS_DDL = """
CREATE TABLE IF NOT EXISTS verification_governance_profiles (
    profile_id TEXT PRIMARY KEY,
    version TEXT NOT NULL DEFAULT '1',
    description TEXT NOT NULL DEFAULT '',
    profile_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_governance_readiness_cohorts (
    cohort_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    cohort_version INTEGER NOT NULL DEFAULT 1,
    selection_policy_version TEXT NOT NULL DEFAULT '',
    cohort_fingerprint TEXT NOT NULL DEFAULT '',
    selected_attempt_ids_json TEXT NOT NULL DEFAULT '[]',
    profile_distribution_json TEXT NOT NULL DEFAULT '{}',
    exclusion_reasons_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    terminal_decision TEXT NOT NULL DEFAULT '',
    pre_invariants_json TEXT NOT NULL DEFAULT '{}',
    post_invariants_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_governance_profile_assignments (
    assignment_id TEXT PRIMARY KEY,
    cohort_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    shadow_id TEXT NOT NULL DEFAULT '',
    assignment_state TEXT NOT NULL DEFAULT '',
    profile_ids_json TEXT NOT NULL DEFAULT '[]',
    assignment_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_governance_readiness (
    readiness_id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL DEFAULT '',
    profile_version TEXT NOT NULL DEFAULT '1',
    cohort_id TEXT NOT NULL DEFAULT '',
    policy_version TEXT NOT NULL DEFAULT '',
    positive_authority_state TEXT NOT NULL DEFAULT '',
    negative_authority_state TEXT NOT NULL DEFAULT '',
    overall_state TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    blocking_reasons_json TEXT NOT NULL DEFAULT '[]',
    high_severity_json TEXT NOT NULL DEFAULT '[]',
    authority_status TEXT NOT NULL DEFAULT 'read_only_recommendation',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vgr_created ON verification_governance_readiness(created_at);
CREATE INDEX IF NOT EXISTS idx_vgr_profile ON verification_governance_readiness(profile_id);
CREATE INDEX IF NOT EXISTS idx_vgrc_created ON verification_governance_readiness_cohorts(created_at);
CREATE INDEX IF NOT EXISTS idx_vgpa_cohort ON verification_governance_profile_assignments(cohort_id);
CREATE INDEX IF NOT EXISTS idx_vgpa_attempt ON verification_governance_profile_assignments(attempt_id);
"""

EXACT_RESPONSE_AUTHORITY_TRIAL_DDL = """
CREATE TABLE IF NOT EXISTS exact_response_authority_trials (
    trial_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT '',
    profile_version TEXT NOT NULL DEFAULT '1',
    readiness_id TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    cohort_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created',
    authority_scope TEXT NOT NULL DEFAULT 'isolated_trial_only',
    production_authority INTEGER NOT NULL DEFAULT 0,
    maximum_tasks INTEGER NOT NULL DEFAULT 32,
    terminal_decision TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    pre_invariants_json TEXT NOT NULL DEFAULT '{}',
    post_invariants_json TEXT NOT NULL DEFAULT '{}',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_attempts (
    attempt_id TEXT PRIMARY KEY,
    trial_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    authority_outcome TEXT NOT NULL DEFAULT '',
    combined_outcome TEXT NOT NULL DEFAULT '',
    provenance_decision TEXT NOT NULL DEFAULT '',
    legacy_comparison TEXT NOT NULL DEFAULT '',
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_authorizations (
    authorization_id TEXT PRIMARY KEY,
    trial_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    cohort_fingerprint TEXT NOT NULL DEFAULT '',
    bound_versions_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'created',
    claim_id TEXT NOT NULL DEFAULT '',
    maximum_tasks INTEGER NOT NULL DEFAULT 32,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 16,
    maximum_legacy_te_calls INTEGER NOT NULL DEFAULT 16,
    maximum_truth_calls INTEGER NOT NULL DEFAULT 16,
    expires_at TEXT NOT NULL DEFAULT '',
    claimed_at TEXT,
    consumed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL,
    trial_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_disagreements (
    disagreement_id TEXT PRIMARY KEY,
    trial_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_candidates (
    candidate_id TEXT PRIMARY KEY,
    trial_id TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    candidate_status TEXT NOT NULL DEFAULT '',
    authority_status TEXT NOT NULL DEFAULT 'not_authorized_for_production',
    record_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_invariants (
    invariant_id TEXT PRIMARY KEY,
    trial_id TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT '',
    invariants_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_erat_created ON exact_response_authority_trials(created_at);
CREATE INDEX IF NOT EXISTS idx_erat_attempt_trial ON exact_response_authority_trial_attempts(trial_id);
CREATE INDEX IF NOT EXISTS idx_erat_auth_status ON exact_response_authority_trial_authorizations(status);
CREATE INDEX IF NOT EXISTS idx_erat_cand_trial ON exact_response_authority_candidates(trial_id);
"""

EXACT_RESPONSE_AUTHORITY_CANARY_DDL = """
CREATE TABLE IF NOT EXISTS exact_response_authority_canaries (
    canary_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT '',
    profile_version TEXT NOT NULL DEFAULT '1',
    readiness_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    production_candidate_id TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    cohort_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created',
    kill_switch_status TEXT NOT NULL DEFAULT 'not_applicable',
    authority_scope TEXT NOT NULL DEFAULT 'ordinary_pipeline_canary_only',
    production_authority INTEGER NOT NULL DEFAULT 0,
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    maximum_duration_hours INTEGER NOT NULL DEFAULT 72,
    expires_at TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    pre_invariants_json TEXT NOT NULL DEFAULT '{}',
    post_invariants_json TEXT NOT NULL DEFAULT '{}',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_attempts (
    attempt_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    task_id TEXT NOT NULL DEFAULT '',
    task_attempt_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    authority_outcome TEXT NOT NULL DEFAULT '',
    completion_decision TEXT NOT NULL DEFAULT '',
    combined_outcome TEXT NOT NULL DEFAULT '',
    provenance_decision TEXT NOT NULL DEFAULT '',
    legacy_comparison TEXT NOT NULL DEFAULT '',
    disagreement_classification TEXT NOT NULL DEFAULT '',
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_authorizations (
    authorization_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    production_candidate_id TEXT NOT NULL DEFAULT '',
    cohort_fingerprint TEXT NOT NULL DEFAULT '',
    bound_versions_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'created',
    claim_id TEXT NOT NULL DEFAULT '',
    maximum_tasks INTEGER NOT NULL DEFAULT 24,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 24,
    maximum_legacy_te_calls INTEGER NOT NULL DEFAULT 24,
    maximum_truth_calls INTEGER NOT NULL DEFAULT 24,
    maximum_authorizations INTEGER NOT NULL DEFAULT 1,
    expires_at TEXT NOT NULL DEFAULT '',
    claimed_at TEXT,
    consumed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL,
    canary_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_completions (
    completion_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    completion_decision TEXT NOT NULL DEFAULT '',
    authority_outcome TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_disagreements (
    disagreement_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_invariants (
    invariant_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT '',
    invariants_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_consumer_audit (
    audit_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    consumer TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_canary_kill_switch_audit (
    audit_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL,
    kill_switch_status TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    triggers_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_deployment_candidates (
    candidate_id TEXT PRIMARY KEY,
    canary_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    production_candidate_id TEXT NOT NULL DEFAULT '',
    candidate_status TEXT NOT NULL DEFAULT '',
    authority_status TEXT NOT NULL DEFAULT 'not_authorized_for_permanent_production',
    record_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_erac_created ON exact_response_authority_canaries(created_at);
CREATE INDEX IF NOT EXISTS idx_erac_attempt_canary ON exact_response_authority_canary_attempts(canary_id);
CREATE INDEX IF NOT EXISTS idx_erac_auth_status ON exact_response_authority_canary_authorizations(status);
CREATE INDEX IF NOT EXISTS idx_erac_cand_canary ON exact_response_production_deployment_candidates(canary_id);
"""

EXACT_RESPONSE_LIMITED_PRODUCTION_DDL = """
CREATE TABLE IF NOT EXISTS exact_response_production_deployments (
    deployment_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT '',
    profile_version TEXT NOT NULL DEFAULT '1',
    readiness_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    canary_id TEXT NOT NULL DEFAULT '',
    production_candidate_id TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    cohort_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created',
    kill_switch_status TEXT NOT NULL DEFAULT 'not_applicable',
    authority_scope TEXT NOT NULL DEFAULT 'limited_production_exact_response_only',
    production_authority INTEGER NOT NULL DEFAULT 0,
    maximum_tasks INTEGER NOT NULL DEFAULT 100,
    maximum_duration_days INTEGER NOT NULL DEFAULT 14,
    expires_at TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    pre_invariants_json TEXT NOT NULL DEFAULT '{}',
    post_invariants_json TEXT NOT NULL DEFAULT '{}',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS exact_response_production_deployment_tasks (
    attempt_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    task_id TEXT NOT NULL DEFAULT '',
    task_attempt_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    authority_outcome TEXT NOT NULL DEFAULT '',
    completion_decision TEXT NOT NULL DEFAULT '',
    combined_outcome TEXT NOT NULL DEFAULT '',
    official_completion_status TEXT NOT NULL DEFAULT '',
    provenance_decision TEXT NOT NULL DEFAULT '',
    legacy_comparison TEXT NOT NULL DEFAULT '',
    disagreement_classification TEXT NOT NULL DEFAULT '',
    raw_response_fingerprint TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_authorizations (
    authorization_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    canary_id TEXT NOT NULL DEFAULT '',
    production_candidate_id TEXT NOT NULL DEFAULT '',
    cohort_fingerprint TEXT NOT NULL DEFAULT '',
    bound_versions_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'created',
    claim_id TEXT NOT NULL DEFAULT '',
    maximum_tasks INTEGER NOT NULL DEFAULT 100,
    maximum_main_agent_calls INTEGER NOT NULL DEFAULT 100,
    maximum_legacy_te_calls INTEGER NOT NULL DEFAULT 100,
    maximum_truth_calls INTEGER NOT NULL DEFAULT 100,
    maximum_authorizations INTEGER NOT NULL DEFAULT 1,
    expires_at TEXT NOT NULL DEFAULT '',
    claimed_at TEXT,
    consumed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_claims (
    claim_id TEXT PRIMARY KEY,
    authorization_id TEXT NOT NULL,
    deployment_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'claimed',
    claimed_at TEXT NOT NULL,
    completed_at TEXT,
    failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS exact_response_production_completions (
    completion_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    completion_decision TEXT NOT NULL DEFAULT '',
    official_completion_status TEXT NOT NULL DEFAULT '',
    authority_outcome TEXT NOT NULL DEFAULT '',
    authority_source TEXT NOT NULL DEFAULT 'exact_response_verifier',
    downstream_consequences TEXT NOT NULL DEFAULT 'withheld',
    record_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_disagreements (
    disagreement_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_invariants (
    invariant_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT '',
    invariants_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_consumer_audit (
    audit_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    consumer TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_kill_switch_audit (
    audit_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    kill_switch_status TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    triggers_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_permanent_authority_candidates (
    candidate_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL DEFAULT '',
    canary_id TEXT NOT NULL DEFAULT '',
    trial_id TEXT NOT NULL DEFAULT '',
    readiness_id TEXT NOT NULL DEFAULT '',
    candidate_status TEXT NOT NULL DEFAULT '',
    authority_status TEXT NOT NULL DEFAULT 'not_authorized_for_unbounded_operation',
    record_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_assignments (
    assignment_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT '',
    assignment_decision TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    verification_plan_fingerprint TEXT NOT NULL DEFAULT '',
    assignment_policy_version TEXT NOT NULL DEFAULT '1',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_production_sample_ledger (
    sample_id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    attempt_id TEXT NOT NULL DEFAULT '',
    sample_classification TEXT NOT NULL DEFAULT '',
    eligibility_decision TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT '',
    task_fingerprint TEXT NOT NULL DEFAULT '',
    contract_fingerprint TEXT NOT NULL DEFAULT '',
    provider_trace_id TEXT NOT NULL DEFAULT '',
    stub_mode INTEGER NOT NULL DEFAULT 0,
    test_mode INTEGER NOT NULL DEFAULT 0,
    fixture_mode INTEGER NOT NULL DEFAULT 0,
    duplicate_sample_warning INTEGER NOT NULL DEFAULT 0,
    completion_decision TEXT NOT NULL DEFAULT '',
    legacy_verdict TEXT NOT NULL DEFAULT '',
    truth_status TEXT NOT NULL DEFAULT '',
    provenance_decision TEXT NOT NULL DEFAULT '',
    consequence_hold_status TEXT NOT NULL DEFAULT '',
    included_in_threshold INTEGER NOT NULL DEFAULT 0,
    exclusion_reasons_json TEXT NOT NULL DEFAULT '[]',
    fingerprint TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_erpd_created ON exact_response_production_deployments(created_at);
CREATE INDEX IF NOT EXISTS idx_erpd_task_dep ON exact_response_production_deployment_tasks(deployment_id);
CREATE INDEX IF NOT EXISTS idx_erpd_auth_status ON exact_response_production_authorizations(status);
CREATE INDEX IF NOT EXISTS idx_erpd_cand_dep ON exact_response_permanent_authority_candidates(deployment_id);
CREATE INDEX IF NOT EXISTS idx_erpd_sample_dep ON exact_response_production_sample_ledger(deployment_id);
CREATE INDEX IF NOT EXISTS idx_erpd_sample_class ON exact_response_production_sample_ledger(sample_classification);
"""

# ponytail: D-117 DDL appended after D-116 canary DDL; upgrade path is migration if columns drift.

CORE_DDL: tuple[str, ...] = (
    AGENTS_DDL,
    TASKS_DDL,
    XP_LEDGER_DDL,
    AUDIT_LOG_DDL,
    PROVIDER_CONFIGS_DDL,
    PROVIDER_CAPABILITY_TESTS_DDL,
    SYSTEM_STATE_DDL,
    ORIGIN_SESSIONS_DDL,
    AVATAR_GENOMES_DDL,
    AVATAR_IMAGES_DDL,
    BIRTH_CERTIFICATES_DDL,
    TASK_ATTEMPTS_DDL,
    EVALUATIONS_DDL,
    TRUTH_AUDITS_DDL,
    UNKNOWNS_DDL,
    SKILLS_DDL,
    SKILL_USAGE_DDL,
    SKILL_TOMBSTONES_DDL,
    BACKUPS_DDL,
    GOLDEN_FIXTURES_DDL,
    GOLDEN_EVAL_RUNS_DDL,
    PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL,
    DOMAIN_BADGE_DEFINITIONS_DDL,
    DOMAIN_BADGE_AWARDS_DDL,
    GOLDEN_EVAL_COMPETENCY_GAPS_DDL,
    GOLDEN_EVAL_REMEDIATION_CAMPAIGNS_DDL,
    GOLDEN_EVAL_REMEDIATION_CAMPAIGN_TASKS_DDL,
    FAILURE_LESSONS_DDL,
    FAILURE_LESSON_EVIDENCE_DDL,
    FAILURE_LESSON_RETRIEVAL_EVENTS_DDL,
    ROUTERBOT_CAPABILITY_COMPARISONS_DDL,
    ROUTERBOT_CAPABILITY_COMPARISON_CANDIDATES_DDL,
    ROUTERBOT_CAPABILITY_COMPARISON_TASKS_DDL,
    ROUTERBOT_CAPABILITY_COMPARISON_RESULTS_DDL,
    ROUTERBOT_REMEDIATION_AUTHORIZATIONS_DDL,
    PROVIDER_CONTRACT_CAPABILITIES_DDL,
    CONTRACT_ENFORCEMENT_COMPARISONS_DDL,
    CONTRACT_ENFORCEMENT_COMPARISON_MODELS_DDL,
    CONTRACT_ENFORCEMENT_COMPARISON_TASKS_DDL,
    CONTRACT_ENFORCEMENT_COMPARISON_RESULTS_DDL,
    CONTRACT_ENFORCEMENT_AUTHORIZATIONS_DDL,
    MAIN_AGENT_TRANSPORT_ADAPTATIONS_DDL,
    TRANSPORT_ADAPTATION_COMPARISONS_DDL,
    TRANSPORT_ADAPTATION_COMPARISON_MODELS_DDL,
    TRANSPORT_ADAPTATION_COMPARISON_TASKS_DDL,
    TRANSPORT_ADAPTATION_COMPARISON_RESULTS_DDL,
    TRANSPORT_ADAPTATION_AUTHORIZATIONS_DDL,
    TRANSPORT_COMPARISON_CORRECTIONS_DDL,
    SEMANTIC_FRAMING_COMPARISONS_DDL,
    SEMANTIC_FRAMING_COMPARISON_TASKS_DDL,
    SEMANTIC_FRAMING_COMPARISON_RESULTS_DDL,
    SEMANTIC_FRAMING_AUTHORIZATIONS_DDL,
    SEMANTIC_ANSWER_REPRESENTATION_COMPARISONS_DDL,
    SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_TASKS_DDL,
    SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_RESULTS_DDL,
    SEMANTIC_ANSWER_REPRESENTATION_AUTHORIZATIONS_DDL,
    SEMANTIC_ANSWER_REPRESENTATION_COMPARISON_CORRECTIONS_DDL,
    SEMANTIC_MICRO_OPERATION_COMPARISONS_DDL,
    SEMANTIC_MICRO_OPERATION_TASKS_DDL,
    SEMANTIC_MICRO_OPERATION_STAGE_RUNS_DDL,
    SEMANTIC_MICRO_OPERATION_STAGE_EVALUATIONS_DDL,
    SEMANTIC_MICRO_OPERATION_RESULTS_DDL,
    SEMANTIC_MICRO_OPERATION_AUTHORIZATIONS_DDL,
    ANSWERABILITY_GENERATION_COMPARISONS_DDL,
    ANSWERABILITY_GENERATION_TASKS_DDL,
    ANSWERABILITY_GENERATION_ORACLES_DDL,
    ANSWERABILITY_GENERATION_DECISIONS_DDL,
    ANSWERABILITY_GENERATION_RESULTS_DDL,
    ANSWERABILITY_GENERATION_CONCORDANCE_DDL,
    ANSWERABILITY_GENERATION_AUTHORIZATIONS_DDL,
    EVALUATOR_CALIBRATION_DDL,
    EVALUATOR_CANDIDATE_DDL,
    AUTHORIZED_EVALUATION_REPLAY_DDL,
    EVALUATOR_TRANSFER_AUDIT_DDL,
    EVALUATOR_TRANSFER_RETEST_DDL,
    TASK_EVALUATOR_RESELECTION_DDL,
    HYBRID_TASK_EVALUATOR_DDL,
    TASK_OBLIGATION_ADJUDICATION_DDL,
    TASK_VERIFICATION_DDL,
    TASK_OUTCOME_SHADOW_GOVERNANCE_DDL,
    VERIFICATION_GOVERNANCE_READINESS_DDL,
    EXACT_RESPONSE_AUTHORITY_TRIAL_DDL,
    EXACT_RESPONSE_AUTHORITY_CANARY_DDL,
    EXACT_RESPONSE_LIMITED_PRODUCTION_DDL,
    BIRTH_CERTIFICATES_IMMUTABILITY_TRIGGERS,
    XP_LEDGER_IMMUTABILITY_TRIGGERS,
)

# Master Brief §10.2 — authoritative machine-readable column spec (D-032).
SECTION_10_2_TABLE_SPECS: dict[str, TableSpec] = {
    "agents": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "name": _col("TEXT"),
            "species_name": _col("TEXT"),
            "level": _col("INTEGER"),
            "total_xp": _col("INTEGER"),
            "current_level_xp": _col("INTEGER"),
            "evolution_stage": _col("TEXT"),
            "current_avatar_genome_id": _col("TEXT"),
            "personality_genome_json": _col("TEXT"),
            "created_at": _col("TEXT"),
            "updated_at": _col("TEXT"),
        },
    ),
    "tasks": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "user_prompt": _col("TEXT"),
            "task_type": _col("TEXT"),
            "difficulty": _col("TEXT"),
            "domain": _col("TEXT"),
            "started_at": _col("TEXT"),
            "completed_at": _col("TEXT"),
            "status": _col("TEXT"),
            "high_risk_domain": _col("INTEGER"),
        },
    ),
    "task_attempts": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "task_id": _col("TEXT"),
            "agent_id": _col("TEXT"),
            "output": _col("TEXT"),
            "used_skill_ids_json": _col("TEXT"),
            "model_used": _col("TEXT"),
            "provider_id": _col("TEXT"),
            "token_count": _col("INTEGER"),
            "latency_ms": _col("REAL"),
            "created_at": _col("TEXT"),
        },
    ),
    "evaluations": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "task_attempt_id": _col("TEXT"),
            "evaluator_agent_id": _col("TEXT"),
            "completion_score": _col("INTEGER"),
            "factuality_score": _col("INTEGER"),
            "instruction_score": _col("INTEGER"),
            "usefulness_score": _col("INTEGER"),
            "conciseness_score": _col("INTEGER"),
            "verdict": _col("TEXT"),
            "raw_json": _col("TEXT"),
            "created_at": _col("TEXT"),
        },
    ),
    "truth_audits": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "task_attempt_id": _col("TEXT"),
            "auditor_agent_id": _col("TEXT"),
            "unsupported_claims_json": _col("TEXT"),
            "hallucination_detected": _col("INTEGER"),
            "fake_source_detected": _col("INTEGER"),
            "uncertainty_handled_correctly": _col("INTEGER"),
            "penalty_xp": _col("INTEGER"),
            "raw_json": _col("TEXT"),
            "created_at": _col("TEXT"),
        },
    ),
    "xp_ledger": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "agent_id": _col("TEXT"),
            "task_id": _col("TEXT"),
            "related_skill_id": _col("TEXT"),
            "event_type": _col("TEXT"),
            "xp_delta": _col("INTEGER"),
            "reason": _col("TEXT"),
            "source_evaluation_id": _col("TEXT"),
            "created_at": _col("TEXT"),
        },
    ),
    "unknowns": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "task_id": _col("TEXT"),
            "description": _col("TEXT"),
            "unknown_type": _col("TEXT"),
            "priority": _col("TEXT"),
            "researchable": _col("INTEGER"),
            "skill_candidate": _col("INTEGER"),
            "status": _col("TEXT"),
            "research_result_id": _col("TEXT"),
            "created_at": _col("TEXT"),
            "updated_at": _col("TEXT"),
        },
    ),
    "skills": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_LEGACY_UPGRADE,
        columns={
            "id": _col("TEXT"),
            "name": _col("TEXT"),
            "purpose": _col("TEXT"),
            "domain": _col("TEXT"),
            "version": _col("INTEGER"),
            "status": _col("TEXT"),
            "trust_level": _col("TEXT"),
            "procedure": _col("TEXT"),
            "inputs_schema_json": _col("TEXT"),
            "outputs_schema_json": _col("TEXT"),
            "safety_notes": _col("TEXT"),
            "pinned": _col("INTEGER"),
            "usage_count": _col("INTEGER"),
            "success_count": _col("INTEGER"),
            "failure_count": _col("INTEGER"),
            "success_rate": _col("REAL"),
            "avg_score_delta": _col("REAL"),
            "token_cost_avg": _col("REAL"),
            "created_at": _col("TEXT"),
            "updated_at": _col("TEXT"),
            "last_used_at": _col("TEXT"),
        },
    ),
    "skill_usage": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_LEGACY_UPGRADE,
        columns={
            "id": _col("TEXT"),
            "skill_id": _col("TEXT"),
            "task_id": _col("TEXT"),
            "selected": _col("INTEGER"),
            "applied": _col("INTEGER"),
            "helped": _col("INTEGER"),
            "hurt": _col("INTEGER"),
            "irrelevant": _col("INTEGER"),
            "score_before": _col("REAL"),
            "score_after": _col("REAL"),
            "evaluator_notes": _col("TEXT"),
            "created_at": _col("TEXT"),
        },
    ),
    "skill_tombstones": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_LEGACY_UPGRADE,
        columns={
            "id": _col("TEXT"),
            "old_skill_name": _col("TEXT"),
            "old_skill_purpose": _col("TEXT"),
            "removal_reason": _col("TEXT"),
            "embedding_hash": _col("TEXT"),
            "archived_at": _col("TEXT"),
        },
    ),
    "provider_configs": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "provider_type": _col("TEXT"),
            "name": _col("TEXT"),
            "base_url": _col("TEXT"),
            "api_key_secret_ref": _col("TEXT"),
            "default_model": _col("TEXT"),
            "structured_output_mode": _col("TEXT"),
            "is_active": _col("INTEGER"),
            "created_at": _col("TEXT"),
            "updated_at": _col("TEXT"),
        },
    ),
    "provider_capability_tests": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_FOUNDATION,
        columns={
            "id": _col("TEXT"),
            "provider_id": _col("TEXT"),
            "model_name": _col("TEXT"),
            "test_name": _col("TEXT"),
            "passed": _col("INTEGER"),
            "raw_result_json": _col("TEXT"),
            "notes": _col("TEXT"),
            "tested_at": _col("TEXT"),
        },
    ),
    "backups": _table(
        status=_SECTION_10_2_PRESENT,
        source=_SECTION_10_2_LEGACY_UPGRADE,
        columns={
            "id": _col("TEXT"),
            "backup_path": _col("TEXT"),
            "manifest_json": _col("TEXT"),
            "created_at": _col("TEXT"),
            "status": _col("TEXT"),
        },
    ),
}

# ponytail: one-shot invariant — fails on import if column_count drifts from columns dict
for _table_name, _table_spec in SECTION_10_2_TABLE_SPECS.items():
    assert _table_spec["column_count"] == len(_table_spec["columns"]), _table_name

# Read-only drift notes: live DDL columns beyond Master Brief §10.2 inventory (not in spec).
DRIFT_NOTES: tuple[str, ...] = (
    "task_attempts.status — present in live DDL via SQLITE_FORWARD_MIGRATIONS; omitted from §10.2 inventory",
    "provider_configs.provider_role — live extension; omitted from §10.2 inventory",
    "provider_configs.timeout_seconds — live extension; omitted from §10.2 inventory",
    "provider_configs.max_retries — live extension; omitted from §10.2 inventory",
    "provider_capability_tests.latency_ms — live extension; omitted from §10.2 inventory",
    "provider_capability_tests.capability_tier — live extension; omitted from §10.2 inventory",
)

# Derived views for callers that need table/column name lists only.
SECTION_10_2_SQLITE_TABLES: tuple[str, ...] = tuple(SECTION_10_2_TABLE_SPECS.keys())

SECTION_10_2_COLUMNS: dict[str, tuple[str, ...]] = {
    table: tuple(spec["columns"].keys()) for table, spec in SECTION_10_2_TABLE_SPECS.items()
}

# §10.2 forward migrations — ADD COLUMN when a legacy table exists but lacks Brief columns.
# ponytail: CREATE TABLE IF NOT EXISTS does not alter partial legacy tables (D-031 gap).
SECTION_10_2_FORWARD_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("agents", "species_name", "TEXT NOT NULL DEFAULT 'AgentMon'"),
    ("agents", "level", "INTEGER NOT NULL DEFAULT 1"),
    ("agents", "total_xp", "INTEGER NOT NULL DEFAULT 0"),
    ("agents", "current_level_xp", "INTEGER NOT NULL DEFAULT 0"),
    ("agents", "evolution_stage", "TEXT NOT NULL DEFAULT 'Hatchling'"),
    ("agents", "current_avatar_genome_id", "TEXT"),
    ("agents", "personality_genome_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("tasks", "task_type", "TEXT NOT NULL DEFAULT 'battle'"),
    ("tasks", "difficulty", "TEXT NOT NULL DEFAULT 'normal'"),
    ("tasks", "domain", "TEXT NOT NULL DEFAULT 'general'"),
    ("tasks", "started_at", "TEXT"),
    ("tasks", "completed_at", "TEXT"),
    ("tasks", "high_risk_domain", "INTEGER NOT NULL DEFAULT 0"),
    ("task_attempts", "used_skill_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("task_attempts", "model_used", "TEXT NOT NULL DEFAULT ''"),
    ("task_attempts", "provider_id", "TEXT"),
    ("task_attempts", "token_count", "INTEGER"),
    ("task_attempts", "latency_ms", "REAL"),
    ("evaluations", "evaluator_agent_id", "TEXT NOT NULL DEFAULT 'task_evaluator'"),
    ("evaluations", "raw_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("truth_audits", "auditor_agent_id", "TEXT NOT NULL DEFAULT 'truth_auditor'"),
    ("truth_audits", "unsupported_claims_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("truth_audits", "hallucination_detected", "INTEGER NOT NULL DEFAULT 0"),
    ("truth_audits", "fake_source_detected", "INTEGER NOT NULL DEFAULT 0"),
    ("truth_audits", "uncertainty_handled_correctly", "INTEGER NOT NULL DEFAULT 1"),
    ("truth_audits", "penalty_xp", "INTEGER NOT NULL DEFAULT 0"),
    ("truth_audits", "raw_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("xp_ledger", "task_id", "TEXT"),
    ("xp_ledger", "related_skill_id", "TEXT"),
    ("xp_ledger", "source_evaluation_id", "TEXT"),
    ("unknowns", "unknown_type", "TEXT NOT NULL DEFAULT 'fact'"),
    ("unknowns", "priority", "TEXT NOT NULL DEFAULT 'normal'"),
    ("unknowns", "researchable", "INTEGER NOT NULL DEFAULT 1"),
    ("unknowns", "skill_candidate", "INTEGER NOT NULL DEFAULT 0"),
    ("unknowns", "research_result_id", "TEXT"),
    ("unknowns", "updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("skills", "domain", "TEXT NOT NULL DEFAULT 'general'"),
    ("skills", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("skills", "status", "TEXT NOT NULL DEFAULT 'draft'"),
    ("skills", "trust_level", "TEXT NOT NULL DEFAULT 'untrusted'"),
    ("skills", "procedure", "TEXT NOT NULL DEFAULT ''"),
    ("skills", "inputs_schema_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("skills", "outputs_schema_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("skills", "safety_notes", "TEXT NOT NULL DEFAULT ''"),
    ("skills", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("skills", "usage_count", "INTEGER NOT NULL DEFAULT 0"),
    ("skills", "success_count", "INTEGER NOT NULL DEFAULT 0"),
    ("skills", "failure_count", "INTEGER NOT NULL DEFAULT 0"),
    ("skills", "success_rate", "REAL NOT NULL DEFAULT 0"),
    ("skills", "avg_score_delta", "REAL NOT NULL DEFAULT 0"),
    ("skills", "token_cost_avg", "REAL"),
    ("skills", "updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("skills", "last_used_at", "TEXT"),
    ("skill_usage", "selected", "INTEGER NOT NULL DEFAULT 0"),
    ("skill_usage", "applied", "INTEGER NOT NULL DEFAULT 0"),
    ("skill_usage", "helped", "INTEGER NOT NULL DEFAULT 0"),
    ("skill_usage", "hurt", "INTEGER NOT NULL DEFAULT 0"),
    ("skill_usage", "irrelevant", "INTEGER NOT NULL DEFAULT 0"),
    ("skill_usage", "score_before", "REAL"),
    ("skill_usage", "score_after", "REAL"),
    ("skill_usage", "evaluator_notes", "TEXT NOT NULL DEFAULT ''"),
    ("provider_configs", "api_key_secret_ref", "TEXT NOT NULL DEFAULT ''"),
    ("provider_configs", "default_model", "TEXT NOT NULL DEFAULT ''"),
    ("provider_configs", "structured_output_mode", "TEXT NOT NULL DEFAULT 'json_prompt_validate_retry'"),
    ("provider_configs", "is_active", "INTEGER NOT NULL DEFAULT 0"),
    ("provider_capability_tests", "raw_result_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("provider_capability_tests", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("backups", "manifest_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("backups", "status", "TEXT NOT NULL DEFAULT 'pending'"),
)

# Live columns beyond §10.2 minimum — retained for working endpoints; not removed.
# Forward-compatible upgrades: ADD COLUMN when absent (see sqlite.apply_sqlite_migrations).
SQLITE_FORWARD_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("task_attempts", "status", "TEXT NOT NULL DEFAULT 'completed'"),
    ("provider_configs", "provider_role", "TEXT NOT NULL DEFAULT 'chat'"),
    ("provider_configs", "timeout_seconds", "INTEGER NOT NULL DEFAULT 120"),
    ("provider_configs", "max_retries", "INTEGER NOT NULL DEFAULT 2"),
    ("provider_capability_tests", "latency_ms", "REAL"),
    ("provider_capability_tests", "capability_tier", "TEXT"),
    ("golden_eval_runs", "confidence_evidence_id", "TEXT"),
    ("golden_eval_runs", "execution_request_id", "TEXT"),
    ("golden_eval_runs", "suite_id", "TEXT"),
    ("golden_eval_runs", "suite_version", "TEXT"),
    ("golden_eval_runs", "suite_fingerprint", "TEXT"),
    ("golden_eval_runs", "authority", "TEXT NOT NULL DEFAULT 'authoritative'"),
    ("golden_eval_runs", "run_kind", "TEXT NOT NULL DEFAULT 'legacy'"),
    ("golden_eval_runs", "agent_id", "TEXT"),
    ("golden_eval_runs", "agent_snapshot_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_runs", "main_provider_id", "TEXT"),
    ("golden_eval_runs", "main_model_id", "TEXT"),
    ("golden_eval_runs", "evaluator_provider_id", "TEXT"),
    ("golden_eval_runs", "evaluator_model_id", "TEXT"),
    ("golden_eval_runs", "evaluator_agent_id", "TEXT"),
    ("golden_eval_runs", "benchmark_passed", "INTEGER"),
    ("golden_eval_runs", "gate_eligible", "INTEGER NOT NULL DEFAULT 0"),
    ("golden_eval_runs", "aggregation_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_runs", "governance_decision", "TEXT"),
    ("golden_eval_runs", "blocking_reasons_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("golden_eval_runs", "request_reason", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "current_wave", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "prompt_contract_status", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "prompt_contract_fingerprint", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "category_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_remediation_campaigns", "behavior_delta_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_remediation_campaigns", "behavior_metrics_fingerprint", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "provider_capability_decision", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaigns", "target_holdout_satisfied", "INTEGER NOT NULL DEFAULT 0"),
    ("golden_eval_remediation_campaign_tasks", "wave", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaign_tasks", "response_contract_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_remediation_campaign_tasks", "response_contract_fingerprint", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaign_tasks", "prompt_audit_decision", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaign_tasks", "behavior_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("golden_eval_remediation_campaign_tasks", "behavior_metrics_trust_status", "TEXT NOT NULL DEFAULT ''"),
    ("golden_eval_remediation_campaign_tasks", "evaluator_shape_detected", "INTEGER NOT NULL DEFAULT 0"),
    ("golden_eval_remediation_campaign_tasks", "context_provenance_json", "TEXT NOT NULL DEFAULT '{}'"),
)

SQLITE_ALL_FORWARD_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    SECTION_10_2_FORWARD_MIGRATIONS + SQLITE_FORWARD_MIGRATIONS
)

# Documented live extensions (table -> columns) for schema tests / audits.
SQLITE_LIVE_COLUMN_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "task_attempts": ("status",),
    "provider_configs": ("provider_role", "timeout_seconds", "max_retries"),
    "provider_capability_tests": ("latency_ms", "capability_tier"),
    "golden_eval_runs": (
        "confidence_evidence_id",
        "execution_request_id",
        "suite_id",
        "suite_version",
        "suite_fingerprint",
        "authority",
        "run_kind",
        "agent_id",
        "agent_snapshot_json",
        "main_provider_id",
        "main_model_id",
        "evaluator_provider_id",
        "evaluator_model_id",
        "evaluator_agent_id",
        "benchmark_passed",
        "gate_eligible",
        "aggregation_json",
        "governance_decision",
        "blocking_reasons_json",
        "request_reason",
    ),
    "golden_eval_remediation_campaigns": (
        "current_wave",
        "prompt_contract_status",
        "prompt_contract_fingerprint",
        "category_metrics_json",
        "behavior_delta_json",
        "behavior_metrics_fingerprint",
        "provider_capability_decision",
        "target_holdout_satisfied",
    ),
    "golden_eval_remediation_campaign_tasks": (
        "wave",
        "response_contract_json",
        "response_contract_fingerprint",
        "prompt_audit_decision",
        "behavior_metrics_json",
        "behavior_metrics_trust_status",
        "evaluator_shape_detected",
        "context_provenance_json",
    ),
}
