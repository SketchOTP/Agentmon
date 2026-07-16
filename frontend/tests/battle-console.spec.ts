import { expect, test } from "@playwright/test";

const agentId = "agent-battle-1";

const mockBrainHealthGate = {
  classification: "integrated",
  gate_status: "pass",
  source_status: "healthy",
  required: true,
  satisfied: true,
  blocking_reasons: [] as string[],
  warnings: [] as string[],
  provenance: [{ category: "sqlite_health", status: "healthy" }],
  excluded_categories: [] as Array<{ category: string; reason: string }>,
  cycle_detected: false,
  source_fingerprint: "bh_mock_fp",
  source_generated_at: "2026-01-01T00:00:00Z",
  gating_categories: ["sqlite_health", "skill_health"],
};

const mockGoldenEvalGate = {
  classification: "integrated",
  gate_status: "missing_signal",
  required: false,
  satisfied: true,
  selected_run_id: null,
  suite_id: "core-calibration",
  suite_version: null,
  score: null,
  pass_count: null,
  fail_count: null,
  sample_count: null,
  fresh: false,
  reliability_status: null,
  calibration_status: null,
  blocking_reasons: ["Evolution blocked: no authoritative Golden Eval run exists."],
  warnings: [] as string[],
  source_fingerprint: "ge_mock_fp",
  source_generated_at: "2026-01-01T00:00:00Z",
  provenance: [{ field: "provider_id", status: "missing" }],
  failed_required_domains: [] as string[],
  required_domain_results: {},
  policy: { required: false },
  selection_reasons: ["No authoritative completed Golden Eval run exists."],
  rejected_candidate_runs: [] as Array<{ run_id: string; reason: string }>,
  confidence: {
    decision: "legacy_missing",
    satisfied: false,
    evidence_id: null,
    provider_id: null,
    model_id: null,
    model_name: null,
    evaluator_agent_id: null,
    reliability_status: null,
    reliability_score: null,
    calibration_status: null,
    structured_output_valid: false,
    schema_validation_status: "missing",
    fallback_used: false,
    retry_count: 0,
    missing_fields: [] as string[],
    blocking_reasons: ["Legacy Golden Eval run lacks confidence evidence."],
    warnings: [] as string[],
    source_fingerprint: "ge_conf_mock_fp",
  },
};

const mockTaskPerformanceConfidence = {
  classification: "integrated",
  decision: "legacy_missing",
  required: true,
  satisfied: false,
  selected_evaluation_count: 5,
  trusted_evaluation_count: 0,
  watch_evaluation_count: 0,
  untrusted_evaluation_count: 0,
  missing_evidence_count: 0,
  legacy_missing_count: 5,
  trusted_coverage_ratio: 0,
  minimum_trusted_coverage_ratio: 0.9,
  minimum_trusted_evaluation_count: 10,
  trusted_passed_tasks: 0,
  blocking_reasons: ["Legacy evaluation lacks trust evidence."],
  warnings: [] as string[],
  source_fingerprint: "tp_conf_mock_fp",
  records: [
    {
      task_id: "task-1",
      evaluation_id: "eval-1",
      outcome: "success",
      confidence_decision: "legacy_missing",
      provider_id: null,
      model_id: null,
      evaluator_agent_id: "task_evaluator",
    },
  ],
  policy: {},
};

const mockTruthAuditConfidence = {
  classification: "integrated",
  decision: "legacy_missing",
  required: true,
  satisfied: false,
  selected_audit_count: 2,
  trusted_audit_count: 0,
  trusted_critical_failure_count: 0,
  untrusted_critical_claim_count: 1,
  missing_evidence_count: 0,
  legacy_missing_count: 2,
  trusted_coverage_ratio: 0,
  minimum_trusted_coverage_ratio: 0.9,
  minimum_trusted_audit_count: 10,
  trusted_hallucination_rate: 0,
  blocking_reasons: ["1 critical truth-audit claim(s) lack trusted evidence."],
  warnings: [] as string[],
  source_fingerprint: "ta_conf_mock_fp",
  records: [] as Array<Record<string, unknown>>,
  policy: {},
};

const mockDomainBadgeEvidence = {
  classification: "integrated",
  decision: "not_required",
  required: false,
  satisfied: true,
  selected_badge_count: 0,
  qualifying_badge_count: 0,
  operator_granted_count: 0,
  legacy_unknown_count: 0,
  stale_count: 0,
  inconsistent_count: 0,
  active_domain_badge_count: 0,
  badges_missing_domain_eval_count: 0,
  badges_with_failed_domain_eval_count: 0,
  badges_missing_pece_count: 0,
  badge_projection_drift_count: 0,
  required_badge_count: 0,
  required_domains: [] as string[],
  qualifying_domains: [] as string[],
  blocking_reasons: [] as string[],
  warnings: [] as string[],
  source_fingerprint: "dbe_mock_fp",
  badges: [] as Array<Record<string, unknown>>,
  policy: {},
};

const mockEvolutionReadiness = {
  readiness_label: "developing",
  readiness_score: 0.42,
  current_stage: "Hatchling",
  candidate_next_stage: "Trained",
  met_requirements: ["500 XP", "Brain Health gate passed: all required integrity categories are healthy."],
  missing_requirements: ["1,000 XP", "20 passed tasks"],
  blocking_reasons: [],
  evidence_summary: {
    total_xp: 500,
    passed_tasks: 5,
    excellent_tasks: 2,
    failed_tasks: 0,
    mastered_moves: 0,
    active_moves: 1,
    harmful_rejected_moves: 0,
    hallucination_rate: 0,
    unsupported_claim_count: 0,
    days_alive: 1,
    duplicate_risk_signals: 0,
    brain_health: "healthy",
    golden_eval_status: "missing_signal",
    domain_badge_count: 0,
  },
  missing_signals: [] as string[],
  brain_health: mockBrainHealthGate,
  golden_eval: mockGoldenEvalGate,
  task_performance_confidence: mockTaskPerformanceConfidence,
  truth_audit_confidence: mockTruthAuditConfidence,
  domain_badge_evidence: mockDomainBadgeEvidence,
  inspection_note: "Read-only evolution readiness inspection. No evolution triggered.",
};

const mockEvaluationTrustEvidence = {
  records: [
    {
      evidence_id: "pece_test1",
      evaluation_type: "task_evaluator",
      evaluation_id: "eval-1",
      task_id: "task-1",
      golden_eval_run_id: "ger-1",
      evaluator_agent_id: "task_evaluator",
      provider_id: "default_chat",
      model_id: "local-model",
      model_name: "local-model",
      provider_role: "chat",
      provider_capability_tier: "B",
      structured_output_requested: true,
      structured_output_valid: true,
      schema_validation_status: "valid",
      runtime_confidence: null,
      reliability_status: "watch",
      reliability_score: 0.72,
      calibration_status: "missing",
      calibration_reference: null,
      fallback_used: false,
      retry_count: 0,
      evidence_source: "runtime_observation",
      missing_fields: ["runtime_confidence"],
      metadata: {},
      output_fingerprint: "abc",
      observed_at: "2026-07-12T00:00:00Z",
      created_at: "2026-07-12T00:00:00Z",
      schema_version: "1",
      legacy_status: null,
    },
    {
      evidence_id: "pece_legacy_test",
      evaluation_type: "task_evaluator",
      evaluation_id: "legacy-eval",
      task_id: "legacy-task",
      golden_eval_run_id: null,
      evaluator_agent_id: null,
      provider_id: null,
      model_id: null,
      model_name: null,
      provider_role: null,
      provider_capability_tier: null,
      structured_output_requested: false,
      structured_output_valid: false,
      schema_validation_status: "missing",
      runtime_confidence: null,
      reliability_status: "missing",
      reliability_score: null,
      calibration_status: "missing",
      calibration_reference: null,
      fallback_used: false,
      retry_count: 0,
      evidence_source: "legacy_missing",
      missing_fields: ["provider_id", "model_name"],
      metadata: {},
      output_fingerprint: "",
      observed_at: "2026-01-01T00:00:00Z",
      created_at: "2026-01-01T00:00:00Z",
      schema_version: "1",
      legacy_status: "legacy_missing",
    },
  ],
  total: 2,
  summary: {
    evaluation_evidence_count: 1,
    evaluations_missing_confidence_count: 1,
    untrusted_evaluation_count: 0,
    invalid_structured_evaluation_count: 0,
    legacy_evaluation_missing_evidence_count: 1,
    golden_eval_runs_missing_confidence_count: 0,
  },
  inspection_note:
    "Read-only evaluation trust evidence inspection. No trust overrides or mutations.",
};

function mockEvolutionSignalIntegrationAudit(overrides?: {
  goldenClassification?: string;
  brainClassification?: string;
}) {
  const brainClass = overrides?.brainClassification ?? "integrated";
  const goldenClass = overrides?.goldenClassification ?? "missing";
  return {
    audit_id: "esia_test_mock",
    readiness_snapshot_id: "ers_test_mock",
    current_stage: "Hatchling",
    target_stage: "Trained",
    overall_status: "degraded",
    readiness_decision: "developing",
    signals: [
      {
        signal: "brain_health",
        classification: brainClass,
        intended_role: "blocking_gate",
        observed_role: "blocking_gate",
        source: {
          service: "brain_health_service",
          available: true,
          table_or_graph: "sqlite+kuzu aggregates",
          record_ids: [],
          aggregation_id: "brain_health_test",
          value: "healthy",
          generated_at: "2026-01-01T00:00:00Z",
          freshness_window_days: null,
          authoritative: true,
        },
        readiness_input: {
          field: "brain_health.gate_status",
          value: "pass",
          blocker_references: [],
          requirement_references: ["Brain Health gate passed"],
        },
        provenance_present: true,
        fresh: null,
        reasons: ["Evolution readiness consumes evolution-safe Brain Health gate with provenance."],
        mutation_allowed: false,
      },
      {
        signal: "golden_eval",
        classification: goldenClass,
        intended_role: "required_gate",
        observed_role: goldenClass === "integrated" ? "required_gate" : "not_connected",
        source: {
          service: "golden_eval_service",
          available: goldenClass !== "missing",
          table_or_graph: "golden_eval_runs",
          record_ids: goldenClass === "integrated" ? ["ger-1"] : [],
          aggregation_id: goldenClass === "integrated" ? "golden_eval_x" : "golden_eval_none",
          value: goldenClass === "integrated" ? { status: "completed", reliability_score: 0.95 } : null,
          generated_at: goldenClass === "stale" ? "2020-01-01T00:00:00Z" : "2026-01-01T00:00:00Z",
          freshness_window_days: 30,
          authoritative: true,
        },
        readiness_input: {
          field: goldenClass === "integrated" ? "golden_eval.gate_status" : "evidence_summary.golden_eval_status",
          value: goldenClass === "integrated" ? "pass" : "missing_signal",
          blocker_references: [],
          requirement_references: goldenClass === "integrated" ? ["Golden Eval gate passed"] : [],
        },
        provenance_present: goldenClass === "integrated",
        fresh: goldenClass === "stale" ? false : true,
        reasons:
          goldenClass === "integrated"
            ? ["Evolution readiness consumes governed Golden Eval gate with provenance."]
            : goldenClass === "stale"
              ? ["Golden Eval completed_at is outside audit freshness window."]
              : ["No golden_eval_runs records exist."],
        mutation_allowed: false,
      },
      {
        signal: "domain_badge",
        classification: "integrated",
        intended_role: "required_gate",
        observed_role: "informational_only",
        source: {
          service: "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
          available: true,
          table_or_graph: "sqlite:domain_badge_awards+domain_badge_definitions",
          record_ids: [],
          aggregation_id: "domain_badge_evidence_dbe_mock_fp",
          value: { decision: "not_required", qualifying_badge_count: 0, selected_badge_count: 0 },
          generated_at: null,
          freshness_window_days: null,
          authoritative: true,
        },
        readiness_input: {
          field: "domain_badge_evidence.qualifying_badge_count",
          value: 0,
          blocker_references: [],
          requirement_references: [],
        },
        provenance_present: true,
        fresh: null,
        reasons: ["Domain badge evidence projection connected (decision=not_required)."],
        mutation_allowed: false,
      },
      {
        signal: "hallucination_truth_audit",
        classification: "missing",
        intended_role: "blocking_gate",
        observed_role: "not_connected",
        source: {
          service: "xp_service.compute_hallucination_rate",
          available: false,
          table_or_graph: "truth_audits",
          record_ids: [],
          aggregation_id: "truth_test",
          value: { audited_attempts: 0, hallucination_count: 0, hallucination_rate: null },
          generated_at: null,
          freshness_window_days: null,
          authoritative: false,
        },
        readiness_input: {
          field: "evidence_summary.hallucination_rate",
          value: 0,
          blocker_references: [],
          requirement_references: [],
        },
        provenance_present: false,
        fresh: null,
        reasons: ["No truth_audits records; hallucination rate is not authoritative."],
        mutation_allowed: false,
      },
      {
        signal: "task_performance",
        classification: "partial",
        intended_role: "required_gate",
        observed_role: "supporting_signal",
        source: {
          service: "evolution_readiness_service.collect_evolution_evidence",
          available: false,
          table_or_graph: "evaluations+task_attempts",
          record_ids: [],
          aggregation_id: "task_perf_test",
          value: { passed_tasks: 5, evaluated_tasks: 0, excellent_tasks: 2, failed_tasks: 0 },
          generated_at: null,
          freshness_window_days: null,
          authoritative: false,
        },
        readiness_input: {
          field: "evidence_summary.passed_tasks",
          value: 5,
          blocker_references: [],
          requirement_references: ["20 passed tasks"],
        },
        provenance_present: false,
        fresh: null,
        reasons: ["No independently evaluated task performance records."],
        mutation_allowed: false,
      },
      {
        signal: "skill_mastery",
        classification: "not_applicable",
        intended_role: "required_gate",
        observed_role: "not_connected",
        source: {
          service: "skills",
          available: true,
          table_or_graph: "skills",
          record_ids: [],
          aggregation_id: "mastery_test",
          value: { mastered_moves: 0, active_moves: 1, harmful_rejected_moves: 0, operator_dominated_mastered: 0 },
          generated_at: null,
          freshness_window_days: null,
          authoritative: false,
        },
        readiness_input: {
          field: "evidence_summary.mastered_moves",
          value: 0,
          blocker_references: [],
          requirement_references: [],
        },
        provenance_present: false,
        fresh: null,
        reasons: ["No mastered skills required or present for current stage gate."],
        mutation_allowed: false,
      },
      {
        signal: "xp_level",
        classification: "partial",
        intended_role: "required_gate",
        observed_role: "required_gate",
        source: {
          service: "xp_service.replay_agent_xp_from_ledger",
          available: false,
          table_or_graph: "xp_ledger",
          record_ids: [],
          aggregation_id: "xp_test",
          value: { ledger_total_xp: 500, stored_total_xp: 500, ledger_derived: true },
          generated_at: null,
          freshness_window_days: null,
          authoritative: false,
        },
        readiness_input: {
          field: "evidence_summary.total_xp",
          value: 500,
          blocker_references: [],
          requirement_references: ["1,000 XP"],
        },
        provenance_present: false,
        fresh: null,
        reasons: ["XP present but does not alone satisfy readiness."],
        mutation_allowed: false,
      },
      {
        signal: "provider_evaluator_confidence",
        classification: "partial",
        intended_role: "supporting_signal",
        observed_role: "blocking_gate",
        source: {
          service: "provider_evaluator_confidence_evidence_service",
          available: true,
          table_or_graph: "provider_evaluator_confidence_evidence",
          record_ids: ["pece_test1"],
          aggregation_id: "pece_test",
          value: {
            evaluation_evidence_count: 1,
            evaluator_confidence_persisted: true,
            legacy_evaluation_missing_evidence_count: 1,
          },
          generated_at: "2026-07-12T00:00:00Z",
          freshness_window_days: null,
          authoritative: true,
        },
        readiness_input: {
          field: "golden_eval.confidence.decision",
          value: "legacy_missing",
          blocker_references: [],
          requirement_references: [],
        },
        provenance_present: true,
        fresh: null,
        reasons: [
          "Golden Eval readiness consumes authoritative PECE trust evidence.",
          "Task Evaluator and Truth Auditor readiness paths do not yet consume PECE.",
        ],
        mutation_allowed: false,
      },
    ],
    integrated_count: 0,
    partial_count: 2,
    missing_count: 4,
    stale_count: goldenClass === "stale" ? 1 : 0,
    inconsistent_count: 0,
    critical_gaps: [
      "Evolution readiness does not consume current brain health.",
      "Evolution readiness does not consume current golden eval.",
    ],
    recommended_next_integration: "brain_health",
    recommended_next_integration_reason:
      "A current Brain Health result exists, but evolution readiness does not consume it or expose provenance.",
    execution_supported: false,
    bounds: { max_signals: 8, golden_eval_freshness_days: 30, stage_gate_min_xp: 1000 },
    inspection_note:
      "Read-only Evolution Signal Integration audit. Compares authoritative subsystem evidence with evolution readiness inputs.",
  };
}

function summaryBody(totalXp: number) {
  return {
    agent: {
      id: agentId,
      name: "TestMon",
      species_name: "TestMon",
      level: 1,
      total_xp: totalXp,
      current_level_xp: totalXp,
      xp_to_next_level: 100,
      evolution_stage: "Hatchling",
      created_at: "2026-01-01T00:00:00Z",
    },
    birth_certificate: null,
    genome: { personality: {}, avatar_locked: {} },
    stats: { total_tasks: totalXp > 0 ? 1 : 0, total_skills: 0 },
    neighborhood: { nodes: [], edges: [] },
  };
}

const emptyTasks = { tasks: [], limit: 50, offset: 0, total: 0 };

const mockPostBattleEvolutionLearning = {
  ran: true,
  reason: "scored_battle_completed",
  skillsmith: { proposals_created: 0, skipped: true },
  governance: { evaluated: 0, promoted_to_probation: 0, rejected: 0 },
  probation_review: { reviewed: 0, promoted_to_active: 0, continued: 0, rejected: 0 },
  errors: [],
  summary_lines: [
    "Evolution review: AgentMon evolved from Hatchling to Trained.",
    "Avatar genome updated for new stage.",
    "Avatar prompt ready for manual image generation.",
  ],
};

const mockPostBattleLearning = {
  ran: true,
  reason: "scored_battle_completed",
  skillsmith: { proposals_created: 1, skipped: false },
  governance: { evaluated: 1, promoted_to_probation: 1, rejected: 0 },
  probation_review: { reviewed: 2, promoted_to_active: 1, continued: 1, rejected: 0 },
  errors: [],
  summary_lines: [
    "1 new move proposal created",
    "1 proposal entered probation",
    "1 probation move promoted to active",
    "Mastery review: 1 active move promoted to mastered.",
    'Mastery XP: +100 awarded for mastered move "Focused Pytest Triage".',
  ],
};

const completedTaskWithMoves = {
  id: "task-1",
  user_prompt: "Help me debug this Python traceback",
  status: "completed",
  started_at: "2026-01-01T00:00:00Z",
  completed_at: "2026-01-01T00:01:00Z",
  difficulty: "normal",
  domain: "coding",
  attempt: { output: "Check imports first.", model_used: "mock", latency_ms: 12 },
  evaluation: {
    completion_score: 25,
    factuality_score: 20,
    instruction_score: 18,
    usefulness_score: 12,
    conciseness_score: 8,
    verdict: "excellent",
  },
  truth_audit: {
    hallucination_detected: false,
    fake_source_detected: false,
    unsupported_claims_json: [],
    penalty_xp: 0,
  },
  unknowns: [],
  xp_delta: 83,
  selection_mode: "autonomous",
  selection_reason: 'Prompt/domain match: "debug"',
  move_usage: [
    {
      skill_id: "skill-debug",
      skill_name: "Debug Checklist",
      selection_mode: "autonomous",
      selection_reason: 'Prompt/domain match: "debug"',
      applied: true,
      helped: true,
      hurt: false,
      irrelevant: false,
      outcome: "helped",
    },
  ],
  post_battle_learning: mockPostBattleLearning,
};

function mockLivingState(totalXp: number, options?: { withRisk?: boolean }) {
  return {
    identity: {
      agent_id: agentId,
      name: "TestMon",
      species_name: "TestMon",
      evolution_stage: "Hatchling",
      created_at: "2026-01-01T00:00:00Z",
    },
    growth: {
      level: 1,
      total_xp: totalXp,
      current_level_xp: totalXp,
      xp_to_next_level: 100,
    },
    current_form: {
      evolution_stage: "Hatchling",
      avatar_genome_id: "genome-1",
      avatar_genome_version: 1,
      avatar_prompt_ready: true,
      avatar_image_status: "generated",
      avatar_image_path: "avatars/genome-1.png",
    },
    recent_battles:
      totalXp > 0
        ? [
            {
              task_id: completedTaskWithMoves.id,
              user_prompt: completedTaskWithMoves.user_prompt,
              status: completedTaskWithMoves.status,
              verdict: completedTaskWithMoves.evaluation?.verdict ?? null,
              xp_delta: completedTaskWithMoves.xp_delta,
              completed_at: completedTaskWithMoves.completed_at,
              timestamp_source: "completed_at",
            },
          ]
        : [],
    recent_xp_events:
      totalXp > 0
        ? [
            {
              xp_id: "xp-1",
              event_type: "task_reward",
              xp_delta: totalXp,
              reason: "battle reward",
              task_id: "task-1",
              created_at: "2026-01-01T00:01:00Z",
            },
          ]
        : [],
    move_growth: {
      counts: {
        proposed: 0,
        probation: 1,
        active: 0,
        mastered: 0,
        rejected: 0,
        candidate: 0,
      },
      recent_proposed: [],
      recent_probation: [
        {
          skill_id: "skill-debug",
          name: "Debug Checklist",
          status: "probation",
          updated_at: null,
        },
      ],
      recent_active: [],
      recent_mastered: [],
    },
    recent_learning_cycles: [
      {
        task_id: "task-1",
        ran: true,
        reason: "scored_battle_completed",
        summary_lines: mockPostBattleLearning.summary_lines,
        errors: [],
        created_at: "2026-01-01T00:01:05Z",
      },
    ],
    evolution_trail: [],
    avatar_events: [
      {
        genome_id: "genome-1",
        event_kind: "avatar_genome_created",
        created_at: "2026-01-01T00:00:00Z",
        image_path: null,
        status: null,
      },
    ],
    risks_blockers: options?.withRisk
      ? [
          {
            kind: "missing_signal",
            label: "Missing signal: brain health",
            detail: "Signal not implemented; not synthesized.",
            resource_id: null,
          },
        ]
      : [],
    timeline: [
      {
        kind: "battle_completed",
        label: "Battle completed",
        detail: "Help me debug this Python traceback",
        timestamp: "2026-01-01T00:01:00Z",
        timestamp_inferred: false,
        resource_id: "task-1",
        metadata: {},
      },
      {
        kind: "xp_gained",
        label: "XP gained",
        detail: "+83 — battle reward",
        timestamp: "2026-01-01T00:01:00Z",
        timestamp_inferred: false,
        resource_id: "xp-1",
        metadata: {},
      },
    ],
    bounds: {
      recent_battles_limit: 10,
      recent_xp_events_limit: 15,
      recent_moves_limit: 5,
      recent_evolution_events_limit: 5,
      recent_learning_cycles_limit: 10,
      timeline_limit: 25,
    },
    inspection_note: "Read-only living state inspection. No mutations triggered.",
  };
}

function mockBrainHealth(options?: { degraded?: boolean; withMissing?: boolean }) {
  const overall = options?.degraded ? "degraded" : "watch";
  const missing = options?.withMissing !== false
    ? ["conflict_count", "stale_embedding_count", "failed_embedding_count"]
    : [];
  const metric = (value: unknown, status = "healthy") => ({ value, status, reason: null });
  const missingMetric = (reason: string) => ({
    value: null,
    status: "missing_signal",
    reason,
  });
  return {
    overall_status: overall,
    key_risks: options?.degraded
      ? [
          {
            kind: "embedding_degraded",
            label: "Semantic search degraded",
            detail: "Embedding provider offline; keyword-only search mode.",
            severity: "degraded",
          },
        ]
      : [],
    missing_signals: missing,
    sqlite_health: {
      status: "healthy",
      xp_ledger_event_count: metric(1),
      recent_xp_event_count: metric(1),
      append_only_trigger_present: metric(true),
      orphan_task_attempt_count: metric(0),
      tasks_without_attempts_count: metric(0),
      attempts_without_evaluation_count: metric(0),
      attempts_without_truth_audit_count: metric(0),
      agent_growth_projection_available: metric(true),
    },
    kuzu_health: {
      status: "healthy",
      kuzu_available: metric(true),
      agent_node_present: metric(true),
      recent_task_nodes_count: metric(1),
      recent_xp_nodes_count: metric(1),
      task_attempt_nodes_count: metric(1),
      known_sync_warnings: [],
      sqlite_kuzu_task_count_delta: metric(0),
      sqlite_kuzu_xp_count_delta: metric(0),
    },
    sync_health: {
      status: "healthy",
      known_sync_warnings: [],
      sqlite_kuzu_task_count_delta: metric(0),
      sqlite_kuzu_xp_count_delta: metric(0),
    },
    skill_health: {
      status: "healthy",
      total_moves: metric(1),
      proposed_count: metric(0),
      probation_count: metric(1),
      active_count: metric(0),
      mastered_count: metric(0),
      rejected_count: metric(0),
      harmful_count: metric(0),
      high_irrelevant_usage_count: metric(0),
      duplicate_risk_count: metric(0),
      stale_or_dormant_count: metric(0),
    },
    knowledge_health: {
      status: "healthy",
      open_unknown_count: metric(0),
      resolved_unknown_count: metric(0),
      stale_unknown_count: metric(0),
      research_pending_count: metric(0),
      knowledge_claim_count: metric(0),
      conflict_count: missingMetric("conflict_count not implemented"),
      missing_signal: ["conflict_count"],
    },
    unknown_health: {
      status: "healthy",
      open_unknown_count: metric(0),
      resolved_unknown_count: metric(0),
      stale_unknown_count: metric(0),
      research_pending_count: metric(0),
      knowledge_claim_count: metric(0),
      conflict_count: missingMetric("conflict_count not implemented"),
      missing_signal: ["conflict_count"],
    },
    embedding_health: {
      status: options?.degraded ? "watch" : "healthy",
      embedding_provider_configured: metric(true),
      embedding_provider_status: metric(options?.degraded ? "keyword_only" : "semantic"),
      embedded_node_count: metric(0),
      stale_embedding_count: missingMetric("stale_embedding_count not implemented"),
      failed_embedding_count: missingMetric("failed_embedding_count not implemented"),
      embedding_model_mismatch_detected: metric(false),
      missing_signal: ["stale_embedding_count", "failed_embedding_count"],
    },
    audit_health: {
      status: "healthy",
      audit_log_event_count: metric(0),
      recent_audit_failure_count: metric(0),
      truth_audit_coverage_rate: metric(0),
    },
    learning_health: {
      status: "healthy",
      learning_cycle_count: metric(0),
      learning_cycle_failure_count: metric(0),
      recent_learning_failure_count: metric(0),
    },
    dedupe_link_health: {
      status: "watch",
      duplicate_link_count: metric(1),
      ready_duplicate_link_count: metric(1),
      blocked_duplicate_link_count: metric(0),
      duplicate_link_health_status: metric("watch", "watch"),
      dedupe_link_missing_signal_count: metric(1, "missing_signal"),
      duplicate_evidence_risk_summary: [
        {
          readiness_id: "dlr_test_skill_dup",
          link_type: "SKILL_DUPLICATES_SKILL",
          readiness_label: "ready_for_health_influence",
          confidence: 0.95,
          summary: "Governed SKILL_DUPLICATES_SKILL link is ready for health influence.",
          allowed_influence: ["brain_health_scoring", "proposal_severity"],
          forbidden_influence: ["move_selection", "automatic_archive"],
          explanation:
            "Influenced by readiness item dlr_test_skill_dup. Behavior mutation is forbidden.",
        },
      ],
      readiness_influence_note:
        "Readiness influence: visible only. Allowed future influence: Brain Health scoring / proposal severity. Forbidden current influence: move selection / archive / merge / lifecycle mutation.",
    },
    archive_outcome_health: {
      status: "healthy",
      archive_execution_count: metric(1),
      verified_archive_outcome_count: metric(1),
      inconsistent_archive_outcome_count: metric(0),
      missing_archive_tombstone_count: metric(0),
      duplicate_archive_tombstone_count: metric(0),
      archived_skill_selector_leak_count: metric(0),
      archive_outcome_health_status: metric("healthy"),
      readiness_influence_note:
        "Archive outcome integrity influences Brain Health visibility only. Duplicate bloat is not reduced until verified archive state.",
    },
    bounds: { recent_days: 7, stale_unknown_days: 30, max_kuzu_count_cap: 10000 },
    inspection_note:
      "Read-only Brain Health inspection. Dedupe link readiness may adjust duplicate-link visibility only.",
  };
}

function mockBrainRepairProposals(options?: {
  withEmbeddingMissing?: boolean;
  withSyncGap?: boolean;
}) {
  const proposals: Array<Record<string, unknown>> = [];
  if (options?.withEmbeddingMissing !== false) {
    proposals.push({
      proposal_id: "brp_test_embedding_missing",
      proposal_type: "review_embedding_missing_signal",
      severity: "low",
      status: "proposed",
      source_health_category: "embedding_health",
      source_signal: "stale_embedding_count",
      summary: "Embedding signal 'stale_embedding_count' is not available; investigation recommended.",
      recommended_action:
        "Investigate embedding coverage when signal instrumentation exists; governed embedding workflow must run before any embedding maintenance.",
      affected_refs: [{ type: "signal", id: "stale_embedding_count" }],
      requires_operator_review: false,
      requires_governance_service: true,
      created_from_health_report_at: "2026-01-01T00:00:00Z",
      execution: {
        executable: false,
        last_repair_decision: null,
        repaired_refs_count: 0,
        blocked_refs_count: 0,
        reason: null,
        last_executed_at: null,
      },
    });
  }
  if (options?.withSyncGap) {
    proposals.push({
      proposal_id: "brp_test_sync_gap",
      proposal_type: "repair_sqlite_kuzu_sync_gap",
      severity: "high",
      status: "proposed",
      source_health_category: "sync_health",
      source_signal: "sqlite_kuzu_task_count_delta",
      summary: "SQLite/Kuzu sync gap detected: task delta 1, xp delta 0.",
      recommended_action: "Repair Kuzu projection from SQLite through governed Graph Curator review.",
      affected_refs: [{ type: "graph", id: "sqlite_kuzu_sync" }],
      requires_operator_review: true,
      requires_governance_service: true,
      created_from_health_report_at: "2026-01-01T00:00:00Z",
      execution: {
        executable: true,
        last_repair_decision: null,
        repaired_refs_count: 0,
        blocked_refs_count: 0,
        reason: null,
        last_executed_at: null,
      },
    });
  }
  return {
    overall_status: "watch",
    proposals,
    bounds: { max_proposals: 20, max_affected_refs_per_proposal: 10 },
    inspection_note: "Brain Repair Proposals with governed execution for repair_sqlite_kuzu_sync_gap only.",
  };
}

function mockBrainDedupeProposals(options?: {
  includeUnsupported?: boolean;
  executionLinked?: boolean;
}) {
  const skillProposal = {
    proposal_id: "bdp_test_duplicate_skills",
    proposal_type: "duplicate_skills",
    severity: "high",
    status: "proposed",
    candidate_a: { type: "skill", id: "skill-a", label: "Debug Checklist" },
    candidate_b: { type: "skill", id: "skill-b", label: "Debug-Checklist" },
    similarity: {
      exact_name: false,
      normalized_name: true,
      embedding_similarity: null,
      procedure_similarity: 0.88,
      schema_similarity: 0.72,
      usage_context_similarity: 0.65,
      tombstone_similarity: null,
    },
    reasons: ["Normalized names match", "Procedure text is highly similar"],
    recommended_action: "Review for future governed merge or tombstone-safe archive.",
    execution_supported: true,
    readiness_influence: {
      readiness_id: "dlr_test_skill_dup",
      readiness_label: "ready_for_proposal_influence",
      link_type: "SKILL_DUPLICATES_SKILL",
      base_severity: "medium",
      adjusted_severity: "high",
      allowed_influence: ["proposal_severity", "explanation"],
      forbidden_influence: ["move_selection", "automatic_archive"],
      explanation:
        "This proposal severity is high because a governed duplicate link is ready for proposal influence. Behavior mutation is forbidden.",
    },
    execution: {
      executable: true,
      last_decision: options?.executionLinked ? "execute_link" : null,
      linked_refs_count: options?.executionLinked ? 2 : 0,
      blocked_reason: null,
      last_executed_at: options?.executionLinked ? "2026-07-11T12:00:00Z" : null,
    },
  };
  const unsupportedProposal = {
    proposal_id: "bdp_test_knowledge_claims",
    proposal_type: "duplicate_knowledge_claims",
    severity: "medium",
    status: "proposed",
    candidate_a: { type: "knowledge_claim", id: "kc-a", label: "Claim A" },
    candidate_b: { type: "knowledge_claim", id: "kc-b", label: "Claim B" },
    similarity: {
      exact_name: true,
      normalized_name: false,
      embedding_similarity: null,
      procedure_similarity: null,
      schema_similarity: null,
      usage_context_similarity: null,
      tombstone_similarity: null,
    },
    reasons: ["Exact knowledge claim text matches"],
    recommended_action: "Review for future governed merge or tombstone-safe archive.",
    execution_supported: false,
    execution: {
      executable: false,
      last_decision: null,
      linked_refs_count: 0,
      blocked_reason: null,
      last_executed_at: null,
    },
  };
  return {
    overall_status: "watch",
    proposals: options?.includeUnsupported
      ? [skillProposal, unsupportedProposal]
      : [skillProposal],
    unsupported_metrics: [
      {
        metric: "embedding_similarity",
        status: "missing_signal",
        reason: "Embedding similarity helpers and comparable metadata are not available",
      },
    ],
    missing_signals: ["embedding_similarity"],
    bounds: { max_proposals: 20, max_skill_records: 80, max_unknown_records: 50, max_kuzu_node_records: 50 },
    inspection_note:
      "Brain Dedupe Proposals with governed link execution for duplicate skills, unknowns, and tombstone resurrection risk only.",
  };
}

function mockDedupeLinkReadiness() {
  return {
    overall_status: "watch",
    items: [
      {
        readiness_id: "dlr_test_skill_pair",
        link_type: "SKILL_DUPLICATES_SKILL",
        candidate_refs: [
          { type: "skill", id: "skill-a", label: "Focused Pytest Triage" },
          { type: "skill", id: "skill-b", label: "Pytest Failure Triage" },
        ],
        readiness_label: "ready_for_health_influence",
        confidence: 0.82,
        reasons: [
          "Governed duplicate link exists",
          "Both skills remain active",
        ],
        blocking_reasons: [
          "Pinned/mastered skill blocks automatic archive influence; future governance review only",
        ],
        allowed_future_influences: ["brain_health_scoring"],
        forbidden_current_influences: [
          "move_selection",
          "skill_status_mutation",
          "automatic_archive",
          "unknown_status_mutation",
        ],
      },
    ],
    missing_signals: ["embedding_similarity"],
    bounds: { max_items: 50 },
    inspection_note:
      "Read-only dedupe link influence readiness. Future influence only; no selection, scoring, lifecycle, unknown, or graph mutation triggered.",
  };
}

function mockSkillArchiveProposals() {
  return {
    overall_status: "watch",
    proposals: [
      {
        proposal_id: "sap_test_archive_candidate",
        proposal_type: "archive_duplicate_skill_candidate",
        status: "proposed",
        severity: "high",
        candidate_skill: { id: "skill-b", name: "Pytest Failure Triage" },
        retain_skill: { id: "skill-a", name: "Focused Pytest Triage" },
        reasons: [
          "Governed duplicate evidence link exists",
          "Readiness allows proposal influence",
          "Candidate has higher irrelevant usage",
        ],
        blocking_reasons: [],
        evidence: {
          dedupe_readiness_id: "dlr_test_skill_pair",
          dedupe_link_type: "SKILL_DUPLICATES_SKILL",
          similarity_reasons: ["Exact normalized name match"],
          usage_comparison: {},
          lifecycle_signals: {},
        },
        recommended_action:
          "Future Librarian review may archive the weaker duplicate skill while retaining the stronger skill.",
        execution_supported: true,
        execution: {
          executable: true,
          last_decision: null,
          archived_candidate_id: null,
          tombstone_id: null,
          blocked_reason: null,
          last_executed_at: null,
        },
      },
      {
        proposal_id: "sap_test_blocked_pinned",
        proposal_type: "blocked_due_to_pinned_or_mastered_skill",
        status: "proposed",
        severity: "blocked",
        candidate_skill: { id: "skill-c", name: "Pinned Dup" },
        retain_skill: { id: "skill-d", name: "Pinned Dup Twin" },
        reasons: ["Governed duplicate evidence link exists"],
        blocking_reasons: ["Skill is pinned"],
        evidence: {
          dedupe_readiness_id: "dlr_test_pinned_pair",
          dedupe_link_type: "SKILL_DUPLICATES_SKILL",
          similarity_reasons: [],
          usage_comparison: {},
          lifecycle_signals: {},
        },
        recommended_action:
          "Pinned, mastered, or protected skill blocks archive proposal influence; future governance review only.",
        execution_supported: false,
      },
    ],
    missing_signals: [],
    bounds: { max_proposals: 20 },
    inspection_note:
      "Read-only Skill Archive Proposals. Future Librarian review only; no archive, quarantine, tombstone, or lifecycle mutation triggered.",
  };
}

function mockSkillArchiveOutcomeReviews(options?: { status?: string; kuzuLimited?: boolean }) {
  const status = options?.status ?? "verified";
  return {
    overall_status: status === "verified" ? "verified" : "watch",
    reviews: [
      {
        review_id: "saor_test_verified",
        proposal_id: "sap_test_archive_candidate",
        execution_decision: "archive_skill",
        status,
        candidate_skill: {
          id: "skill-b",
          name: "Pytest Failure Triage",
          current_status: "archived",
        },
        retain_skill: {
          id: "skill-a",
          name: "Focused Pytest Triage",
          current_status: "active",
        },
        checks: {
          candidate_row_preserved: true,
          candidate_archived: true,
          candidate_fields_unchanged: true,
          retain_skill_unchanged: true,
          single_tombstone_exists: true,
          kuzu_tombstone_link_exists: !options?.kuzuLimited,
          candidate_selector_ineligible: true,
          retain_skill_not_boosted: true,
          proposal_not_reexecutable: true,
          xp_unchanged: true,
        },
        missing_signals: options?.kuzuLimited ? ["kuzu_unavailable"] : [],
        inconsistencies: status === "inconsistent" ? ["Investigate archive outcome integrity"] : [],
        evidence: {
          tombstone_id: "tomb_sap_test",
          audit_log_id: 42,
          dedupe_readiness_id: "dlr_test_skill_pair",
          kuzu_relationship_supported: true,
          kuzu_available: !options?.kuzuLimited,
          skill_archived_as_supported: false,
        },
        recommended_action:
          status === "inconsistent"
            ? "Investigate archive outcome integrity."
            : "No action required. Archive outcome is internally consistent.",
        repair_execution_supported: false,
      },
    ],
    missing_signals: ["skill_archived_as_unsupported"],
    bounds: { max_reviews: 50 },
    inspection_note:
      "Read-only Archive Outcome Review. SKILL_ARCHIVED_AS is unsupported by current schema.",
  };
}

function mockSkillArchiveProposalsExecuted() {
  const payload = mockSkillArchiveProposals();
  const executed = payload.proposals[0] as Record<string, unknown>;
  executed.execution = {
    executable: false,
    execution_state: "archived",
    outcome_review_status: "verified",
    last_decision: "archive_skill",
    archived_candidate_id: "skill-b",
    tombstone_id: "tomb_sap_test",
    blocked_reason: null,
    last_executed_at: "2026-07-12T10:00:00Z",
  };
  executed.outcome_review = {
    review_id: "saor_test_verified",
    status: "verified",
    recommended_action: "No action required. Archive outcome is internally consistent.",
    inconsistencies: [],
    missing_signals: [],
  };
  return payload;
}

const mockMoves = {
  agent_level: 1,
  slot_capacity: 4,
  total: 1,
  skills: [
    {
      id: "skill-debug",
      name: "Debug Checklist",
      purpose: "Step through debugging checklist before answering.",
      domain: "coding",
      status: "probation",
      trust_level: "untrusted",
      usage: {
        usage_count: 0,
        helped_count: 0,
        hurt_count: 0,
        irrelevant_count: 0,
        last_used_at: null,
        last_task_id: null,
      },
      readiness_label: "unproven",
      readiness_reason: "No battle usage yet.",
      lifecycle_proposal: "keep_unproven",
      lifecycle_proposal_reason: "No battle usage yet.",
      allowed_lifecycle_actions: [],
    },
  ],
};

test.describe("Battle Console growth panel", () => {
  test("refreshes growth state after scored battle without recompute-level", async ({ page }) => {
    const requestedUrls: string[] = [];
    let summaryCalls = 0;
    let battleCompleted = false;

    await page.route("**/*", async (route) => {
      const url = route.request().url();
      requestedUrls.push(url);

      if (url.includes("/api/agent/recompute-level")) {
        await route.fulfill({ status: 500, body: "recompute should not be called" });
        return;
      }

      if (url.includes("/api/moves")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockMoves),
        });
        return;
      }

      if (url.includes("/api/agent/summary")) {
        summaryCalls += 1;
        const totalXp = battleCompleted ? 83 : 0;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(summaryBody(totalXp)),
        });
        return;
      }

      if (url.includes("/api/agent/evolution-readiness")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockEvolutionReadiness),
        });
        return;
      }

      if (url.includes("/api/agent/evolution-signal-integration-audit")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
        });
        return;
      }

      if (url.includes("/api/agent/living-state")) {
        const totalXp = battleCompleted ? 83 : 0;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockLivingState(totalXp, { withRisk: true })),
        });
        return;
      }

      if (url.includes("/api/agent/brain-health")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockBrainHealth({ degraded: true })),
        });
        return;
      }

      if (url.includes("/api/agent/brain-dedupe-proposals")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockBrainDedupeProposals()),
        });
        return;
      }

      if (url.includes("/api/agent/brain-repair-proposals")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockBrainRepairProposals()),
        });
        return;
      }

      if (url.includes("/api/agent/dedupe-link-influence-readiness")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockDedupeLinkReadiness()),
        });
        return;
      }

      if (url.includes("/api/tasks") && route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(
            battleCompleted
              ? { tasks: [completedTaskWithMoves], limit: 50, offset: 0, total: 1 }
              : emptyTasks,
          ),
        });
        return;
      }

      if (url.includes("/api/tasks") && route.request().method() === "POST") {
        battleCompleted = true;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 83,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "Check imports first.",
            selection_mode: "autonomous",
            selection_reason: 'Prompt/domain match: "debug"',
            move_usage: completedTaskWithMoves.move_usage,
            post_battle_learning: mockPostBattleLearning,
          }),
        });
        return;
      }

      await route.continue();
    });

    await page.goto("/battle-console");
    await expect(page.getByTestId("agent-growth-total-xp")).toHaveText("0");

    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();

    await expect(page.getByTestId("agent-growth-total-xp")).toHaveText("83");
    await expect(page.locator(".battle-growth-stage")).toHaveText("Hatchling");
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(requestedUrls.some((u) => u.includes("/api/agent/recompute-level"))).toBe(false);
    expect(summaryCalls).toBeGreaterThanOrEqual(2);
  });
});

test.describe("Battle Console autonomous moves", () => {
  async function stubRoutes(
    page: import("@playwright/test").Page,
    options?: {
      capturePost?: (body: Record<string, unknown>) => void;
      postBattleLearning?: typeof mockPostBattleLearning;
    },
  ) {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0, { withRisk: true })),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth({ degraded: true })),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/dedupe-link-influence-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockDedupeLinkReadiness()),
      }),
    );
    await page.route("**/api/tasks*", async (route) => {
      if (route.request().method() === "POST") {
        const postBody = route.request().postDataJSON() as Record<string, unknown>;
        options?.capturePost?.(postBody);
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            task_id: "task-1",
            status: "completed",
            xp_delta: 10,
            attempt_status: "completed",
            evaluation_status: "scored",
            output: "ok",
            selection_mode: postBody.skill_ids ? "operator_forced" : "autonomous",
            selection_reason: postBody.skill_ids
              ? "Operator/debug override"
              : 'Prompt/domain match: "debug"',
            move_usage: postBody.skill_ids ? completedTaskWithMoves.move_usage : [],
            post_battle_learning: options?.postBattleLearning ?? mockPostBattleLearning,
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          tasks: [
            options?.postBattleLearning
              ? { ...completedTaskWithMoves, post_battle_learning: options.postBattleLearning }
              : completedTaskWithMoves,
          ],
          limit: 50,
          offset: 0,
          total: 1,
        }),
      });
    });
  }

  test("defaults to autonomous move selection messaging", async ({ page }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");

    await expect(page.getByTestId("battle-autonomous-lead")).toContainText(
      "AgentMon chooses its own moves",
    );
    await expect(page.getByTestId("battle-debug-override")).toBeVisible();
    await expect(page.getByTestId("battle-move-suggestions")).toHaveCount(0);
  });

  test("manual selection is labeled debug override and collapsed by default", async ({ page }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");

    const override = page.getByTestId("battle-debug-override");
    await expect(override).toContainText("Debug override: force moves for this battle");
    await expect(page.getByTestId("battle-move-skill-debug")).not.toBeVisible();

    await override.locator("summary").click();
    await expect(page.getByTestId("battle-move-skill-debug")).toBeVisible();
  });

  test("submits battle without selecting moves", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;
    await stubRoutes(page, {
      capturePost: (body) => {
        postBody = body;
      },
    });

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(postBody).not.toBeNull();
    expect(postBody).not.toHaveProperty("skill_ids");
  });

  test("shows AgentMon-chosen moves and reasons after battle", async ({ page }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();

    await expect(page.locator(".battle-result-section").getByTestId("battle-move-outcomes")).toBeVisible();
    await expect(page.locator(".battle-result-section").getByTestId("battle-selection-mode")).toContainText("autonomous");
    await expect(page.getByTestId("battle-move-outcome-skill-debug").first()).toContainText(
      "Debug Checklist",
    );
    await expect(page.getByTestId("battle-move-outcome-skill-debug").first()).toContainText("helped");
  });

  test("debug override submits operator_forced skill_ids", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;
    await stubRoutes(page, {
      capturePost: (body) => {
        postBody = body;
      },
    });

    await page.goto("/battle-console");
    await page.getByTestId("battle-debug-override").locator("summary").click();
    await page.getByTestId("battle-move-skill-debug").check();
    await expect(page.getByTestId("battle-move-selected-count")).toHaveText("1 / 4 forced");

    await page.locator("#battle-prompt").fill("debug override battle");
    await page.getByRole("button", { name: "Submit" }).click();

    expect(postBody).toMatchObject({ skill_ids: ["skill-debug"] });
  });

  test("does not call lifecycle-action from battle flow", async ({ page }) => {
    const lifecycleCalls: string[] = [];
    await stubRoutes(page);
    await page.route("**/api/moves/*/lifecycle-action", (route) => {
      lifecycleCalls.push(route.request().url());
      void route.fulfill({ status: 500, body: "should not be called" });
    });

    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(lifecycleCalls).toHaveLength(0);
  });

  test("does not auto-use Skillsmith proposed moves", async ({ page }) => {
    let postBody: Record<string, unknown> | null = null;
    await page.route("**/api/moves/skillsmith-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          proposals: [
            {
              id: "proposal-only",
              name: "Proposed Only Move",
              purpose: "Should never be auto-selected in battle.",
              domain: "Debugging",
              procedure: "1. Proposed only.",
              status: "proposed",
              evidence_task_ids: ["task-p1", "task-p2"],
              evidence_task_count: 2,
              confidence: 0.8,
              proposal_reason: "Learned pattern.",
              duplicate_risk: "low",
              safety_notes: "Declarative only.",
            },
          ],
          total: 1,
        }),
      }),
    );
    await stubRoutes(page, {
      capturePost: (body) => {
        postBody = body;
      },
    });

    await page.goto("/battle-console");
    await expect(page.getByText("Proposed Only Move")).not.toBeVisible();
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByRole("heading", { name: "Latest result" })).toBeVisible();

    expect(postBody).not.toBeNull();
    expect(postBody).not.toHaveProperty("skill_ids");
    expect(JSON.stringify(postBody)).not.toContain("proposal-only");
  });

  test("shows post-battle learning summary without operator approval", async ({ page }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();

    const learning = page.getByTestId("post-battle-learning").first();
    await expect(learning).toBeVisible();
    await expect(learning.getByText("1 new move proposal created")).toBeVisible();
    await expect(learning.getByText("1 proposal entered probation")).toBeVisible();
    await expect(learning.getByText(/Mastery review: 1 active move promoted to mastered/i)).toBeVisible();
    await expect(learning.getByText(/Mastery XP: \+100 awarded for mastered move/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /approve learning/i })).toHaveCount(0);
  });

  test("mastery review summary shows mastery XP not evolve-now or avatar regeneration", async ({
    page,
  }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();

    const learning = page.getByTestId("post-battle-learning").first();
    await expect(learning).toBeVisible();
    await expect(learning).not.toContainText(/evolve now/i);
    await expect(learning).not.toContainText(/avatar will regenerate/i);
    await expect(learning).not.toContainText(/avatar/i);
    await expect(learning.getByText(/Mastery XP:/)).toBeVisible();
    await expect(learning.getByText(/Mastery review:/)).not.toContainText(/evolve now/i);
  });

  test("shows evolution readiness inspection without evolve button", async ({ page }) => {
    await stubRoutes(page);
    await page.goto("/battle-console");

    const govPanel = page.getByTestId("evolution-governance-panel");
    await expect(govPanel).toBeVisible();
    await expect(page.getByTestId("evolution-governance-status")).toContainText("Needs more evidence");
    await expect(page.getByTestId("evolution-governance-current-stage")).toContainText("Hatchling");
    await expect(page.getByTestId("evolution-governance-next-stage")).toContainText("Trained");

    const panel = page.getByTestId("evolution-readiness-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-label")).toContainText("Developing");
    await expect(page.getByTestId("evolution-readiness-next-stage")).toContainText("Trained");
    await expect(page.getByTestId("evolution-readiness-missing")).toContainText("20 passed tasks");
    await expect(page.getByTestId("evolution-readiness-brain-health")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-brain-health-gate")).toContainText("Pass");
    await expect(page.getByTestId("evolution-readiness-brain-health-source")).toContainText(
      "healthy",
    );
    await expect(page.getByTestId("evolution-readiness-brain-health-fingerprint")).toContainText(
      "bh_mock_fp",
    );
    await expect(page.getByTestId("evolution-readiness-golden-eval")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-golden-eval-gate")).toContainText(
      "Missing Signal",
    );
    await expect(page.getByTestId("evolution-readiness-golden-eval-fingerprint")).toContainText(
      "ge_mock_fp",
    );
    await expect(page.getByTestId("evolution-readiness-domain-badge")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-domain-badge-not-required")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-domain-badge-decision")).toContainText(
      "Not Required",
    );
    await expect(page.getByRole("button", { name: /grant badge/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /approve badge/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /evolve now/i })).toHaveCount(0);
    await expect(panel).not.toContainText(/avatar will regenerate/i);
    await expect(panel).not.toContainText(/evolution unlocked/i);
  });

  test("shows evolution governance review result with deferred avatar note", async ({ page }) => {
    await stubRoutes(page);
    await page.route("**/api/agent/evolution/review", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          decision: "evolve",
          reason: "Governed evolution approved: Hatchling → Trained.",
          evolved: true,
          previous_stage: "Hatchling",
          new_stage: "Trained",
          current_stage: "Trained",
          candidate_next_stage: "Specialist",
          readiness_label: "near_evolution",
          readiness_score: 0.92,
          met_requirements: ["1,200 XP", "20 passed tasks"],
          missing_requirements: [],
          blocking_reasons: [],
          missing_signals: ["brain_health", "golden_eval_status"],
          evidence_summary: mockEvolutionReadiness.evidence_summary,
          evolution_event_id: "evt-1",
          governance_actor: "evolution_governance",
          avatar_update_note: "Avatar update pending future directive.",
          inspection_note:
            "Evolution achieved: Hatchling → Trained. Avatar update pending future directive.",
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-governance-review-btn")).toBeVisible();
    await page.getByTestId("evolution-governance-review-btn").click();

    await expect(page.getByTestId("evolution-governance-achieved")).toContainText(
      "Hatchling → Trained",
    );
    await expect(page.getByTestId("evolution-governance-avatar-note")).toContainText(
      "Avatar update pending future directive.",
    );
    await expect(page.getByTestId("evolution-governance-panel")).not.toContainText(
      /avatar will regenerate/i,
    );
    await expect(page.getByTestId("evolution-governance-panel")).not.toContainText(/XP reward/i);
  });

  test("shows autonomous evolution summary without manual operator action", async ({ page }) => {
    await stubRoutes(page, { postBattleLearning: mockPostBattleEvolutionLearning });
    await page.goto("/battle-console");
    await page.locator("#battle-prompt").fill("Help me debug this Python traceback");
    await page.getByRole("button", { name: "Submit" }).click();

    const learning = page.getByTestId("post-battle-learning").first();
    await expect(learning).toBeVisible();
    await expect(learning.getByText(/Evolution review: AgentMon evolved from Hatchling to Trained/i)).toBeVisible();
    await expect(learning.getByText(/Avatar genome updated for new stage/i)).toBeVisible();
    await expect(learning.getByText(/Avatar prompt ready for manual image generation/i)).toBeVisible();
    await expect(learning).not.toContainText(/evolve now/i);
    await expect(page.getByRole("button", { name: /approve evolution/i })).toHaveCount(0);
  });

  test("shows avatar genome update pending image generation without regenerate claim", async ({
    page,
  }) => {
    await stubRoutes(page);
    await page.route("**/api/agent/avatar/evolution-genome-review", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          decision: "mutated",
          reason: "Avatar genome mutated for evolution Hatchling → Trained.",
          mutated: true,
          idempotent: false,
          agent_id: agentId,
          evolution_event_id: "evt-1",
          previous_genome_id: "genome-1",
          new_genome_id: "genome-2",
          previous_stage: "Hatchling",
          new_stage: "Trained",
          genome_version: 2,
          consistency: null,
          image_generation_note: "Image regeneration pending future directive.",
          inspection_note:
            "Avatar genome updated from evolution. Image regeneration pending future directive.",
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("avatar-evolution-genome-panel")).toBeVisible();
    await expect(page.getByTestId("avatar-evolution-genome-pending")).toContainText(
      "Image regeneration pending future directive.",
    );
    await page.getByTestId("avatar-evolution-genome-review-btn").click();
    await expect(page.getByTestId("avatar-evolution-genome-updated")).toContainText(
      "Avatar genome updated from evolution.",
    );
    await expect(page.getByTestId("avatar-evolution-genome-panel")).not.toContainText(
      /avatar will regenerate/i,
    );
    await expect(page.getByTestId("avatar-evolution-genome-panel")).not.toContainText(
      /generated avatar/i,
    );
    await expect(page.getByRole("img", { name: /avatar/i })).toHaveCount(0);
  });

  test("shows avatar evolution image prompt-ready state without genome mutation claim", async ({
    page,
  }) => {
    await stubRoutes(page);
    await page.route("**/api/agent/avatar/evolution-image-review", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          decision: "prompt_ready",
          reason: "Evolved avatar prompt ready for manual image generation.",
          generated: true,
          idempotent: false,
          mode: "prompt_only",
          status: "pending_manual_image",
          agent_id: agentId,
          evolution_event_id: "evt-1",
          avatar_genome_id: "genome-2",
          genome_version: 2,
          avatar_image_id: "img-2",
          image_path: "pending_manual_image/genome-2",
          avatar_prompt: "Base species: fox.",
          prompt_metadata: { locked_traits_preserved: true },
          provider_id: "default_image",
          provider_model: "",
          inspection_note: "Evolved avatar prompt ready for manual image generation.",
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("avatar-evolution-image-panel")).toBeVisible();
    await page.getByTestId("avatar-evolution-image-review-btn").click();
    await expect(page.getByTestId("avatar-evolution-image-prompt-ready")).toContainText(
      "Evolved avatar prompt ready for manual image generation.",
    );
    await expect(page.getByTestId("avatar-evolution-image-panel")).not.toContainText(
      /genome updated/i,
    );
    await expect(page.getByTestId("avatar-evolution-image-panel")).not.toContainText(
      /genome mutated/i,
    );
  });

  test("shows evolved avatar image generated state", async ({ page }) => {
    await stubRoutes(page);
    await page.route("**/api/agent/avatar/evolution-image-review", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          decision: "generated",
          reason: "Evolved avatar image generated.",
          generated: true,
          idempotent: false,
          mode: "provider",
          status: "generated",
          agent_id: agentId,
          evolution_event_id: "evt-1",
          avatar_genome_id: "genome-2",
          genome_version: 2,
          avatar_image_id: "img-2",
          image_path: "/avatars/genome-2.png",
          avatar_prompt: "Base species: fox.",
          prompt_metadata: { locked_traits_preserved: true },
          provider_id: "default_image",
          provider_model: "dall-e-2",
          inspection_note: "Evolved avatar image generated.",
        }),
      }),
    );
    await page.goto("/battle-console");
    await page.getByTestId("avatar-evolution-image-review-btn").click();
    await expect(page.getByTestId("avatar-evolution-image-generated")).toContainText(
      "Evolved avatar image generated.",
    );
  });
});

test.describe("Living State panel", () => {
  test("renders living state panel with timeline on battle console", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(83)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(83, { withRisk: true })),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ tasks: [completedTaskWithMoves], limit: 50, offset: 0, total: 1 }),
      }),
    );

    await page.goto("/battle-console");
    await expect(page.getByTestId("living-state-panel")).toBeVisible();
    await expect(page.getByText("AgentMon Living State")).toBeVisible();
    await expect(page.getByTestId("living-state-timeline")).toBeVisible();
    await expect(page.getByTestId("living-state-timeline")).toContainText("Battle completed");
  });

  test("renders risk signals when present and has no mutation controls", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0, { withRisk: true })),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth({ degraded: true })),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    await expect(page.getByTestId("living-state-risks")).toContainText("Missing signal");
    await expect(page.getByTestId("living-state-panel")).not.toContainText(/evolve now/i);
    await expect(page.getByTestId("living-state-panel")).not.toContainText(/force.*move/i);
    await expect(
      page.getByTestId("living-state-panel").getByRole("button", { name: /generate.*avatar/i }),
    ).toHaveCount(0);
    await expect(page.getByRole("button", { name: /approve.*move/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /force mastery/i })).toHaveCount(0);
  });
});

test.describe("Brain Health panel", () => {
  test("renders Brain Health panel with missing signals and degraded status", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0, { withRisk: true })),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth({ degraded: true })),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    await expect(page.getByTestId("brain-health-panel")).toBeVisible();
    await expect(page.getByText("Brain Health")).toBeVisible();
    await expect(page.getByTestId("brain-health-overall")).toContainText("degraded");
    await expect(page.getByTestId("brain-health-missing-signals")).toContainText("conflict_count");
    await expect(page.getByTestId("brain-health-risks")).toContainText("Semantic search degraded");
  });

  test("Brain Health panel has no repair or mutation controls", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-health-panel");
    await expect(panel).toBeVisible();
    await expect(panel).not.toContainText(/repair.*brain/i);
    await expect(panel).not.toContainText(/prune.*graph/i);
    await expect(panel).not.toContainText(/merge.*duplicate/i);
    await expect(panel).not.toContainText(/reindex.*embedding/i);
    await expect(panel.getByRole("button")).toHaveCount(0);
  });

  test("renders dedupe-link influence as visibility-only in Brain Health", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/dedupe-link-influence-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockDedupeLinkReadiness()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const section = page.getByTestId("brain-health-dedupe-links");
    await expect(section).toBeVisible();
    await expect(page.getByTestId("brain-health-dedupe-influence-note")).toContainText(
      "Readiness influence: visible only",
    );
    await expect(section).not.toContainText(/apply influence/i);
    await expect(section).not.toContainText(/use in selector/i);
  });

  test("Brain Repair Proposals panel renders recommendations", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-repair-proposals-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByRole("heading", { name: "Brain Repair Proposals" })).toBeVisible();
    await expect(panel.getByTestId("brain-repair-recommended-action")).toContainText(
      "Investigate embedding coverage",
    );
    await expect(panel.getByText("low", { exact: true })).toBeVisible();
    await expect(panel.getByText("proposed", { exact: true })).toBeVisible();
  });

  test("Brain Repair Proposals panel has no repair controls", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-repair-proposals-panel");
    await expect(panel).toBeVisible();
    await expect(panel).not.toContainText(/repair all/i);
    await expect(panel).not.toContainText(/auto-fix/i);
    await expect(panel).not.toContainText(/prune now/i);
    await expect(panel).not.toContainText(/merge now/i);
    await expect(panel).not.toContainText(/reindex now/i);
    await expect(panel.getByRole("button")).toHaveCount(0);
  });

  test("Brain Repair panel shows executable sync-gap proposal and scoped repair button", async ({
    page,
  }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals({ withSyncGap: true })),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-repair-proposals-panel");
    await expect(panel).toBeVisible();
    await expect(panel.getByTestId("brain-repair-executable-repair_sqlite_kuzu_sync_gap")).toContainText(
      "executable: yes",
    );
    await expect(panel.getByTestId("brain-repair-executable-review_embedding_missing_signal")).toContainText(
      "executable: no",
    );
    await expect(panel.getByTestId("brain-repair-kuzu-projection-btn")).toHaveText(
      "Repair Kuzu projection",
    );
    await expect(panel.getByRole("button")).toHaveCount(1);
  });

  test("Brain Repair execution result renders after scoped repair", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals({ withSyncGap: true, withEmbeddingMissing: false })),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals/brp_test_sync_gap/execute", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          proposal_id: "brp_test_sync_gap",
          proposal_type: "repair_sqlite_kuzu_sync_gap",
          decision: "execute_repair",
          actor: "graph_curator_governance",
          affected_refs: [{ type: "graph", id: "sqlite_kuzu_sync" }],
          repaired_refs: [{ type: "task", id: "task-1" }],
          skipped_refs: [],
          blocked_refs: [],
          reason: null,
          created_at: "2026-01-01T00:00:00Z",
        }),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    await page.getByTestId("brain-repair-kuzu-projection-btn").click();
    await expect(page.getByTestId("brain-repair-execution-result")).toContainText(
      "Last repair: execute_repair",
    );
    await expect(page.getByTestId("brain-repair-execution-result")).toContainText("repaired 1");
  });
});

test.describe("Brain Dedupe Proposals panel", () => {
  test("renders candidate pair, executable status, and link button for supported proposals", async ({
    page,
  }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals({ includeUnsupported: true })),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-dedupe-proposals-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByRole("heading", { name: "Brain Dedupe Proposals" })).toBeVisible();
    const skillItem = panel.getByTestId("brain-dedupe-proposal-duplicate_skills");
    await expect(skillItem.getByTestId("brain-dedupe-candidate-pair")).toContainText("Debug Checklist");
    await expect(skillItem.getByTestId("brain-dedupe-reasons")).toContainText("Normalized names match");
    await expect(skillItem.getByTestId("brain-dedupe-embedding-similarity")).toContainText(
      "missing_signal",
    );
    await expect(panel.getByTestId("brain-dedupe-executable-duplicate_skills")).toContainText(
      "executable: yes",
    );
    await expect(panel.getByTestId("brain-dedupe-executable-duplicate_knowledge_claims")).toContainText(
      "executable: no",
    );
    await expect(skillItem.getByTestId("brain-dedupe-link-evidence-btn")).toHaveText(
      "Link duplicate evidence",
    );
    await expect(panel).not.toContainText(/merge now/i);
    await expect(panel).not.toContainText(/auto merge/i);
    await expect(panel).not.toContainText(/delete duplicate/i);
    await expect(panel).not.toContainText(/archive duplicate/i);
    await expect(panel).not.toContainText(/dedupe now/i);
  });

  test("renders readiness-derived explanation on dedupe proposals", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    const panel = page.getByTestId("brain-dedupe-proposals-panel");
    await expect(panel.getByTestId("brain-dedupe-readiness-influence")).toContainText(
      "Readiness influence: visible only",
    );
    await expect(panel.getByTestId("brain-dedupe-readiness-influence")).toContainText(
      "ready_for_proposal_influence",
    );
    await expect(panel).not.toContainText(/apply influence/i);
    await expect(panel).not.toContainText(/auto-dedupe/i);
  });

  test("executes link and renders execution result", async ({ page }) => {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals/bdp_test_duplicate_skills/execute", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          proposal_id: "bdp_test_duplicate_skills",
          proposal_type: "duplicate_skills",
          decision: "execute_link",
          actor: "graph_deduper_governance",
          candidate_refs: [
            { type: "skill", id: "skill-a" },
            { type: "skill", id: "skill-b" },
          ],
          linked_refs: [
            { type: "skill", id: "skill-a" },
            { type: "skill", id: "skill-b" },
          ],
          skipped_refs: [],
          blocked_refs: [],
          reason: "governance_approved_non_destructive_duplicate_link",
          warning: false,
          created_at: "2026-07-11T12:00:00Z",
        }),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );

    await page.goto("/battle-console");
    await page.getByTestId("brain-dedupe-link-evidence-btn").click();
    await expect(page.getByTestId("brain-dedupe-execution-result")).toContainText(
      "Last link: execute_link",
    );
    await expect(page.getByTestId("brain-dedupe-execution-result")).toContainText("linked 2");
  });
});

test.describe("Dedupe Link Readiness panel", () => {
  async function stubReadinessRoutes(page: import("@playwright/test").Page) {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/dedupe-link-influence-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockDedupeLinkReadiness()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );
  }

  test("renders readiness with label, blockers, future-only influences and no action controls", async ({
    page,
  }) => {
    await stubReadinessRoutes(page);
    await page.goto("/battle-console");

    const panel = page.getByTestId("dedupe-link-readiness-panel");
    await expect(panel).toBeVisible();

    const item = page.getByTestId("dedupe-link-readiness-item-SKILL_DUPLICATES_SKILL");
    await expect(item).toBeVisible();
    await expect(page.getByTestId("dedupe-link-readiness-item-label")).toContainText(
      "ready_for_health_influence",
    );
    await expect(page.getByTestId("dedupe-link-readiness-blocking-reasons")).toContainText(
      "future governance review only",
    );

    const future = page.getByTestId("dedupe-link-readiness-allowed-future");
    await expect(future).toContainText("future-only");
    await expect(future).toContainText("brain_health_scoring");
    await expect(page.getByTestId("dedupe-link-readiness-influence-note")).toContainText(
      "Readiness influence: visible only",
    );
    await expect(page.getByTestId("dedupe-link-readiness-candidate-refs")).toContainText(
      "Focused Pytest Triage",
    );

    // Inspection-only: no execution / mutation controls exist in the panel.
    await expect(panel.getByRole("button")).toHaveCount(0);
    await expect(panel).not.toContainText(/apply influence/i);
    await expect(panel).not.toContainText(/use in selector/i);
    await expect(panel).not.toContainText(/archive duplicate/i);
    await expect(panel).not.toContainText(/merge duplicate/i);
    await expect(panel).not.toContainText(/auto-dedupe/i);
    await expect(panel).not.toContainText(/fix now/i);
  });
});

test.describe("Skill Archive Proposals panel", () => {
  async function stubArchiveRoutes(page: import("@playwright/test").Page) {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/dedupe-link-influence-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockDedupeLinkReadiness()),
      }),
    );
    await page.route(/\/api\/agent\/skill-archive-proposals(?:\?.*)?$/, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveProposals()),
      }),
    );
    await page.route("**/api/agent/skill-archive-outcome-reviews**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveOutcomeReviews()),
      }),
    );
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );
  }

  test("renders governed archive proposals with scoped execution control", async ({
    page,
  }) => {
    await stubArchiveRoutes(page);
    await page.route("**/api/agent/skill-archive-proposals/sap_test_archive_candidate/execute", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          proposal_id: "sap_test_archive_candidate",
          proposal_type: "archive_duplicate_skill_candidate",
          decision: "archive_skill",
          actor: "librarian_archive_governance",
          candidate_skill: { type: "skill", id: "skill-b", name: "Pytest Failure Triage" },
          retain_skill: { type: "skill", id: "skill-a", name: "Focused Pytest Triage" },
          tombstone_id: "tomb_sap_test",
          reason: "governance_approved_non_destructive_archive",
          created_at: "2026-07-12T10:00:00Z",
        }),
      }),
    );
    await page.goto("/battle-console");

    const panel = page.getByTestId("skill-archive-proposals-panel");
    await expect(panel).toBeVisible({ timeout: 15_000 });
    await expect(panel.getByRole("heading", { name: "Skill Archive Proposals" })).toBeVisible({
      timeout: 15_000,
    });

    const archiveItem = page.getByTestId("skill-archive-proposal-archive_duplicate_skill_candidate");
    await expect(archiveItem).toBeVisible({ timeout: 15_000 });
    await expect(archiveItem.getByTestId("skill-archive-candidate-retain")).toContainText("Pytest Failure Triage");
    await expect(archiveItem.getByTestId("skill-archive-candidate-retain")).toContainText("Focused Pytest Triage");
    await expect(archiveItem.getByTestId("skill-archive-execution-supported")).toContainText(
      "Executable: yes",
    );
    await expect(page.getByTestId("skill-archive-proposals-note")).toContainText("Governed archive execution");

    const blocked = page.getByTestId("skill-archive-proposal-blocked_due_to_pinned_or_mastered_skill");
    await expect(blocked).toBeVisible();
    await expect(blocked.getByTestId("skill-archive-blocking-reasons")).toContainText("Skill is pinned");
    await expect(blocked.getByTestId("skill-archive-execution-supported")).toContainText(
      "Executable: no",
    );

    const archiveBtn = archiveItem.getByTestId("skill-archive-duplicate-btn");
    await expect(archiveBtn).toBeVisible();
    await expect(archiveBtn).toHaveText("Archive duplicate skill");
    await archiveBtn.click();
    await expect(archiveItem.getByTestId("skill-archive-execution-result")).toContainText(
      "archive_skill",
    );

    await expect(blocked.getByTestId("skill-archive-duplicate-btn")).toHaveCount(0);
    await expect(panel).not.toContainText(/delete skill/i);
    await expect(panel).not.toContainText(/merge skill/i);
    await expect(panel).not.toContainText(/auto archive/i);
    await expect(panel).not.toContainText(/archive all/i);
    await expect(panel).not.toContainText(/quarantine now/i);
    await expect(panel).not.toContainText(/forget move/i);
  });

  test("renders archive outcome review panel without repair controls", async ({ page }) => {
    await stubArchiveRoutes(page);
    await page.goto("/battle-console");

    const panel = page.getByTestId("archive-outcome-review-panel");
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("heading", { name: "Archive Outcome Review" })).toBeVisible({
      timeout: 20000,
    });
    await expect(page.getByTestId("archive-outcome-review-verified")).toBeVisible();
    await expect(page.getByTestId("archive-outcome-candidate-retain")).toContainText(
      "Pytest Failure Triage",
    );
    await expect(page.getByTestId("archive-outcome-tombstone")).toContainText("tomb_sap_test");
    await expect(page.getByTestId("archive-outcome-selector")).toContainText("ineligible");
    await expect(panel).not.toContainText(/repair archive/i);
    await expect(panel).not.toContainText(/retry archive/i);
    await expect(panel).not.toContainText(/archive again/i);
  });

  test("executed archive proposal hides archive button and shows outcome review", async ({
    page,
  }) => {
    await stubArchiveRoutes(page);
    await page.route(/\/api\/agent\/skill-archive-proposals(?:\?.*)?$/, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveProposalsExecuted()),
      }),
    );
    await page.goto("/battle-console");

    const archiveItem = page.getByTestId("skill-archive-proposal-archive_duplicate_skill_candidate");
    await expect(archiveItem.getByTestId("skill-archive-execution-supported")).toContainText(
      "Executable: no",
      { timeout: 15_000 },
    );
    await expect(archiveItem.getByTestId("skill-archive-execution-state")).toContainText(
      "Execution state: archived",
    );
    await expect(archiveItem.getByTestId("skill-archive-outcome-review-status")).toContainText(
      "Outcome review: verified",
    );
    await expect(archiveItem.getByTestId("skill-archive-duplicate-btn")).toHaveCount(0);
  });

  test("inconsistent archive outcome renders warning text", async ({ page }) => {
    await stubArchiveRoutes(page);
    await page.route("**/api/agent/skill-archive-outcome-reviews**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveOutcomeReviews({ status: "inconsistent" })),
      }),
    );
    await page.goto("/battle-console");

    const panel = page.getByTestId("archive-outcome-review-panel");
    await expect(page.getByTestId("archive-outcome-review-inconsistent")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByTestId("archive-outcome-inconsistencies")).toContainText(
      "Investigate archive outcome integrity",
    );
    await expect(panel).not.toContainText(/repair archive/i);
  });

  test("kuzu limited state renders honestly in archive outcome review", async ({ page }) => {
    await stubArchiveRoutes(page);
    await page.route("**/api/agent/skill-archive-outcome-reviews**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveOutcomeReviews({ kuzuLimited: true })),
      }),
    );
    await page.goto("/battle-console");

    await expect(page.getByTestId("archive-outcome-kuzu")).toContainText("limited", {
      timeout: 15_000,
    });
    await expect(page.getByTestId("archive-outcome-kuzu")).toContainText("SKILL_ARCHIVED_AS: unsupported");
  });
});

test.describe("Evolution Signal Integration panel", () => {
  async function stubSignalAuditRoutes(page: import("@playwright/test").Page) {
    await page.route("**/api/moves", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockMoves),
      }),
    );
    await page.route("**/api/agent/summary", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(summaryBody(0)),
      }),
    );
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionReadiness),
      }),
    );
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvolutionSignalIntegrationAudit()),
      }),
    );
    await page.route("**/api/agent/living-state", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockLivingState(0)),
      }),
    );
    await page.route("**/api/agent/brain-health", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainHealth()),
      }),
    );
    await page.route("**/api/agent/brain-repair-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainRepairProposals()),
      }),
    );
    await page.route("**/api/agent/brain-dedupe-proposals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockBrainDedupeProposals()),
      }),
    );
    await page.route("**/api/agent/dedupe-link-influence-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockDedupeLinkReadiness()),
      }),
    );
    await page.route(/\/api\/agent\/skill-archive-proposals(?:\?.*)?$/, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveProposals()),
      }),
    );
    await page.route("**/api/agent/skill-archive-outcome-reviews**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockSkillArchiveOutcomeReviews()),
      }),
    );
    await page.route("**/api/agent/provider-evaluator-confidence-evidence**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockEvaluationTrustEvidence),
      }),
    );
    await page.route("**/api/agent/golden-eval-runs**", async (route) => {
      if (route.request().method() === "POST") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            run_id: "ger-live-1",
            governance_decision: "execute",
            run_status: "completed",
            suite_id: "core-specialist",
            suite_version: "1",
            score: 87.5,
            benchmark_passed: true,
            gate_eligible: true,
            confidence_evidence_id: "pece_golden_1",
            blocking_reasons: [],
            case_counts: { passed: 14, failed: 2, invalid: 0, required: 16, completed: 16 },
            aggregation: {
              passed_case_count: 14,
              failed_case_count: 2,
              invalid_case_count: 0,
              required_case_count: 16,
              domain_results: {
                simple_factual: { pass_count: 3, fail_count: 0, sample_count: 3 },
                formatting: { pass_count: 2, fail_count: 1, sample_count: 3 },
              },
            },
            main_provider_id: "default_chat",
            evaluator_provider_id: "default_chat",
            evaluator_agent_id: "golden_eval_evaluator",
            selected_by_readiness: true,
            is_authoritative: true,
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          runs: [
            {
              run_id: "ger-live-1",
              governance_decision: "execute",
              run_status: "completed",
              suite_id: "core-specialist",
              suite_version: "1",
              score: 87.5,
              benchmark_passed: true,
              gate_eligible: true,
              confidence_evidence_id: "pece_golden_1",
              blocking_reasons: [],
              case_counts: { passed: 14, failed: 2, invalid: 0, required: 16, completed: 16 },
              aggregation: {
                passed_case_count: 14,
                failed_case_count: 2,
                invalid_case_count: 0,
                required_case_count: 16,
                domain_results: {
                  simple_factual: { pass_count: 3, fail_count: 0, sample_count: 3 },
                  formatting: { pass_count: 2, fail_count: 1, sample_count: 3 },
                },
              },
              main_provider_id: "default_chat",
              evaluator_provider_id: "default_chat",
              evaluator_agent_id: "golden_eval_evaluator",
              selected_by_readiness: true,
              is_authoritative: true,
            },
          ],
        }),
      });
    });
    await page.route("**/api/tasks*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(emptyTasks),
      }),
    );
    await page.route("**/api/agent/golden-eval-remediation-campaigns**", async (route) => {
      if (route.request().method() === "POST") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            campaign_id: "grc-stub",
            governance_decision: "execute",
            status: "running",
            source_run_id: "ger-live-1",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          campaigns: [
            {
              campaign_id: "grc-stub",
              governance_decision: "execute",
              status: "completed",
              source_run_id: "ger-live-1",
              suite_id: "core-specialist",
              suite_version: "1",
              policy_version: "ge-remediation-v1",
              task_count: 8,
              completed_task_count: 8,
              trusted_success_count: 7,
              trusted_failure_count: 1,
              untrusted_result_count: 0,
              critical_truth_failure_count: 0,
              rerun_eligible: false,
              rerun_run_id: null,
              progress: {
                categories: {
                  "geg-fmt": {
                    taxonomy_category: "formatting",
                    trusted_success_count: 4,
                    selected_task_count: 4,
                    decision: "satisfied",
                  },
                  "geg-fact": {
                    taxonomy_category: "simple_factual",
                    trusted_success_count: 3,
                    selected_task_count: 4,
                    decision: "satisfied",
                  },
                },
              },
              blocking_reasons: [],
            },
          ],
        }),
      });
    });
    await page.route("**/api/agent/failure-lessons**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ total: 0, lessons: [] }),
      });
    });
    await page.route("**/api/agent/routerbot-capability-comparisons**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          comparisons: [
            {
              comparison_id: "rbcmp-d097v-live",
              request_id: "d097-routerbot-frontier-1",
              suite_id: "routerbot-remediation-comparison",
              suite_version: "1",
              status: "completed",
              policy_version: "routerbot-frontier-selection-v1",
              decision: "all_routerbot_candidates_noncompliant",
              baseline_route: "review",
              baseline_model: "review",
              baseline_provider: "routerbot",
              routerbot_endpoint: "https://atlas-2.tail1a5964.ts.net:10000/v1",
              routerbot_health: { health_status: "healthy" },
              circuit_state: { state: "healthy" },
              lm_studio_failsafe: { healthy: true },
              confirmation_decision: "",
              candidates: [
                {
                  candidate_id: "rb-review",
                  route: "review",
                  requested_model_id: "review",
                  resolved_model_id: "review",
                  eligibility: "eligible",
                  metrics: {
                    trusted_success_ratio: 0.5,
                    response_mode_correct_rate: 0.9,
                    evaluator_shape_rate: 0.05,
                    critical_truth_failures: 0,
                    paired_win_rate_excluding_ties: 0.4,
                    median_latency: 1200,
                  },
                },
                {
                  candidate_id: "rb-cheap",
                  route: "cheap",
                  requested_model_id: "cheap",
                  resolved_model_id: "cheap",
                  eligibility: "eligible",
                  metrics: {
                    trusted_success_ratio: 0.4,
                    response_mode_correct_rate: 0.85,
                    evaluator_shape_rate: 0.1,
                    critical_truth_failures: 1,
                    paired_win_rate_excluding_ties: 0.3,
                    median_latency: 900,
                  },
                },
              ],
              authorization: null,
              fallback_order: ["review", "fallback", "lm_studio_failsafe"],
              estimated_total_cost: 0.0,
              created_at: "2026-07-15T00:00:00Z",
              completed_at: "2026-07-15T01:00:00Z",
            },
          ],
        }),
      });
    });
  }

  test("renders evolution signal integration panel without action controls", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/battle-console");

    const panel = page.getByTestId("evolution-signal-integration-panel");
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("heading", { name: "Evolution Signal Integration" })).toBeVisible();
    await expect(page.getByTestId("evolution-signal-current-stage")).toContainText("Hatchling");
    await expect(page.getByTestId("evolution-signal-target-stage")).toContainText("Trained");
    await expect(page.getByTestId("evolution-signal-readiness-decision")).toContainText("developing");
    await expect(page.getByTestId("evolution-signal-overall-status")).toContainText("degraded");
    await expect(page.getByTestId("evolution-signal-classification-brain_health")).toContainText(
      "integrated",
    );
    await expect(page.getByTestId("evolution-signal-classification-golden_eval")).toContainText(
      "missing",
    );
    await expect(page.getByTestId("evolution-signal-classification-domain_badge")).toBeVisible();
    await expect(
      page.getByTestId("evolution-signal-classification-hallucination_truth_audit"),
    ).toBeVisible();
    await expect(page.getByTestId("evolution-signal-classification-skill_mastery")).toBeVisible();
    await expect(page.getByTestId("evolution-signal-classification-xp_level")).toBeVisible();
    await expect(page.getByTestId("evolution-signal-roles-brain_health")).toContainText(
      "intended: blocking_gate",
    );
    await expect(page.getByTestId("evolution-signal-roles-brain_health")).toContainText(
      "observed: blocking_gate",
    );
    await expect(page.getByTestId("evolution-signal-critical-gaps")).toBeVisible();
    await expect(page.getByTestId("evolution-signal-recommendation")).toContainText(
      /Recommended next integration:/i,
    );
    await expect(panel).not.toContainText(/apply signal/i);
    await expect(panel).not.toContainText(/evolve now/i);
    await expect(panel).not.toContainText(/force evolution/i);
    await expect(panel).not.toContainText(/grant badge/i);
    await expect(panel).not.toContainText(/fix all signals/i);
  });

  test("renders stale and untrusted golden eval classifications", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-signal-integration-audit**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(
          mockEvolutionSignalIntegrationAudit({ goldenClassification: "stale" }),
        ),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-signal-classification-golden_eval")).toContainText(
      "stale",
      { timeout: 15_000 },
    );
  });

  test("renders golden eval gate pass state with run and score", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          golden_eval: {
            ...mockGoldenEvalGate,
            gate_status: "pass",
            required: true,
            satisfied: true,
            selected_run_id: "golden-run-123",
            score: 91.4,
            sample_count: 40,
            fresh: true,
            reliability_status: "reliable",
            calibration_status: "calibrated",
            blocking_reasons: [],
            provenance: [
              { field: "provider_id", status: "present" },
              { field: "model_name", status: "present" },
            ],
          },
          evidence_summary: {
            ...mockEvolutionReadiness.evidence_summary,
            golden_eval_status: "pass",
          },
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-golden-eval-gate")).toContainText("Pass");
    await expect(page.getByTestId("evolution-readiness-golden-eval-run")).toContainText(
      "golden-run-123",
    );
    await expect(page.getByTestId("evolution-readiness-golden-eval-score")).toContainText("91.4%");
    await expect(page.getByTestId("evolution-readiness-golden-eval-reliability")).toContainText(
      "reliable",
    );
  });

  test("renders blocking brain health gate state", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          brain_health: {
            ...mockBrainHealthGate,
            gate_status: "block",
            source_status: "degraded",
            satisfied: false,
            blocking_reasons: [
              "Evolution blocked: Brain Health reports degraded embedding integrity.",
            ],
          },
          blocking_reasons: [
            "Evolution blocked: Brain Health reports degraded embedding integrity.",
          ],
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-brain-health-gate")).toContainText("Block");
    await expect(page.getByTestId("evolution-readiness-brain-health-blocking")).toBeVisible();
  });

  test("renders missing brain health signal honestly", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          missing_signals: ["brain_health", "golden_eval_status"],
          brain_health: {
            classification: "integrated",
            gate_status: "missing_signal",
            source_status: "missing_signal",
            required: true,
            satisfied: false,
            blocking_reasons: [
              "Evolution blocked: authoritative Brain Health evidence is unavailable.",
            ],
            warnings: [],
            provenance: [],
            excluded_categories: [],
            cycle_detected: false,
            gating_categories: [],
          },
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-brain-health-gate")).toContainText(
      "Missing Signal",
    );
  });

  test("evolution readiness panel has no brain health override controls", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/battle-console");
    const panel = page.getByTestId("evolution-readiness-panel");
    await expect(panel).toBeVisible();
    await expect(panel).not.toContainText(/ignore Brain Health/i);
    await expect(panel).not.toContainText(/override health gate/i);
    await expect(panel).not.toContainText(/evolve anyway/i);
    await expect(panel).not.toContainText(/mark healthy/i);
    await expect(panel).not.toContainText(/repair and evolve/i);
    await expect(panel).not.toContainText(/force readiness/i);
  });

  test("agent summary renders evaluation trust evidence without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const panel = page.getByTestId("evaluation-trust-evidence-panel");
    await expect(panel).toBeVisible();
    const record = panel.getByTestId("evaluation-trust-record-pece_test1");
    await expect(record).toBeVisible({ timeout: 20000 });
    await expect(record.locator("dd").filter({ hasText: "default_chat" })).toBeVisible();
    await expect(record.locator("dd").filter({ hasText: "local-model" }).first()).toBeVisible();
    await expect(record.locator("dd").filter({ hasText: "task_evaluator" }).first()).toBeVisible();
    await expect(record.locator("dd").filter({ hasText: "watch" }).first()).toBeVisible();
    await expect(panel.getByText("legacy_missing").first()).toBeVisible();
    await expect(record.getByText("ger-1")).toBeVisible();
    await expect(page.getByTestId("evolution-signal-classification-provider_evaluator_confidence")).toContainText(
      "partial",
    );
    await expect(page.getByRole("button", { name: /mark trusted/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /rerun evaluation/i })).toHaveCount(0);
  });

  test("agent summary renders Golden Eval Runs panel without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/golden-eval-runs**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          runs: [
            {
              run_id: "ger-live-1",
              governance_decision: "execute",
              run_status: "completed",
              suite_id: "core-specialist",
              suite_version: "1",
              score: 87.5,
              case_counts: { passed: 14, failed: 2, invalid: 0, required: 16 },
              aggregation: {
                domain_results: {
                  simple_factual: { pass_count: 3, fail_count: 0, sample_count: 3 },
                  formatting: { pass_count: 2, fail_count: 1, sample_count: 3 },
                },
              },
              confidence_evidence_id: "pece_golden_1",
              main_provider_id: "default_chat",
              evaluator_provider_id: "default_chat",
              evaluator_agent_id: "golden_eval_evaluator",
              selected_by_readiness: true,
            },
          ],
        }),
      });
    });
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const panel = page.getByTestId("golden-eval-runs-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByTestId("golden-eval-runs-suite")).toContainText("core-specialist@1", {
      timeout: 15000,
    });
    await expect(page.getByTestId("golden-eval-runs-status")).toContainText("completed");
    await expect(page.getByTestId("golden-eval-runs-score")).toContainText("87.5");
    await expect(page.getByTestId("golden-eval-runs-cases")).toContainText("pass 14");
    await expect(page.getByTestId("golden-eval-runs-cases")).toContainText("fail 2");
    await expect(page.getByTestId("golden-eval-runs-cases")).toContainText("invalid 0");
    await expect(page.getByTestId("golden-eval-runs-domains")).toContainText("simple_factual");
    await expect(page.getByTestId("golden-eval-runs-pece")).toContainText("pece_golden_1");
    await expect(page.getByTestId("golden-eval-runs-provenance")).toContainText("default_chat");
    await expect(page.getByTestId("golden-eval-runs-selected")).toContainText("yes");
    await expect(page.getByTestId("golden-eval-runs-trigger")).toBeVisible();
    await expect(panel).not.toContainText(/edit score/i);
    await expect(panel).not.toContainText(/mark passed/i);
    await expect(panel).not.toContainText(/trust run/i);
    await expect(panel).not.toContainText(/ignore failed cases/i);
    await expect(panel).not.toContainText(/skip case/i);
    await expect(panel).not.toContainText(/approve evaluator result/i);
    await expect(panel).not.toContainText(/force gate eligible/i);
    await expect(panel).not.toContainText(/evolve now/i);
  });

  test("agent summary renders Golden Eval Remediation panel without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/golden-eval-runs**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          runs: [
            {
              run_id: "ger-failed-source",
              run_status: "completed",
              benchmark_passed: false,
              suite_id: "core-specialist",
              suite_version: "1",
              case_counts: { passed: 10, failed: 6, invalid: 0, required: 16 },
            },
          ],
        }),
      });
    });
    await page.route("**/api/agent/golden-eval-remediation-campaigns**", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            total: 1,
            campaigns: [
              {
                campaign_id: "grc-live-1",
                governance_decision: "execute",
                status: "completed",
                source_run_id: "ger-failed-source",
                suite_id: "core-specialist",
                suite_version: "1",
                policy_version: "ge-remediation-v1",
                task_count: 8,
                completed_task_count: 8,
                trusted_success_count: 7,
                trusted_failure_count: 1,
                untrusted_result_count: 0,
                critical_truth_failure_count: 0,
                rerun_eligible: true,
                rerun_run_id: "ger-rerun-live",
                progress: {
                  categories: {
                    "geg-fmt": {
                      taxonomy_category: "formatting",
                      trusted_success_count: 4,
                      selected_task_count: 4,
                      decision: "satisfied",
                    },
                    "geg-fact": {
                      taxonomy_category: "simple_factual",
                      trusted_success_count: 3,
                      selected_task_count: 4,
                      decision: "satisfied",
                    },
                  },
                },
                blocking_reasons: [],
              },
            ],
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ campaign_id: "grc-new", governance_decision: "execute", status: "running" }),
      });
    });
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const panel = page.getByTestId("golden-eval-remediation-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("golden-eval-remediation-source-run")).toContainText(
      "ger-failed-source",
      { timeout: 15000 },
    );
    await expect(page.getByTestId("golden-eval-remediation-failed-categories")).toContainText(
      "formatting",
    );
    await expect(page.getByTestId("golden-eval-remediation-status")).toContainText("completed");
    await expect(page.getByTestId("golden-eval-remediation-objectives")).toContainText(
      "structured_output_contracts",
    );
    await expect(page.getByTestId("golden-eval-remediation-task-counts")).toContainText("total 8");
    await expect(page.getByTestId("golden-eval-remediation-trusted")).toContainText("success 7");
    await expect(page.getByTestId("golden-eval-remediation-untrusted")).toContainText("0");
    await expect(page.getByTestId("golden-eval-remediation-truth-failures")).toContainText("0");
    await expect(page.getByTestId("golden-eval-remediation-category-progress")).toContainText(
      "formatting",
    );
    await expect(page.getByTestId("golden-eval-remediation-rerun-eligible")).toContainText(
      "eligible",
    );
    await expect(page.getByTestId("golden-eval-remediation-rerun-run")).toContainText(
      "ger-rerun-live",
    );
    await expect(page.getByTestId("golden-eval-remediation-ge-snippet")).toContainText(
      "core-specialist@1",
    );
    await expect(page.getByTestId("golden-eval-remediation-badge-note")).toContainText(
      "separate / unawarded",
    );
    await expect(page.getByTestId("golden-eval-remediation-start")).toBeVisible();
    await expect(panel).not.toContainText(/mark gap resolved/i);
    await expect(panel).not.toContainText(/count task as passed/i);
    await expect(panel).not.toContainText(/edit campaign score/i);
    await expect(panel).not.toContainText(/skip failed practice/i);
    await expect(panel).not.toContainText(/grant badge/i);
    await expect(panel).not.toContainText(/lower benchmark/i);
    await expect(panel).not.toContainText(/change suite/i);
    await expect(panel).not.toContainText(/force rerun/i);
    await expect(panel).not.toContainText(/evolve now/i);
  });

  test("agent summary renders Adaptive Learning Validation without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/golden-eval-runs**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 1,
          runs: [
            {
              run_id: "ger-failed-source",
              run_status: "completed",
              benchmark_passed: false,
              suite_id: "core-specialist",
              suite_version: "1",
              case_counts: { passed: 10, failed: 6, invalid: 0, required: 16 },
            },
          ],
        }),
      });
    });
    await page.route("**/api/agent/golden-eval-remediation-campaigns**", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            total: 1,
            campaigns: [
              {
                campaign_id: "grc-adaptive-1",
                governance_decision: "blocked_no_behavior_delta",
                status: "completed",
                source_run_id: "ger-failed-source",
                suite_id: "core-specialist",
                suite_version: "1",
                policy_version: "adaptive-remediation-v1",
                current_wave: "foundation",
                prompt_contract_status: "isolated",
                evaluator_shape_count: 3,
                provider_capability_decision: "",
                target_holdout_satisfied: false,
                rerun_eligible: false,
                task_count: 10,
                completed_task_count: 10,
                trusted_success_count: 2,
                trusted_failure_count: 8,
                untrusted_result_count: 0,
                critical_truth_failure_count: 0,
                behavior_delta: { behavior_improved: false },
                wave_progress: {
                  foundation: { wave_satisfied: false },
                  transfer: { wave_satisfied: false },
                  target_holdout: { wave_satisfied: false },
                },
                progress: {
                  wave_progress: {
                    foundation: { wave_satisfied: false },
                    transfer: { wave_satisfied: false },
                    target_holdout: { wave_satisfied: false },
                  },
                  evaluator_shape_count: 3,
                },
                blocking_reasons: ["target_holdout_not_satisfied"],
              },
            ],
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ campaign_id: "grc-adaptive-new", status: "running" }),
      });
    });
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const adaptive = page.getByTestId("adaptive-learning-validation");
    await expect(adaptive).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("adaptive-policy-version")).toContainText(
      "adaptive-remediation-v1",
    );
    await expect(page.getByTestId("adaptive-current-wave")).toContainText("foundation");
    await expect(page.getByTestId("adaptive-prompt-contract-status")).toContainText("isolated");
    await expect(page.getByTestId("adaptive-evaluator-shape-count")).toContainText("3");
    await expect(page.getByTestId("adaptive-foundation-progress")).toContainText("in progress");
    await expect(page.getByTestId("adaptive-holdout-satisfied")).toContainText("no");
    await expect(page.getByTestId("adaptive-rerun-eligible")).toContainText("not eligible");
    await expect(adaptive).not.toContainText(/mark improved/i);
    await expect(adaptive).not.toContainText(/fix response/i);
    await expect(adaptive).not.toContainText(/skip foundation/i);
    await expect(adaptive).not.toContainText(/skip transfer/i);
    await expect(adaptive).not.toContainText(/override holdout/i);
    await expect(adaptive).not.toContainText(/change provider/i);
    await expect(adaptive).not.toContainText(/grant badge/i);
    await expect(adaptive).not.toContainText(/evolve now/i);
  });

  test("agent summary renders Learned Constraints panel without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/failure-lessons**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total: 2,
          lessons: [
            {
              lesson_id: "lesson-fmt-1",
              agent_id: "agent-1",
              lesson_type: "formatting_constraint",
              capability_category: "formatting",
              domain: "formatting",
              generalized_instruction:
                "Return syntactically valid JSON when JSON is required.",
              source_battle_count: 3,
              trusted_evidence_count: 3,
              source_mode: "historical_trusted_backfill",
              status: "active",
              trust_status: "trusted",
              rejection_reason: null,
              retrieval_count: 2,
              latest_consumed_battle_id: "probe-fmt-2",
            },
            {
              lesson_id: "lesson-fact-1",
              agent_id: "agent-1",
              lesson_type: "simple_factual_constraint",
              capability_category: "simple_factual",
              domain: "simple_factual",
              generalized_instruction:
                "Use only facts supported by the supplied evidence or clearly established context.",
              source_battle_count: 2,
              trusted_evidence_count: 2,
              source_mode: "historical_trusted_backfill",
              status: "quarantined",
              trust_status: "trusted",
              rejection_reason: "conflicting_active_lessons",
              retrieval_count: 0,
              latest_consumed_battle_id: null,
            },
          ],
        }),
      });
    });
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const panel = page.getByTestId("learned-constraints-panel");
    await expect(panel).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("learned-constraints-active-count")).toContainText("1");
    await expect(page.getByTestId("learned-constraint-lesson-fmt-1")).toContainText("valid JSON");
    await expect(page.getByTestId("learned-constraint-evidence-count").first()).toContainText("3");
    await expect(page.getByTestId("learned-constraint-retrieval-count").first()).toContainText("2");
    await expect(page.getByTestId("learned-constraint-latest-battle").first()).toContainText(
      "probe-fmt-2",
    );
    await expect(page.getByTestId("learned-constraint-quarantined")).toContainText("Quarantined");
    await expect(panel).not.toContainText(/add lesson/i);
    await expect(panel).not.toContainText(/edit lesson/i);
    await expect(panel).not.toContainText(/mark correct/i);
    await expect(panel).not.toContainText(/activate lesson/i);
    await expect(panel).not.toContainText(/inject lesson/i);
    await expect(panel).not.toContainText(/force retrieval/i);
    await expect(panel).not.toContainText(/delete lesson/i);
    await expect(panel).not.toContainText(/apply to benchmark/i);
    await expect(panel).not.toContainText(/grant badge/i);
    await expect(panel).not.toContainText(/evolve now/i);
  });

  test("agent summary renders RouterBot Capability Selection panel without forbidden controls", async ({
    page,
  }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/agent-summary");
    await expect(page.locator(".summary-grid")).toBeVisible({ timeout: 15000 });
    const panel = page.getByTestId("routerbot-capability-selection-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByTestId("routerbot-health")).toContainText("healthy");
    await expect(page.getByTestId("routerbot-baseline")).toContainText("review");
    await expect(page.getByTestId("routerbot-decision")).toContainText(
      "all_routerbot_candidates_noncompliant",
    );
    await expect(page.getByTestId("routerbot-routing-note")).toContainText(
      "Global AgentMon routing is unchanged",
    );
    await expect(page.getByTestId("routerbot-requested-model-review")).toContainText("review");
    await expect(page.getByTestId("routerbot-resolved-model-review")).toContainText("review");
    await expect(page.getByTestId("routerbot-eligibility-review")).toContainText("eligible");
    await expect(page.getByTestId("routerbot-contract-rate-review")).toContainText("90%");
    await expect(page.getByTestId("routerbot-evaluator-shape-rate-review")).toContainText("5%");
    await expect(page.getByTestId("routerbot-truth-failures-cheap")).toContainText("1");
    await expect(page.getByTestId("routerbot-paired-win-rate-review")).toContainText("40%");
    await expect(page.getByTestId("routerbot-latency-review")).toContainText("1200ms");
    await expect(panel).not.toContainText(/make global default/i);
    await expect(panel).not.toContainText(/replace all providers/i);
    await expect(panel).not.toContainText(/mark winner/i);
    await expect(panel).not.toContainText(/force fallback/i);
    await expect(panel).not.toContainText(/grant badge/i);
    await expect(panel).not.toContainText(/run Golden Eval/i);
    await expect(panel).not.toContainText(/evolve now/i);
  });

  test("renders golden eval confidence trusted state", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          golden_eval: {
            ...mockGoldenEvalGate,
            gate_status: "pass",
            required: true,
            satisfied: true,
            selected_run_id: "golden-run-trusted",
            score: 88,
            confidence: {
              decision: "trusted",
              satisfied: true,
              evidence_id: "pece_trusted",
              provider_id: "prov-1",
              model_id: "model-a",
              model_name: "model-a",
              evaluator_agent_id: "task_evaluator",
              reliability_status: "reliable",
              reliability_score: 0.94,
              calibration_status: "calibrated",
              structured_output_valid: true,
              schema_validation_status: "valid",
              fallback_used: false,
              retry_count: 0,
              missing_fields: [],
              blocking_reasons: [],
              warnings: [],
              source_fingerprint: "conf_fp",
            },
          },
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-decision")).toContainText(
      "Trusted",
    );
    await expect(page.getByTestId("evolution-readiness-golden-eval-pece-id")).toContainText("pece_trusted");
  });

  test("renders golden eval missing-evidence confidence state", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          golden_eval: {
            ...mockGoldenEvalGate,
            gate_status: "untrusted",
            required: true,
            satisfied: false,
            selected_run_id: "golden-run-missing",
            confidence: {
              ...mockGoldenEvalGate.confidence,
              decision: "missing_evidence",
              blocking_reasons: ["Golden Eval run is missing required confidence evidence."],
            },
          },
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-decision")).toContainText(
      "Missing Evidence",
    );
  });

  test("renders golden eval legacy-missing confidence state", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-decision")).toContainText(
      "Legacy Missing",
    );
  });

  test("renders invalid structured output and failed calibration confidence states", async ({ page }) => {
    for (const [decision, label] of [
      ["invalid_structured_output", "Invalid Structured Output"],
      ["failed_calibration", "Failed Calibration"],
      ["insufficient_reliability", "Insufficient Reliability"],
    ] as const) {
      await stubSignalAuditRoutes(page);
      await page.route("**/api/agent/evolution-readiness", (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            ...mockEvolutionReadiness,
            golden_eval: {
              ...mockGoldenEvalGate,
              gate_status: "untrusted",
              required: true,
              satisfied: false,
              selected_run_id: `run-${decision}`,
              confidence: {
                ...mockGoldenEvalGate.confidence,
                decision,
                blocking_reasons: [`Blocked due to ${decision}.`],
              },
            },
          }),
        }),
      );
      await page.goto("/battle-console");
      await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-decision")).toContainText(
        label,
      );
    }
  });

  test("renders fallback retry and missing fields in confidence section", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          golden_eval: {
            ...mockGoldenEvalGate,
            gate_status: "pass",
            selected_run_id: "golden-fallback",
            confidence: {
              decision: "trusted",
              satisfied: true,
              evidence_id: "pece_fb",
              provider_id: "prov-fallback",
              model_name: "fallback-model",
              evaluator_agent_id: "task_evaluator",
              reliability_status: "reliable",
              calibration_status: "calibrated",
              structured_output_valid: true,
              schema_validation_status: "valid",
              fallback_used: true,
              retry_count: 2,
              missing_fields: ["runtime_confidence"],
              blocking_reasons: [],
              warnings: [],
              source_fingerprint: "conf_fb",
            },
          },
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-fallback")).toContainText(
      "Fallback: yes",
    );
    await expect(page.getByTestId("evolution-readiness-golden-eval-confidence-missing")).toContainText(
      "runtime_confidence",
    );
  });

  test("confidence panel has no forbidden trust override controls", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/battle-console");
    const panel = page.getByTestId("evolution-readiness-panel");
    await expect(panel).not.toContainText(/trust evaluator/i);
    await expect(panel).not.toContainText(/approve provider/i);
    await expect(panel).not.toContainText(/override confidence/i);
    await expect(panel).not.toContainText(/ignore calibration/i);
    await expect(panel).not.toContainText(/accept legacy run/i);
    await expect(panel).not.toContainText(/repair evidence/i);
    await expect(panel).not.toContainText(/mark schema valid/i);
    await expect(panel).not.toContainText(/trust task result/i);
    await expect(panel).not.toContainText(/approve truth audit/i);
    await expect(panel).not.toContainText(/grant badge/i);
    await expect(panel).not.toContainText(/approve badge/i);
    await expect(panel).not.toContainText(/override badge/i);
    await expect(panel).not.toContainText(/evolve anyway/i);
  });

  test("renders domain badge evidence section with blocked state", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.route("**/api/agent/evolution-readiness", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...mockEvolutionReadiness,
          current_stage: "Trained",
          candidate_next_stage: "Specialist",
          domain_badge_evidence: {
            ...mockDomainBadgeEvidence,
            decision: "blocked_missing_badge",
            required: true,
            satisfied: false,
            required_badge_count: 1,
            qualifying_badge_count: 0,
            blocking_reasons: ["qualifying_badges:0<1"],
          },
          missing_signals: ["domain_badge"],
        }),
      }),
    );
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-domain-badge")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-domain-badge-decision")).toContainText(
      "Blocked Missing Badge",
    );
    await expect(page.getByTestId("evolution-readiness-domain-badge-blocking")).toContainText(
      "qualifying_badges",
    );
    await expect(page.getByTestId("evolution-readiness-domain-badge-required")).toContainText(
      "Required: yes",
    );
  });

  test("renders task performance and truth audit trust sections", async ({ page }) => {
    await stubSignalAuditRoutes(page);
    await page.goto("/battle-console");
    await expect(page.getByTestId("evolution-readiness-task-confidence")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-task-confidence-counts")).toContainText(
      "Trusted: 0",
    );
    await expect(page.getByTestId("evolution-readiness-task-confidence-coverage")).toContainText(
      "Coverage:",
    );
    await expect(page.getByTestId("evolution-readiness-task-confidence-legacy")).toContainText(
      "Legacy missing evidence: 5",
    );
    await expect(page.getByTestId("evolution-readiness-truth-confidence")).toBeVisible();
    await expect(page.getByTestId("evolution-readiness-truth-confidence-critical")).toContainText(
      "Untrusted critical claims: 1",
    );
    await expect(page.getByTestId("evolution-readiness-truth-confidence-coverage")).toContainText(
      "Coverage:",
    );
  });
});
