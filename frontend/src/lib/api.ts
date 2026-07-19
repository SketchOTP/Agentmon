const DEFAULT_API_URL = "http://localhost:8000";

export function apiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL ?? DEFAULT_API_URL;
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export type ProviderRecord = {
  id: string;
  provider_role: string;
  provider_type: string;
  name: string;
  base_url: string;
  default_model: string;
  structured_output_mode: string;
  is_active: boolean;
};

export type RoleStatus = {
  provider: ProviderRecord;
  status: "connected" | "offline";
  last_success: string | null;
  last_failure: string | null;
  average_latency_ms: number | null;
  failure_rate: number;
  latest_report: Record<string, unknown> | null;
};

export type CapabilityTest = {
  id: string;
  provider_id: string;
  model_name: string;
  test_name: string;
  passed: boolean;
  latency_ms: number | null;
  capability_tier: string | null;
  raw_result: Record<string, unknown>;
  notes: string;
  tested_at: string;
};

export type ProviderLabStatus = {
  providers_by_role: Record<string, RoleStatus>;
  capability_test_history: CapabilityTest[];
  search_mode: {
    mode: string;
    reason: string | null;
    embedding_provider_id: string | null;
  };
};

export type TaskAttemptSummary = {
  output: string;
  model_used: string;
  latency_ms: number | null;
};

export type TaskEvaluationSummary = {
  completion_score: number;
  factuality_score: number;
  instruction_score: number;
  usefulness_score: number;
  conciseness_score: number;
  verdict: string;
};

export type TaskTruthAuditSummary = {
  hallucination_detected: boolean;
  fake_source_detected: boolean;
  unsupported_claims_json: string[];
  penalty_xp: number;
};

export type TaskUnknownSummary = {
  description: string;
  unknown_type: string;
  priority: string;
  status: string;
};

export type TaskMoveUsageSummary = {
  skill_id: string;
  skill_name: string;
  selection_mode: string;
  selection_reason: string;
  applied: boolean;
  helped: boolean;
  hurt: boolean;
  irrelevant: boolean;
  outcome: string;
};

export type PostBattleLearningSummary = {
  ran: boolean;
  reason: string;
  skillsmith: Record<string, unknown>;
  governance: Record<string, unknown>;
  probation_review: Record<string, unknown>;
  errors: string[];
  summary_lines: string[];
};

export type TaskHistoryItem = {
  id: string;
  user_prompt: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  difficulty: string;
  domain: string;
  attempt: TaskAttemptSummary | null;
  evaluation: TaskEvaluationSummary | null;
  truth_audit: TaskTruthAuditSummary | null;
  unknowns: TaskUnknownSummary[];
  xp_delta: number | null;
  selection_mode?: string | null;
  selection_reason?: string | null;
  move_usage?: TaskMoveUsageSummary[];
  post_battle_learning?: PostBattleLearningSummary | null;
};

export type TaskListResponse = {
  tasks: TaskHistoryItem[];
  limit: number;
  offset: number;
  total: number;
};

export type TaskSubmitResponse = {
  task_id: string;
  status: string;
  xp_delta: number | null;
  attempt_status: string | null;
  evaluation_status?: string | null;
  output?: string | null;
  selection_mode?: string | null;
  selection_reason?: string | null;
  move_usage?: TaskMoveUsageSummary[];
  post_battle_learning?: PostBattleLearningSummary | null;
};

export type ResearchClaimSummary = {
  claim_text: string;
  confidence: string;
};

export type ResearchSourceSummary = {
  title: string;
  url: string;
  source_type: string;
};

export type ResearchDetailSummary = {
  research_result_id: string;
  explanation: string;
  summary: string;
  confidence: string;
  claims: ResearchClaimSummary[];
  sources: ResearchSourceSummary[];
};

export type UnknownQuestItem = {
  id: string;
  task_id: string;
  description: string;
  unknown_type: string;
  priority: string;
  status: string;
  researchable: boolean;
  skill_candidate: boolean;
  created_at: string;
  updated_at: string;
  research: ResearchDetailSummary | null;
};

export type UnknownQuestListResponse = {
  unknowns: UnknownQuestItem[];
  total: number;
};

export type ResearchResolveResponse = {
  unknown_id: string;
  status: string;
  xp_delta: number | null;
  research_result_id: string | null;
  message: string;
};

export function fetchUnknownQuests(): Promise<UnknownQuestListResponse> {
  return fetchJson<UnknownQuestListResponse>("/api/research/unknowns");
}

export function resolveUnknownQuest(unknownId: string): Promise<ResearchResolveResponse> {
  return fetchJson<ResearchResolveResponse>(`/api/research/resolve/${unknownId}`, {
    method: "POST",
  });
}

export type AuditLedgerItem = {
  event_kind: "xp_ledger" | "audit_log";
  timestamp: string;
  xp_id?: string | null;
  agent_id?: string | null;
  task_id?: string | null;
  event_type?: string | null;
  xp_delta?: number | null;
  reason?: string | null;
  audit_id?: number | null;
  actor?: string | null;
  action?: string | null;
  resource?: string | null;
  outcome?: string | null;
  details?: Record<string, unknown>;
};

export type AuditLedgerResponse = {
  items: AuditLedgerItem[];
  total: number;
};

export type KnowledgeDexSource = {
  id: string;
  title: string;
  url: string;
  source_type: string;
  retrieved_at: string | null;
};

export type KnowledgeDexClaim = {
  id: string;
  claim_text: string;
  confidence: string;
  domain: string;
  created_at: string;
  sources: KnowledgeDexSource[];
};

export type KnowledgeDexResponse = {
  claims: KnowledgeDexClaim[];
  total: number;
};

export type MoveSkillUsage = {
  usage_count: number;
  helped_count: number;
  hurt_count: number;
  irrelevant_count: number;
  last_used_at: string | null;
  last_task_id: string | null;
};

export type ProbationTrialSummary = {
  trial_status: string;
  trial_evidence_count: number;
  undetermined_count: number;
  hallucination_involvement: boolean;
  average_task_score: number | null;
  probation_decision: string;
  probation_decision_reason: string;
  evidence_task_ids: string[];
  reviewed_at: string | null;
};

export type MasteryGovernanceSummary = {
  mastery_status: string;
  mastery_decision: string;
  mastery_decision_reason: string;
  evidence_count: number;
  blocking_reasons: string[];
  reviewed_at: string | null;
};

export type MoveSkill = {
  id: string;
  name: string;
  purpose: string;
  domain: string;
  status: string;
  trust_level: string;
  usage: MoveSkillUsage;
  readiness_label: string;
  readiness_reason: string;
  lifecycle_proposal: string;
  lifecycle_proposal_reason: string;
  allowed_lifecycle_actions: string[];
  probation_trial: ProbationTrialSummary;
  mastery_readiness_label: string;
  mastery_readiness_score: number;
  mastery_readiness_reason: string;
  mastery_blocking_reasons: string[];
  mastery_evidence_task_ids: string[];
  mastery_governance: MasteryGovernanceSummary;
  mastery_xp_awarded: boolean;
  mastery_xp_delta: number;
};

export type MovesResponse = {
  agent_level: number;
  slot_capacity: number;
  skills: MoveSkill[];
  total: number;
};

export function fetchAuditLedger(limit = 100): Promise<AuditLedgerResponse> {
  return fetchJson<AuditLedgerResponse>(`/api/audit-ledger?limit=${limit}`);
}

export function fetchKnowledgeDex(): Promise<KnowledgeDexResponse> {
  return fetchJson<KnowledgeDexResponse>("/api/knowledge-dex");
}

export function fetchMoves(): Promise<MovesResponse> {
  return fetchJson<MovesResponse>("/api/moves");
}

export type MoveLifecycleActionResponse = {
  skill_id: string;
  action: string;
  previous_status: string;
  new_status: string;
  proposal_at_time: string;
  reason: string;
  tombstone_id?: string | null;
};

export function applyMoveLifecycleAction(
  skillId: string,
  action: string,
): Promise<MoveLifecycleActionResponse> {
  return fetchJson<MoveLifecycleActionResponse>(`/api/moves/${skillId}/lifecycle-action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
}

export type SkillsmithProposal = {
  id: string;
  name: string;
  purpose: string;
  domain: string;
  procedure: string;
  status: string;
  evidence_task_ids: string[];
  evidence_task_count: number;
  confidence: number;
  proposal_reason: string;
  duplicate_risk: string;
  safety_notes: string;
  duplicate_verdict?: string;
  evaluation_verdict?: string;
  librarian_decision?: string;
  librarian_reason?: string;
  governance_evaluated_at?: string | null;
  usefulness_score?: number;
  safety_score?: number;
  repeatability_score?: number;
  scope_score?: number;
};

export type SkillsmithGovernanceScanResponse = {
  evaluated_count: number;
  promoted_to_probation: number;
  rejected_count: number;
  needs_revision_count: number;
  decisions: Array<{
    skill_id: string;
    name: string;
    previous_status: string;
    new_status: string;
    duplicate_verdict: string;
    duplicate_risk: string;
    evaluation_verdict: string;
    librarian_decision: string;
    librarian_reason: string;
    evaluated_at: string;
  }>;
};

export type SkillsmithProposalsResponse = {
  proposals: SkillsmithProposal[];
  total: number;
};

export function fetchSkillsmithProposals(): Promise<SkillsmithProposalsResponse> {
  return fetchJson<SkillsmithProposalsResponse>("/api/moves/skillsmith-proposals");
}

export function runSkillsmithGovernanceEvaluate(): Promise<SkillsmithGovernanceScanResponse> {
  return fetchJson<SkillsmithGovernanceScanResponse>(
    "/api/moves/skillsmith-proposals/evaluate",
    { method: "POST" },
  );
}

export type AgentProfile = {
  id: string;
  name: string;
  species_name: string;
  level: number;
  total_xp: number;
  current_level_xp: number;
  xp_to_next_level: number;
  evolution_stage: string;
  created_at: string;
};

export type AgentStats = {
  total_tasks: number;
  total_skills: number;
};

export type GenomeSummary = {
  personality: Record<string, unknown>;
  avatar_locked: Record<string, unknown>;
};

export type BirthCertificateSummary = {
  id: string;
  agent_id: string;
  name: string;
  species: string;
  born_date: string;
  starting_type: string;
  nature: string;
  starter_moves: string[];
  original_form: Record<string, unknown>;
  locked_visual_traits: Record<string, unknown>;
  creator_preferences: Record<string, unknown>;
  first_avatar_prompt: string;
  personality_genome_id: string;
  avatar_genome_id: string;
};

export type NeighborhoodNode = {
  id: string;
  label: string;
  display_name: string;
};

export type NeighborhoodEdge = {
  source: string;
  target: string;
  rel_type: string;
  direction: string;
};

export type Neighborhood = {
  nodes: NeighborhoodNode[];
  edges: NeighborhoodEdge[];
};

export type AgentSummaryResponse = {
  agent: AgentProfile;
  birth_certificate: BirthCertificateSummary | null;
  genome: GenomeSummary;
  stats: AgentStats;
  neighborhood: Neighborhood;
};

export function fetchAgentSummary(): Promise<AgentSummaryResponse> {
  return fetchJson<AgentSummaryResponse>("/api/agent/summary");
}

export type EvolutionGoldenEvalConfidenceSummary = {
  decision: string;
  satisfied: boolean;
  evidence_id?: string | null;
  provider_id?: string | null;
  model_id?: string | null;
  model_name?: string | null;
  evaluator_agent_id?: string | null;
  reliability_status?: string | null;
  reliability_score?: number | null;
  calibration_status?: string | null;
  structured_output_valid?: boolean;
  schema_validation_status?: string | null;
  fallback_used?: boolean;
  retry_count?: number;
  missing_fields: string[];
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
};

export type EvolutionGoldenEvalGateSummary = {
  classification: string;
  gate_status: string;
  required: boolean;
  satisfied: boolean;
  selected_run_id?: string | null;
  suite_id?: string | null;
  suite_version?: string | null;
  score?: number | null;
  pass_count?: number | null;
  fail_count?: number | null;
  sample_count?: number | null;
  fresh?: boolean | null;
  reliability_status?: string | null;
  calibration_status?: string | null;
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
  source_generated_at?: string | null;
  provenance: Array<{ field: string; status: string }>;
  failed_required_domains: string[];
  required_domain_results: Record<string, unknown>;
  policy: Record<string, unknown>;
  selection_reasons: string[];
  rejected_candidate_runs: Array<{ run_id: string; reason: string }>;
  confidence?: EvolutionGoldenEvalConfidenceSummary | null;
};

export type EvolutionBrainHealthGateSummary = {
  classification: string;
  gate_status: string;
  source_status: string;
  required: boolean;
  satisfied: boolean;
  blocking_reasons: string[];
  warnings: string[];
  provenance: Array<{ category: string; status: string; reason?: string | null }>;
  excluded_categories: Array<{ category: string; reason: string }>;
  cycle_detected: boolean;
  source_fingerprint?: string | null;
  source_generated_at?: string | null;
  gating_categories: string[];
};

export type EvolutionDomainBadgeGoldenEvalSummary = {
  required: boolean;
  run_id?: string | null;
  suite_id?: string | null;
  suite_version?: string | null;
  benchmark_passed?: boolean | null;
  domain_score?: number | null;
  domain_case_count?: number | null;
  confidence_evidence_id?: string | null;
  confidence_decision?: string | null;
};

export type EvolutionDomainBadgeTaskEvidenceSummary = {
  required: boolean;
  trusted_task_count: number;
  distinct_task_count: number;
  last_success_at?: string | null;
};

export type EvolutionDomainBadgeItem = {
  badge_id?: string | null;
  badge_version?: string | null;
  domain?: string | null;
  current_status?: string | null;
  classification: string;
  qualification_policy_version?: string | null;
  award_event_id?: string | null;
  governance_actor?: string | null;
  operator_action_present: boolean;
  operator_action_effect: string;
  golden_eval: EvolutionDomainBadgeGoldenEvalSummary;
  task_evidence: EvolutionDomainBadgeTaskEvidenceSummary;
  sqlite_present: boolean;
  kuzu_present: boolean;
  kuzu_relationship_type?: string | null;
  kuzu_consistent?: boolean | null;
  fresh?: boolean | null;
  qualifies_for_evolution: boolean;
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
};

export type EvolutionDomainBadgeEvidenceSummary = {
  classification: string;
  decision: string;
  required: boolean;
  satisfied: boolean;
  selected_badge_count: number;
  qualifying_badge_count: number;
  operator_granted_count: number;
  legacy_unknown_count: number;
  stale_count: number;
  inconsistent_count: number;
  active_domain_badge_count: number;
  badges_missing_domain_eval_count: number;
  badges_with_failed_domain_eval_count: number;
  badges_missing_pece_count: number;
  badge_projection_drift_count: number;
  required_badge_count: number;
  required_domains: string[];
  qualifying_domains: string[];
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
  badges: EvolutionDomainBadgeItem[];
  policy: Record<string, unknown>;
};

export type EvolutionReadinessEvidenceSummary = {
  total_xp: number;
  passed_tasks: number;
  excellent_tasks: number;
  failed_tasks: number;
  mastered_moves: number;
  active_moves: number;
  harmful_rejected_moves: number;
  hallucination_rate: number;
  unsupported_claim_count: number;
  days_alive?: number | null;
  duplicate_risk_signals?: number | null;
  brain_health?: string | null;
  golden_eval_status?: string | null;
  domain_badge_count?: number | null;
};

export type EvolutionTaskPerformanceConfidenceSummary = {
  classification: string;
  decision: string;
  required: boolean;
  satisfied: boolean;
  selected_evaluation_count: number;
  trusted_evaluation_count: number;
  watch_evaluation_count: number;
  untrusted_evaluation_count: number;
  missing_evidence_count: number;
  legacy_missing_count: number;
  trusted_coverage_ratio: number;
  minimum_trusted_coverage_ratio: number;
  minimum_trusted_evaluation_count: number;
  trusted_passed_tasks?: number | null;
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
  records: Array<Record<string, unknown>>;
  policy: Record<string, unknown>;
};

export type EvolutionTruthAuditConfidenceSummary = {
  classification: string;
  decision: string;
  required: boolean;
  satisfied: boolean;
  selected_audit_count: number;
  trusted_audit_count: number;
  trusted_critical_failure_count: number;
  untrusted_critical_claim_count: number;
  missing_evidence_count: number;
  legacy_missing_count: number;
  trusted_coverage_ratio: number;
  minimum_trusted_coverage_ratio: number;
  minimum_trusted_audit_count: number;
  trusted_hallucination_rate?: number | null;
  blocking_reasons: string[];
  warnings: string[];
  source_fingerprint?: string | null;
  records: Array<Record<string, unknown>>;
  policy: Record<string, unknown>;
};

export type EvolutionReadinessResponse = {
  readiness_label: string;
  readiness_score: number;
  current_stage: string;
  candidate_next_stage: string | null;
  met_requirements: string[];
  missing_requirements: string[];
  blocking_reasons: string[];
  evidence_summary: EvolutionReadinessEvidenceSummary;
  missing_signals: string[];
  brain_health?: EvolutionBrainHealthGateSummary | null;
  golden_eval?: EvolutionGoldenEvalGateSummary | null;
  task_performance_confidence?: EvolutionTaskPerformanceConfidenceSummary | null;
  truth_audit_confidence?: EvolutionTruthAuditConfidenceSummary | null;
  domain_badge_evidence?: EvolutionDomainBadgeEvidenceSummary | null;
  inspection_note: string;
};

export function fetchEvolutionReadiness(): Promise<EvolutionReadinessResponse> {
  return fetchJson<EvolutionReadinessResponse>("/api/agent/evolution-readiness");
}

export type EvolutionSignalSourceSnapshot = {
  service: string;
  available: boolean;
  table_or_graph?: string | null;
  record_ids: string[];
  aggregation_id?: string | null;
  value?: unknown;
  generated_at?: string | null;
  freshness_window_days?: number | null;
  authoritative: boolean;
};

export type EvolutionSignalReadinessInput = {
  field?: string | null;
  value?: unknown;
  blocker_references: string[];
  requirement_references: string[];
};

export type EvolutionSignalAuditItem = {
  signal: string;
  classification: string;
  intended_role: string;
  observed_role: string;
  source: EvolutionSignalSourceSnapshot;
  readiness_input: EvolutionSignalReadinessInput;
  provenance_present: boolean;
  fresh?: boolean | null;
  reasons: string[];
  mutation_allowed: boolean;
};

export type EvolutionSignalIntegrationAuditResponse = {
  audit_id: string;
  readiness_snapshot_id: string;
  current_stage: string;
  target_stage: string | null;
  overall_status: string;
  readiness_decision: string;
  signals: EvolutionSignalAuditItem[];
  integrated_count: number;
  partial_count: number;
  missing_count: number;
  stale_count: number;
  inconsistent_count: number;
  critical_gaps: string[];
  recommended_next_integration: string | null;
  recommended_next_integration_reason?: string | null;
  execution_supported: boolean;
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchEvolutionSignalIntegrationAudit(params?: {
  target_stage?: string;
  signal?: string;
  classification?: string;
}): Promise<EvolutionSignalIntegrationAuditResponse> {
  const search = new URLSearchParams();
  if (params?.target_stage) {
    search.set("target_stage", params.target_stage);
  }
  if (params?.signal) {
    search.set("signal", params.signal);
  }
  if (params?.classification) {
    search.set("classification", params.classification);
  }
  const query = search.toString();
  return fetchJson<EvolutionSignalIntegrationAuditResponse>(
    `/api/agent/evolution-signal-integration-audit${query ? `?${query}` : ""}`,
  );
}

export type ProviderEvaluatorConfidenceEvidenceRecord = {
  evidence_id: string;
  evaluation_type: string;
  evaluation_id: string;
  task_id?: string | null;
  golden_eval_run_id?: string | null;
  evaluator_agent_id?: string | null;
  provider_id?: string | null;
  model_id?: string | null;
  model_name?: string | null;
  provider_role?: string | null;
  provider_capability_tier?: string | null;
  structured_output_requested: boolean;
  structured_output_valid: boolean;
  schema_validation_status: string;
  runtime_confidence?: number | null;
  reliability_status?: string | null;
  reliability_score?: number | null;
  calibration_status?: string | null;
  calibration_reference?: string | null;
  fallback_used: boolean;
  retry_count: number;
  evidence_source: string;
  missing_fields: string[];
  metadata: Record<string, unknown>;
  output_fingerprint: string;
  observed_at: string;
  created_at: string;
  schema_version: string;
  legacy_status?: string | null;
};

export type ProviderEvaluatorConfidenceSummary = {
  evaluation_evidence_count: number;
  evaluations_missing_confidence_count: number;
  untrusted_evaluation_count: number;
  invalid_structured_evaluation_count: number;
  legacy_evaluation_missing_evidence_count: number;
  golden_eval_runs_missing_confidence_count: number;
};

export type ProviderEvaluatorConfidenceEvidenceResponse = {
  records: ProviderEvaluatorConfidenceEvidenceRecord[];
  total: number;
  summary: ProviderEvaluatorConfidenceSummary;
  inspection_note: string;
};

export function fetchProviderEvaluatorConfidenceEvidence(params?: {
  evaluation_type?: string;
  evaluation_id?: string;
  task_id?: string;
  golden_eval_run_id?: string;
  provider_id?: string;
  model_id?: string;
  reliability_status?: string;
  schema_validation_status?: string;
  limit?: number;
}): Promise<ProviderEvaluatorConfidenceEvidenceResponse> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return fetchJson<ProviderEvaluatorConfidenceEvidenceResponse>(
    `/api/agent/provider-evaluator-confidence-evidence${query ? `?${query}` : ""}`,
  );
}

export type GoldenEvalRunDetail = {
  run_id?: string | null;
  governance_decision?: string | null;
  run_status?: string | null;
  status?: string | null;
  suite_id?: string | null;
  suite_version?: string | null;
  suite_fingerprint?: string | null;
  authority?: string | null;
  execution_request_id?: string | null;
  score?: number | null;
  benchmark_passed?: boolean;
  gate_eligible?: boolean;
  confidence_evidence_id?: string | null;
  blocking_reasons?: string[];
  case_counts?: Record<string, number | null | undefined>;
  aggregation?: {
    domain_results?: Record<string, { pass_count?: number; fail_count?: number; sample_count?: number }>;
    passed_case_count?: number;
    failed_case_count?: number;
    invalid_case_count?: number;
    required_case_count?: number;
    completed_case_count?: number;
  };
  results?: Array<Record<string, unknown>>;
  main_provider_id?: string | null;
  main_model_id?: string | null;
  evaluator_provider_id?: string | null;
  evaluator_model_id?: string | null;
  evaluator_agent_id?: string | null;
  reliability_score?: number | null;
  started_at?: string | null;
  completed_at?: string | null;
  selected_by_readiness?: boolean | null;
  is_authoritative?: boolean;
};

export type GoldenEvalRunListResponse = {
  runs: GoldenEvalRunDetail[];
  total: number;
};

export type GoldenEvalExecutionRequest = {
  suite_id: string;
  suite_version: string;
  execution_request_id: string;
  request_reason?: string;
};

export function fetchGoldenEvalRuns(params?: {
  suite_id?: string;
  suite_version?: string;
  status?: string;
  benchmark_passed?: boolean;
  gate_eligible?: boolean;
  limit?: number;
}): Promise<GoldenEvalRunListResponse> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return fetchJson<GoldenEvalRunListResponse>(
    `/api/agent/golden-eval-runs${query ? `?${query}` : ""}`,
  );
}

export function runGovernedGoldenEval(
  body: GoldenEvalExecutionRequest,
): Promise<GoldenEvalRunDetail> {
  return fetchJson<GoldenEvalRunDetail>("/api/agent/golden-eval-runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export type GoldenEvalRemediationCampaignDetail = {
  campaign_id?: string | null;
  governance_decision?: string | null;
  status?: string | null;
  agent_id?: string | null;
  source_run_id?: string | null;
  suite_id?: string | null;
  suite_version?: string | null;
  campaign_request_id?: string | null;
  policy_version?: string | null;
  current_wave?: string;
  task_count?: number;
  completed_task_count?: number;
  trusted_success_count?: number;
  trusted_failure_count?: number;
  untrusted_result_count?: number;
  critical_truth_failure_count?: number;
  rerun_eligible?: boolean;
  rerun_run_id?: string | null;
  prompt_contract_status?: string;
  response_contract_fingerprint?: string;
  category_metrics?: Record<string, unknown>;
  behavior_delta?: Record<string, unknown>;
  evaluator_shape_count?: number;
  provider_capability_decision?: string;
  target_holdout_satisfied?: boolean;
  wave_progress?: Record<string, unknown>;
  progress?: {
    categories?: Record<
      string,
      {
        taxonomy_category?: string;
        trusted_success_count?: number;
        selected_task_count?: number;
        decision?: string;
      }
    >;
    wave_progress?: Record<string, unknown>;
    evaluator_shape_count?: number;
    progress_fingerprint?: string;
  };
  blocking_reasons?: string[];
  created_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
};

export type FailureLesson = {
  lesson_id: string;
  agent_id: string;
  lesson_type: string;
  capability_category: string;
  domain: string;
  generalized_instruction: string;
  source_battle_count: number;
  trusted_evidence_count: number;
  source_mode: string;
  status: string;
  trust_status: string;
  rejection_reason?: string | null;
  retrieval_count: number;
  latest_consumed_battle_id?: string | null;
};

export type FailureLessonListResponse = {
  lessons: FailureLesson[];
  total: number;
};

export function fetchFailureLessons(params?: {
  capability_category?: string;
  domain?: string;
  status?: string;
  source_mode?: string;
  battle_id?: string;
  campaign_id?: string;
  limit?: number;
}): Promise<FailureLessonListResponse> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return fetchJson<FailureLessonListResponse>(
    `/api/agent/failure-lessons${query ? `?${query}` : ""}`,
  );
}

export type GoldenEvalRemediationCampaignListResponse = {
  campaigns: GoldenEvalRemediationCampaignDetail[];
  total: number;
};

export type GoldenEvalRemediationCampaignRequest = {
  source_run_id: string;
  campaign_request_id: string;
  policy_version?: string;
  auto_rerun?: boolean;
  rerun_request_id?: string;
};

export function fetchGoldenEvalPromptContractAudit(
  campaignId: string,
): Promise<{
  campaign_id: string;
  prompt_contract_status: string;
  battle_audits: Record<string, unknown>[];
}> {
  return fetchJson(
    `/api/agent/golden-eval-remediation-campaigns/${encodeURIComponent(campaignId)}/prompt-contract-audit`,
  );
}

export function fetchGoldenEvalRemediationCampaigns(params?: {
  source_run_id?: string;
  status?: string;
  limit?: number;
}): Promise<GoldenEvalRemediationCampaignListResponse> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return fetchJson<GoldenEvalRemediationCampaignListResponse>(
    `/api/agent/golden-eval-remediation-campaigns${query ? `?${query}` : ""}`,
  );
}

export function startGoldenEvalRemediationCampaign(
  body: GoldenEvalRemediationCampaignRequest,
): Promise<GoldenEvalRemediationCampaignDetail> {
  return fetchJson<GoldenEvalRemediationCampaignDetail>(
    "/api/agent/golden-eval-remediation-campaigns",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export type RouterBotCapabilityComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  baseline_route?: string;
  baseline_model?: string;
  baseline_provider?: string;
  routerbot_endpoint?: string;
  routerbot_health?: Record<string, unknown>;
  circuit_state?: Record<string, unknown>;
  lm_studio_failsafe?: Record<string, unknown>;
  global_config_invariant?: Record<string, unknown>;
  candidates?: Array<{
    candidate_id: string;
    route: string;
    requested_model_id?: string;
    resolved_model_id?: string;
    eligibility: string;
    metrics?: Record<string, number>;
  }>;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
  }>;
  metrics?: Record<string, unknown>;
  selected_candidate?: Record<string, unknown> | null;
  confirmation_decision?: string;
  authorization?: {
    authorization_id: string;
    status: string;
    scope: string;
    route: string;
    confirmation_decision?: string;
  } | null;
  fallback_order?: string[];
  estimated_total_cost?: number;
  created_at: string;
  completed_at?: string | null;
};

export type RouterBotCapabilityComparisonListResponse = {
  comparisons: RouterBotCapabilityComparisonDetail[];
  total: number;
};

export type RouterBotCapabilityComparisonRequest = {
  request_id: string;
  suite_id?: string;
  suite_version?: string;
  run_confirmation?: boolean;
};

export function fetchRouterBotCapabilityComparisons(params?: {
  limit?: number;
}): Promise<RouterBotCapabilityComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<RouterBotCapabilityComparisonListResponse>(
    `/api/agent/routerbot-capability-comparisons${suffix}`,
  );
}

export function startRouterBotCapabilityComparison(
  body: RouterBotCapabilityComparisonRequest,
): Promise<RouterBotCapabilityComparisonDetail> {
  return fetchJson<RouterBotCapabilityComparisonDetail>(
    "/api/agent/routerbot-capability-comparisons",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export type ContractEnforcementComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  selection_reason?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  models?: Array<{
    model_id: string;
    route: string;
    role?: string;
    capability_summary_json?: string;
  }>;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
  }>;
  metrics?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    status: string;
    scope: string;
    route: string;
    enforcement_mode?: string;
  } | null;
  authorization_id?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type ContractEnforcementComparisonListResponse = {
  comparisons: ContractEnforcementComparisonDetail[];
  total: number;
};

export type ProviderContractCapability = {
  capability_id: string;
  route: string;
  provider: string;
  requested_model: string;
  probe_name: string;
  status: string;
  evidence_json?: string;
  created_at: string;
};

export type ProviderContractCapabilityListResponse = {
  capabilities: ProviderContractCapability[];
  total: number;
};

export function fetchContractEnforcementComparisons(params?: {
  limit?: number;
}): Promise<ContractEnforcementComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ContractEnforcementComparisonListResponse>(
    `/api/agent/contract-enforcement-comparisons${suffix}`,
  );
}

export function fetchProviderContractCapabilities(params?: {
  route?: string;
  limit?: number;
}): Promise<ProviderContractCapabilityListResponse> {
  const query = new URLSearchParams();
  if (params?.route) query.set("route", params.route);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ProviderContractCapabilityListResponse>(
    `/api/agent/provider-contract-capabilities${suffix}`,
  );
}

export type TransportAdaptationComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  adapter_version?: string;
  decision?: string | null;
  selection_reason?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  models?: Array<{
    model_id: string;
    route: string;
    role?: string;
    capability_summary_json?: string;
  }>;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
  }>;
  metrics?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    status: string;
    scope: string;
    route: string;
    adapter_version?: string;
    enforcement_mode?: string;
  } | null;
  authorization_id?: string | null;
  metric_corrections?: Array<{
    correction_id: string;
    comparison_id: string;
    correction_reason?: string;
    created_at: string;
  }>;
  original_recorded_decision?: string | null;
  corrected_audited_decision?: string | null;
  correction_reason?: string | null;
  correction_timestamp?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type TransportAdaptationComparisonListResponse = {
  comparisons: TransportAdaptationComparisonDetail[];
  total: number;
};

export function fetchTransportAdaptationComparisons(params?: {
  limit?: number;
}): Promise<TransportAdaptationComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TransportAdaptationComparisonListResponse>(
    `/api/agent/transport-adaptation-comparisons${suffix}`,
  );
}

export type SemanticFramingProfile = {
  profile_id: string;
  fingerprint: string;
  allowed_categories: string[];
};

export type SemanticFramingProfileListResponse = {
  profiles: SemanticFramingProfile[];
};

export type SemanticFramingComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  selection_reason?: string;
  fixed_route?: string;
  fixed_model?: string;
  fixed_provider?: string;
  adapter_version?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
    content_fingerprint?: string;
  }>;
  metrics?: Record<string, unknown>;
  paired_results?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    comparison_id: string;
    framing_profile_id: string;
    route: string;
    status: string;
    scope: string;
    maximum_campaigns: number;
    maximum_tasks: number;
    created_at: string;
    expires_at: string;
  } | null;
  authorization_id?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type SemanticFramingComparisonListResponse = {
  comparisons: SemanticFramingComparisonDetail[];
  total: number;
};

export function fetchSemanticFramingComparisons(params?: {
  limit?: number;
}): Promise<SemanticFramingComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<SemanticFramingComparisonListResponse>(
    `/api/agent/semantic-framing-comparisons${suffix}`,
  );
}

export function fetchSemanticFramingProfiles(): Promise<SemanticFramingProfileListResponse> {
  return fetchJson<SemanticFramingProfileListResponse>("/api/agent/semantic-framing-profiles");
}

export type SemanticAnswerRepresentationSchemaResponse = {
  representation_id: string;
  representation_version: string;
  representation_json_schema: Record<string, unknown>;
};

export type SemanticAnswerRepresentationComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  selection_reason?: string;
  fixed_route?: string;
  fixed_model?: string;
  fixed_provider?: string;
  framing_profile_id?: string;
  representation_version?: string;
  packet_version?: string;
  renderer_version?: string;
  adapter_version?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
    content_fingerprint?: string;
    packet_fingerprint?: string;
  }>;
  metrics?: Record<string, unknown>;
  paired_results?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    comparison_id: string;
    agent_id?: string;
    representation_version?: string;
    packet_version?: string;
    framing_profile_id?: string;
    route: string;
    status: string;
    scope: string;
    maximum_campaigns: number;
    maximum_tasks: number;
    created_at: string;
    expires_at: string;
  } | null;
  authorization_id?: string | null;
  metric_corrections?: Array<Record<string, unknown>>;
  original_recorded_decision?: string | null;
  corrected_audited_decision?: string | null;
  audited_decision?: string | null;
  correction_classification?: string | null;
  correction_timestamp?: string | null;
  source_evidence_fingerprint?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type SemanticAnswerRepresentationComparisonListResponse = {
  comparisons: SemanticAnswerRepresentationComparisonDetail[];
  total: number;
};

export function fetchSemanticAnswerRepresentationComparisons(params?: {
  limit?: number;
}): Promise<SemanticAnswerRepresentationComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<SemanticAnswerRepresentationComparisonListResponse>(
    `/api/agent/semantic-answer-representation-comparisons${suffix}`,
  );
}

export function fetchSemanticAnswerRepresentationSchema(): Promise<SemanticAnswerRepresentationSchemaResponse> {
  return fetchJson<SemanticAnswerRepresentationSchemaResponse>(
    "/api/agent/semantic-answer-representation-schema",
  );
}

export type SemanticMicroOperationContractsResponse = {
  workflow_version: string;
  evidence_selection_id: string;
  evidence_selection_version: string;
  answerability_id: string;
  answerability_version: string;
  answer_payload_id: string;
  answer_payload_version: string;
  renderer_version: string;
  evidence_selection_json_schema: Record<string, unknown>;
  answerability_decision_json_schema: Record<string, unknown>;
  semantic_answer_payload_json_schema: Record<string, unknown>;
};

export type SemanticMicroOperationStageRun = {
  stage_run_id: string;
  comparison_task_id: string;
  arm: string;
  stage: string;
  contract_version?: string;
  schema_fingerprint?: string;
  raw_response_fingerprint?: string;
  parsed_payload_fingerprint?: string;
  validation_result?: string;
  evaluator_pece_id?: string;
  status: string;
  created_at: string;
};

export type SemanticMicroOperationComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  selection_reason?: string;
  fixed_route?: string;
  fixed_model?: string;
  fixed_provider?: string;
  framing_profile_id?: string;
  workflow_version?: string;
  packet_version?: string;
  renderer_version?: string;
  adapter_version?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
    content_fingerprint?: string;
    packet_fingerprint?: string;
  }>;
  stage_runs?: SemanticMicroOperationStageRun[];
  metrics?: Record<string, unknown>;
  paired_results?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    comparison_id: string;
    agent_id?: string;
    workflow_version?: string;
    packet_version?: string;
    framing_profile_id?: string;
    route: string;
    status: string;
    scope: string;
    maximum_campaigns: number;
    maximum_tasks: number;
    created_at: string;
    expires_at: string;
  } | null;
  authorization_id?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type SemanticMicroOperationComparisonListResponse = {
  comparisons: SemanticMicroOperationComparisonDetail[];
  total: number;
};

export function fetchSemanticMicroOperationComparisons(params?: {
  limit?: number;
}): Promise<SemanticMicroOperationComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<SemanticMicroOperationComparisonListResponse>(
    `/api/agent/semantic-micro-operation-comparisons${suffix}`,
  );
}

export function fetchSemanticMicroOperationContracts(): Promise<SemanticMicroOperationContractsResponse> {
  return fetchJson<SemanticMicroOperationContractsResponse>(
    "/api/agent/semantic-micro-operation-contracts",
  );
}

export type AnswerabilityGenerationOracleSchemaResponse = {
  oracle_id: string;
  oracle_version: string;
  oracle_json_schema: Record<string, unknown>;
};

export type AnswerabilityGenerationDecision = {
  decision_id: string;
  comparison_task_id: string;
  model_answerable?: boolean;
  model_evidence_conflict?: boolean;
  model_uncertainty_required?: boolean;
  oracle_answerable?: boolean;
  oracle_evidence_conflict?: boolean;
  oracle_uncertainty_required?: boolean;
  deterministic_match?: boolean;
  evaluator_verdict?: string;
  evaluator_trusted?: boolean;
  evaluator_oracle_concordance?: boolean;
  validation_result?: string;
  status?: string;
  created_at: string;
};

export type AnswerabilityGenerationConcordance = {
  concordance_id: string;
  comparison_task_id: string;
  arm: string;
  concordance_class: string;
  deterministic_passed?: boolean;
  task_evaluator_passed?: boolean;
  truth_auditor_passed?: boolean;
  pece_trusted?: boolean;
  created_at: string;
};

export type AnswerabilityGenerationComparisonDetail = {
  comparison_id: string;
  request_id: string;
  suite_id: string;
  suite_version: string;
  status: string;
  policy_version: string;
  decision?: string | null;
  selection_reason?: string;
  fixed_route?: string;
  fixed_model?: string;
  fixed_provider?: string;
  framing_profile_id?: string;
  oracle_version?: string;
  answerability_contract_version?: string;
  answer_payload_version?: string;
  renderer_version?: string;
  adapter_version?: string;
  routerbot_endpoint?: string;
  estimated_total_cost?: number;
  tasks?: Array<{
    comparison_task_id: string;
    task_index: number;
    taxonomy_category: string;
    variant_id: string;
    content_fingerprint?: string;
    packet_fingerprint?: string;
    selection_fingerprint?: string;
  }>;
  decisions?: AnswerabilityGenerationDecision[];
  concordance?: AnswerabilityGenerationConcordance[];
  metrics?: Record<string, unknown>;
  paired_results?: Record<string, unknown>;
  authorization?: {
    authorization_id: string;
    comparison_id: string;
    agent_id?: string;
    oracle_version?: string;
    route: string;
    status: string;
    scope: string;
    maximum_campaigns: number;
    maximum_tasks: number;
    created_at: string;
    expires_at: string;
  } | null;
  authorization_id?: string | null;
  created_at: string;
  completed_at?: string | null;
};

export type AnswerabilityGenerationComparisonListResponse = {
  comparisons: AnswerabilityGenerationComparisonDetail[];
  total: number;
};

export function fetchAnswerabilityGenerationComparisons(params?: {
  limit?: number;
}): Promise<AnswerabilityGenerationComparisonListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<AnswerabilityGenerationComparisonListResponse>(
    `/api/agent/answerability-generation-comparisons${suffix}`,
  );
}

export function fetchAnswerabilityGenerationOracleSchema(): Promise<AnswerabilityGenerationOracleSchemaResponse> {
  return fetchJson<AnswerabilityGenerationOracleSchemaResponse>(
    "/api/agent/answerability-generation-oracle-schema",
  );
}

export type LivingStateTimelineEvent = {
  kind: string;
  label: string;
  detail: string;
  timestamp: string | null;
  timestamp_inferred: boolean;
  resource_id: string | null;
  metadata: Record<string, unknown>;
};

export type LivingStateRiskSignal = {
  kind: string;
  label: string;
  detail: string;
  resource_id: string | null;
};

export type LivingStateResponse = {
  identity: {
    agent_id: string;
    name: string;
    species_name: string;
    evolution_stage: string;
    created_at: string;
  };
  growth: {
    level: number;
    total_xp: number;
    current_level_xp: number;
    xp_to_next_level: number;
  };
  current_form: {
    evolution_stage: string;
    avatar_genome_id: string | null;
    avatar_genome_version: number | null;
    avatar_prompt_ready: boolean;
    avatar_image_status: string | null;
    avatar_image_path: string | null;
  };
  recent_battles: Array<{
    task_id: string;
    user_prompt: string;
    status: string;
    verdict: string | null;
    xp_delta: number | null;
    completed_at: string | null;
    timestamp_source: string;
  }>;
  recent_xp_events: Array<{
    xp_id: string;
    event_type: string;
    xp_delta: number;
    reason: string;
    task_id: string | null;
    created_at: string;
  }>;
  move_growth: {
    counts: Record<string, number>;
    recent_proposed: Array<{ skill_id: string; name: string; status: string; updated_at: string | null }>;
    recent_probation: Array<{ skill_id: string; name: string; status: string; updated_at: string | null }>;
    recent_active: Array<{ skill_id: string; name: string; status: string; updated_at: string | null }>;
    recent_mastered: Array<{ skill_id: string; name: string; status: string; updated_at: string | null }>;
  };
  recent_learning_cycles: Array<{
    task_id: string;
    ran: boolean;
    reason: string;
    summary_lines: string[];
    errors: string[];
    created_at: string | null;
  }>;
  evolution_trail: Array<{
    evolution_event_id: string;
    from_stage: string;
    to_stage: string;
    created_at: string | null;
    timestamp_source: string;
  }>;
  avatar_events: Array<{
    genome_id: string;
    event_kind: string;
    created_at: string | null;
    image_path: string | null;
    status: string | null;
  }>;
  risks_blockers: LivingStateRiskSignal[];
  timeline: LivingStateTimelineEvent[];
  bounds: {
    recent_battles_limit: number;
    recent_xp_events_limit: number;
    recent_moves_limit: number;
    recent_evolution_events_limit: number;
    recent_learning_cycles_limit: number;
    timeline_limit: number;
  };
  inspection_note: string;
};

export function fetchLivingState(): Promise<LivingStateResponse> {
  return fetchJson<LivingStateResponse>("/api/agent/living-state");
}

export type BrainHealthMetric = {
  value: number | boolean | string | null;
  status: string;
  reason?: string | null;
};

export type BrainHealthSqliteCategory = {
  status: string;
  xp_ledger_event_count: BrainHealthMetric;
  recent_xp_event_count: BrainHealthMetric;
  append_only_trigger_present: BrainHealthMetric;
  orphan_task_attempt_count: BrainHealthMetric;
  tasks_without_attempts_count: BrainHealthMetric;
  attempts_without_evaluation_count: BrainHealthMetric;
  attempts_without_truth_audit_count: BrainHealthMetric;
  agent_growth_projection_available: BrainHealthMetric;
};

export type BrainHealthSkillCategory = {
  status: string;
  total_moves: BrainHealthMetric;
  proposed_count: BrainHealthMetric;
  probation_count: BrainHealthMetric;
  active_count: BrainHealthMetric;
  mastered_count: BrainHealthMetric;
  rejected_count: BrainHealthMetric;
  harmful_count: BrainHealthMetric;
  high_irrelevant_usage_count: BrainHealthMetric;
  duplicate_risk_count: BrainHealthMetric;
  stale_or_dormant_count: BrainHealthMetric;
};

export type BrainHealthUnknownCategory = {
  status: string;
  open_unknown_count: BrainHealthMetric;
  resolved_unknown_count: BrainHealthMetric;
  stale_unknown_count: BrainHealthMetric;
  research_pending_count: BrainHealthMetric;
  knowledge_claim_count: BrainHealthMetric;
  conflict_count: BrainHealthMetric;
  missing_signal?: string[];
};

export type BrainHealthKuzuCategory = {
  status: string;
  kuzu_available: BrainHealthMetric;
  agent_node_present: BrainHealthMetric;
  recent_task_nodes_count: BrainHealthMetric;
  recent_xp_nodes_count: BrainHealthMetric;
  task_attempt_nodes_count: BrainHealthMetric;
  known_sync_warnings: string[];
  sqlite_kuzu_task_count_delta: BrainHealthMetric;
  sqlite_kuzu_xp_count_delta: BrainHealthMetric;
};

export type BrainHealthEmbeddingCategory = {
  status: string;
  embedding_provider_configured: BrainHealthMetric;
  embedding_provider_status: BrainHealthMetric;
  embedded_node_count: BrainHealthMetric;
  stale_embedding_count: BrainHealthMetric;
  failed_embedding_count: BrainHealthMetric;
  embedding_model_mismatch_detected: BrainHealthMetric;
  missing_signal?: string[];
};

export type BrainHealthRisk = {
  kind: string;
  label: string;
  detail: string;
  severity: string;
  readiness_id?: string;
  readiness_label?: string;
};

export type DedupeLinkRiskSummary = {
  readiness_id: string;
  link_type: string;
  readiness_label: string;
  confidence?: number | null;
  summary: string;
  allowed_influence: string[];
  forbidden_influence: string[];
  explanation: string;
};

export type BrainHealthDedupeLinkCategory = {
  status: string;
  duplicate_link_count: BrainHealthMetric;
  ready_duplicate_link_count: BrainHealthMetric;
  blocked_duplicate_link_count: BrainHealthMetric;
  duplicate_link_health_status: BrainHealthMetric;
  dedupe_link_missing_signal_count: BrainHealthMetric;
  duplicate_evidence_risk_summary: DedupeLinkRiskSummary[];
  readiness_influence_note: string;
};

export type BrainHealthArchiveOutcomeCategory = {
  status: string;
  archive_execution_count: BrainHealthMetric;
  verified_archive_outcome_count: BrainHealthMetric;
  inconsistent_archive_outcome_count: BrainHealthMetric;
  missing_archive_tombstone_count: BrainHealthMetric;
  duplicate_archive_tombstone_count: BrainHealthMetric;
  archived_skill_selector_leak_count: BrainHealthMetric;
  archive_outcome_health_status: BrainHealthMetric;
  readiness_influence_note: string;
};

export type BrainHealthResponse = {
  overall_status: string;
  key_risks: BrainHealthRisk[];
  missing_signals: string[];
  sqlite_health: BrainHealthSqliteCategory;
  kuzu_health: BrainHealthKuzuCategory;
  sync_health: BrainHealthKuzuCategory;
  skill_health: BrainHealthSkillCategory;
  knowledge_health: BrainHealthUnknownCategory;
  unknown_health: BrainHealthUnknownCategory;
  embedding_health: BrainHealthEmbeddingCategory;
  audit_health: { status: string; [key: string]: BrainHealthMetric | string | undefined };
  learning_health: { status: string; [key: string]: BrainHealthMetric | string | undefined };
  dedupe_link_health: BrainHealthDedupeLinkCategory;
  archive_outcome_health: BrainHealthArchiveOutcomeCategory;
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchBrainHealth(): Promise<BrainHealthResponse> {
  return fetchJson<BrainHealthResponse>("/api/agent/brain-health");
}

export type BrainRepairProposalAffectedRef = {
  type: string;
  id: string;
};

export type BrainRepairProposalExecutionStatus = {
  executable: boolean;
  last_repair_decision: string | null;
  repaired_refs_count: number;
  blocked_refs_count: number;
  reason: string | null;
  last_executed_at: string | null;
};

export type BrainRepairProposal = {
  proposal_id: string;
  proposal_type: string;
  severity: string;
  status: string;
  source_health_category: string;
  source_signal: string;
  summary: string;
  recommended_action: string;
  affected_refs: BrainRepairProposalAffectedRef[];
  requires_operator_review: boolean;
  requires_governance_service: boolean;
  created_from_health_report_at: string;
  execution?: BrainRepairProposalExecutionStatus | null;
};

export type BrainRepairProposalsResponse = {
  overall_status: string;
  proposals: BrainRepairProposal[];
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchBrainRepairProposals(): Promise<BrainRepairProposalsResponse> {
  return fetchJson<BrainRepairProposalsResponse>("/api/agent/brain-repair-proposals");
}

export type BrainRepairExecutionResponse = {
  proposal_id: string;
  proposal_type: string;
  decision: string;
  actor: string;
  affected_refs: BrainRepairProposalAffectedRef[];
  repaired_refs: BrainRepairProposalAffectedRef[];
  skipped_refs: BrainRepairProposalAffectedRef[];
  blocked_refs: BrainRepairProposalAffectedRef[];
  reason: string | null;
  created_at: string;
};

export function executeBrainRepairProposal(
  proposalId: string,
): Promise<BrainRepairExecutionResponse> {
  return fetchJson<BrainRepairExecutionResponse>(
    `/api/agent/brain-repair-proposals/${encodeURIComponent(proposalId)}/execute`,
    { method: "POST" },
  );
}

export type BrainDedupeSimilarityEvidence = {
  exact_name: boolean;
  normalized_name: boolean;
  embedding_similarity: number | null;
  procedure_similarity: number | null;
  schema_similarity: number | null;
  usage_context_similarity: number | null;
  tombstone_similarity: number | null;
};

export type BrainDedupeCandidateRef = {
  type: string;
  id: string;
  label: string;
};

export type BrainDedupeUnsupportedMetric = {
  metric: string;
  status: "missing_signal" | "unsupported_metric" | "limited";
  reason: string;
};

export type BrainDedupeProposalExecutionStatus = {
  executable: boolean;
  last_decision?: string | null;
  linked_refs_count?: number;
  blocked_reason?: string | null;
  last_executed_at?: string | null;
};

export type BrainDedupeReadinessInfluence = {
  readiness_id: string;
  readiness_label: string;
  link_type: string;
  base_severity: string;
  adjusted_severity: string;
  allowed_influence: string[];
  forbidden_influence: string[];
  explanation: string;
};

export type BrainDedupeProposal = {
  proposal_id: string;
  proposal_type:
    | "duplicate_skills"
    | "duplicate_unknowns"
    | "duplicate_knowledge_claims"
    | "duplicate_kuzu_nodes"
    | "duplicate_tombstone_resurrection_risk";
  severity: "low" | "medium" | "high" | "blocked";
  status: "proposed";
  candidate_a: BrainDedupeCandidateRef;
  candidate_b: BrainDedupeCandidateRef;
  similarity: BrainDedupeSimilarityEvidence;
  reasons: string[];
  recommended_action: string;
  execution_supported: boolean;
  execution?: BrainDedupeProposalExecutionStatus | null;
  readiness_influence?: BrainDedupeReadinessInfluence | null;
};

export type BrainDedupeProposalsResponse = {
  overall_status: string;
  proposals: BrainDedupeProposal[];
  unsupported_metrics: BrainDedupeUnsupportedMetric[];
  missing_signals: string[];
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchBrainDedupeProposals(): Promise<BrainDedupeProposalsResponse> {
  return fetchJson<BrainDedupeProposalsResponse>("/api/agent/brain-dedupe-proposals");
}

export type BrainDedupeExecutionResponse = {
  proposal_id: string;
  proposal_type: string;
  decision: string;
  actor: string;
  candidate_refs: BrainDedupeCandidateRef[];
  linked_refs: BrainDedupeCandidateRef[];
  skipped_refs: BrainDedupeCandidateRef[];
  blocked_refs: BrainDedupeCandidateRef[];
  reason: string | null;
  warning: boolean;
  created_at: string;
};

export function executeBrainDedupeProposal(
  proposalId: string,
): Promise<BrainDedupeExecutionResponse> {
  return fetchJson<BrainDedupeExecutionResponse>(
    `/api/agent/brain-dedupe-proposals/${encodeURIComponent(proposalId)}/execute`,
    { method: "POST" },
  );
}

export type DedupeLinkReadinessLabel =
  | "not_ready"
  | "watch"
  | "ready_for_health_influence"
  | "ready_for_proposal_influence"
  | "blocked";

export type DedupeLinkReadinessCandidateRef = {
  type: string;
  id: string;
  label?: string | null;
};

export type DedupeLinkReadinessItem = {
  readiness_id: string;
  link_type:
    | "SKILL_DUPLICATES_SKILL"
    | "UNKNOWN_DUPLICATES_UNKNOWN"
    | "SKILL_HAS_TOMBSTONE";
  candidate_refs: DedupeLinkReadinessCandidateRef[];
  readiness_label: DedupeLinkReadinessLabel;
  confidence: number;
  reasons: string[];
  blocking_reasons: string[];
  allowed_future_influences: string[];
  forbidden_current_influences: string[];
};

export type DedupeLinkInfluenceReadinessResponse = {
  overall_status: string;
  items: DedupeLinkReadinessItem[];
  missing_signals: string[];
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchDedupeLinkInfluenceReadiness(): Promise<DedupeLinkInfluenceReadinessResponse> {
  return fetchJson<DedupeLinkInfluenceReadinessResponse>(
    "/api/agent/dedupe-link-influence-readiness",
  );
}

export type SkillArchiveProposalType =
  | "archive_duplicate_skill_candidate"
  | "review_duplicate_skill_pair"
  | "review_tombstone_resurrection_candidate"
  | "keep_both_due_to_distinct_usage"
  | "blocked_due_to_pinned_or_mastered_skill"
  | "blocked_due_to_low_confidence_evidence";

export type SkillArchiveProposalSeverity = "low" | "medium" | "high" | "blocked";

export type SkillArchiveSkillRef = {
  id: string;
  name: string;
};

export type SkillArchiveEvidence = {
  dedupe_readiness_id: string;
  dedupe_link_type: string;
  similarity_reasons: string[];
  usage_comparison: Record<string, unknown>;
  lifecycle_signals: Record<string, unknown>;
};

export type SkillArchiveProposalExecutionStatus = {
  executable: boolean;
  execution_state?: string | null;
  outcome_review_status?: string | null;
  last_decision?: string | null;
  archived_candidate_id?: string | null;
  tombstone_id?: string | null;
  blocked_reason?: string | null;
  last_executed_at?: string | null;
};

export type SkillArchiveProposalOutcomeReviewSummary = {
  review_id: string;
  status: string;
  recommended_action: string;
  inconsistencies: string[];
  missing_signals: string[];
};

export type SkillArchiveProposal = {
  proposal_id: string;
  proposal_type: SkillArchiveProposalType;
  status: "proposed";
  severity: SkillArchiveProposalSeverity;
  candidate_skill: SkillArchiveSkillRef;
  retain_skill: SkillArchiveSkillRef;
  reasons: string[];
  blocking_reasons: string[];
  evidence: SkillArchiveEvidence;
  recommended_action: string;
  execution_supported: boolean;
  execution?: SkillArchiveProposalExecutionStatus | null;
  outcome_review?: SkillArchiveProposalOutcomeReviewSummary | null;
};

export type SkillArchiveExecutionResponse = {
  proposal_id: string;
  proposal_type: string;
  decision: string;
  actor: string;
  candidate_skill: { type: string; id: string; name?: string | null } | null;
  retain_skill: { type: string; id: string; name?: string | null } | null;
  tombstone_id: string | null;
  reason: string | null;
  created_at: string;
};

export type SkillArchiveProposalsResponse = {
  overall_status: string;
  proposals: SkillArchiveProposal[];
  missing_signals: string[];
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchSkillArchiveProposals(): Promise<SkillArchiveProposalsResponse> {
  return fetchJson<SkillArchiveProposalsResponse>("/api/agent/skill-archive-proposals");
}

export function executeSkillArchiveProposal(
  proposalId: string,
): Promise<SkillArchiveExecutionResponse> {
  return fetchJson<SkillArchiveExecutionResponse>(
    `/api/agent/skill-archive-proposals/${encodeURIComponent(proposalId)}/execute`,
    { method: "POST" },
  );
}

export type ArchiveOutcomeReviewChecks = {
  candidate_row_preserved: boolean;
  candidate_archived: boolean;
  candidate_fields_unchanged: boolean;
  retain_skill_unchanged: boolean;
  single_tombstone_exists: boolean;
  kuzu_tombstone_link_exists: boolean;
  candidate_selector_ineligible: boolean;
  retain_skill_not_boosted: boolean;
  proposal_not_reexecutable: boolean;
  xp_unchanged: boolean;
};

export type SkillArchiveOutcomeReview = {
  review_id: string;
  proposal_id: string;
  execution_decision: string;
  status: string;
  candidate_skill: { id: string; name: string; current_status: string };
  retain_skill: { id: string; name: string; current_status: string };
  checks: ArchiveOutcomeReviewChecks;
  missing_signals: string[];
  inconsistencies: string[];
  evidence: {
    tombstone_id?: string | null;
    audit_log_id?: number | null;
    dedupe_readiness_id?: string | null;
    kuzu_relationship_supported: boolean;
    kuzu_available: boolean;
    skill_archived_as_supported: boolean;
  };
  recommended_action: string;
  repair_execution_supported: boolean;
};

export type SkillArchiveOutcomeReviewsResponse = {
  overall_status: string;
  reviews: SkillArchiveOutcomeReview[];
  missing_signals: string[];
  bounds: Record<string, number>;
  inspection_note: string;
};

export function fetchSkillArchiveOutcomeReviews(params?: {
  proposal_id?: string;
  status?: string;
  candidate_skill_id?: string;
}): Promise<SkillArchiveOutcomeReviewsResponse> {
  const search = new URLSearchParams();
  if (params?.proposal_id) {
    search.set("proposal_id", params.proposal_id);
  }
  if (params?.status) {
    search.set("status", params.status);
  }
  if (params?.candidate_skill_id) {
    search.set("candidate_skill_id", params.candidate_skill_id);
  }
  const query = search.toString();
  return fetchJson<SkillArchiveOutcomeReviewsResponse>(
    `/api/agent/skill-archive-outcome-reviews${query ? `?${query}` : ""}`,
  );
}

export type EvolutionReviewResponse = {
  decision: string;
  reason: string;
  evolved: boolean;
  previous_stage: string;
  new_stage: string | null;
  current_stage: string;
  candidate_next_stage: string | null;
  readiness_label: string;
  readiness_score: number;
  met_requirements: string[];
  missing_requirements: string[];
  blocking_reasons: string[];
  missing_signals: string[];
  evidence_summary: EvolutionReadinessEvidenceSummary;
  evolution_event_id: string | null;
  governance_actor: string;
  avatar_update_note: string | null;
  inspection_note: string;
};

export function runEvolutionReview(): Promise<EvolutionReviewResponse> {
  return fetchJson<EvolutionReviewResponse>("/api/agent/evolution/review", {
    method: "POST",
  });
}

export type AvatarConsistencyReview = {
  passed: boolean;
  locked_traits_preserved: boolean;
  derived_from_prior: boolean;
  matches_evolution_stage: boolean;
  no_visual_drift: boolean;
  no_banned_content: boolean;
  reasons: string[];
};

export type AvatarEvolutionGenomeReviewResponse = {
  decision: string;
  reason: string;
  mutated: boolean;
  idempotent: boolean;
  agent_id: string;
  evolution_event_id: string | null;
  previous_genome_id: string | null;
  new_genome_id: string | null;
  previous_stage: string | null;
  new_stage: string | null;
  genome_version: number | null;
  consistency: AvatarConsistencyReview | null;
  image_generation_note: string;
  inspection_note: string;
};

export function runAvatarEvolutionGenomeReview(): Promise<AvatarEvolutionGenomeReviewResponse> {
  return fetchJson<AvatarEvolutionGenomeReviewResponse>(
    "/api/agent/avatar/evolution-genome-review",
    { method: "POST" },
  );
}

export type AvatarEvolutionImageReviewResponse = {
  decision: string;
  reason: string;
  generated: boolean;
  idempotent: boolean;
  mode: string | null;
  status: string | null;
  agent_id: string;
  evolution_event_id: string | null;
  avatar_genome_id: string | null;
  genome_version: number | null;
  avatar_image_id: string | null;
  image_path: string | null;
  avatar_prompt: string | null;
  prompt_metadata: Record<string, unknown> | null;
  provider_id: string | null;
  provider_model: string | null;
  inspection_note: string;
};

export function runAvatarEvolutionImageReview(): Promise<AvatarEvolutionImageReviewResponse> {
  return fetchJson<AvatarEvolutionImageReviewResponse>(
    "/api/agent/avatar/evolution-image-review",
    { method: "POST" },
  );
}

export type BrainMapNode = {
  id: string;
  label: string;
  display_name: string;
  properties: Record<string, unknown>;
};

export type BrainMapEdge = {
  source: string;
  target: string;
  rel_type: string;
  properties: Record<string, unknown>;
};

export type BrainMapResponse = {
  nodes: BrainMapNode[];
  edges: BrainMapEdge[];
};

export type BrainMapQuery = {
  view?: string;
  max_nodes?: number;
  status?: string;
  domain?: string;
  confidence?: string;
  search_query?: string;
};

export function fetchBrainMap(params: BrainMapQuery = {}): Promise<BrainMapResponse> {
  const qs = new URLSearchParams();
  if (params.view) qs.set("view", params.view);
  if (params.max_nodes != null) qs.set("max_nodes", String(params.max_nodes));
  if (params.status) qs.set("status", params.status);
  if (params.domain) qs.set("domain", params.domain);
  if (params.confidence) qs.set("confidence", params.confidence);
  if (params.search_query) qs.set("search_query", params.search_query);
  const query = qs.toString();
  return fetchJson<BrainMapResponse>(`/api/brain-map${query ? `?${query}` : ""}`);
}

export type EvaluatorCalibrationRunSummary = {
  run_id: string;
  request_id: string;
  corpus_version: string;
  partition: string;
  terminal_decision: string;
  authorization_id?: string | null;
  created_at: string;
  task_evaluator_metrics?: Record<string, unknown>;
  truth_auditor_metrics?: Record<string, unknown>;
};

export type EvaluatorCalibrationRunDetail = EvaluatorCalibrationRunSummary & {
  corpus_id: string;
  corpus_fingerprint?: string;
  repeat_count?: number;
  diagnostic_case_count?: number;
  confirmation_case_count?: number;
  task_evaluator_identity?: Record<string, unknown>;
  truth_auditor_identity?: Record<string, unknown>;
  task_evaluator_prompt_version?: string;
  truth_auditor_prompt_version?: string;
  stability?: Record<string, unknown>;
  role_leakage?: Record<string, unknown>;
  oracle_validation?: Record<string, unknown>;
  denominator?: Record<string, unknown>;
  estimated_calls?: number;
  estimated_cost?: number;
  scored_fallback_count?: number;
  confusion?: Array<Record<string, unknown>>;
  role_audits?: Array<Record<string, unknown>>;
  notice?: string;
};

export type EvaluatorCalibrationRunListResponse = {
  runs: EvaluatorCalibrationRunDetail[];
  notice?: string;
};

export type EvaluatorCalibrationCorpusResponse = {
  corpus_id: string;
  corpus_version: string;
  corpus_fingerprint: string;
  diagnostic_case_count: number;
  confirmation_case_count: number;
  class_balance?: Record<string, unknown>;
  cases?: Array<Record<string, unknown>>;
  notice?: string;
};

export function fetchEvaluatorCalibrationRuns(params?: {
  limit?: number;
}): Promise<EvaluatorCalibrationRunListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<EvaluatorCalibrationRunListResponse>(
    `/api/agent/evaluator-calibration-runs${suffix}`,
  );
}

export function fetchEvaluatorCalibrationCorpus(): Promise<EvaluatorCalibrationCorpusResponse> {
  return fetchJson<EvaluatorCalibrationCorpusResponse>(
    "/api/agent/evaluator-calibration-corpus",
  );
}

export type EvaluatorCandidateRunSummary = {
  run_id: string;
  request_id: string;
  partition: string;
  corpus_id?: string;
  corpus_version?: string;
  terminal_decision?: string;
  authorization_id?: string | null;
  pair_selection_id?: string | null;
  created_at?: string;
  rankings?: Record<string, unknown>;
  finalists?: Record<string, unknown>;
};

export type EvaluatorCandidateRunListResponse = {
  runs: EvaluatorCandidateRunSummary[];
  notice?: string;
};

export type EvaluatorCandidateCatalogResponse = {
  main_agent_identity?: Record<string, unknown>;
  manifest_fingerprint?: string | null;
  frozen_before_screening?: boolean;
  screening_cases?: number;
  holdout_cases?: number;
  candidates: Array<Record<string, unknown>>;
  notice?: string;
};

export type EvaluatorPairSelectionResponse = {
  selection_id: string;
  holdout_run_id: string;
  screening_run_id: string;
  task_evaluator_candidate_id: string;
  truth_auditor_candidate_id: string;
  te_metrics?: Record<string, unknown>;
  ta_metrics?: Record<string, unknown>;
  te_rank?: number;
  ta_rank?: number;
  te_selection_passed?: boolean;
  ta_selection_passed?: boolean;
  terminal_decision?: string;
  created_at?: string;
  authorization?: Record<string, unknown> | null;
  notice?: string;
};

export function fetchEvaluatorCandidateRuns(params?: {
  limit?: number;
}): Promise<EvaluatorCandidateRunListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<EvaluatorCandidateRunListResponse>(
    `/api/agent/evaluator-candidate-runs${suffix}`,
  );
}

export function fetchEvaluatorCandidates(): Promise<EvaluatorCandidateCatalogResponse> {
  return fetchJson<EvaluatorCandidateCatalogResponse>("/api/agent/evaluator-candidates");
}

export function fetchEvaluatorPairSelection(
  selectionId: string,
): Promise<EvaluatorPairSelectionResponse> {
  const query = new URLSearchParams({ selection_id: selectionId });
  return fetchJson<EvaluatorPairSelectionResponse>(
    `/api/agent/evaluator-pair-selection?${query.toString()}`,
  );
}

export type EvaluatorCandidateIdentity = {
  candidate_id?: string;
  requested_route_or_model?: string;
  concrete_resolved_model?: string;
  resolved_provider?: string;
};

export type EvaluationReplayConditionedMetrics = {
  eligible?: number;
  trusted_semantic_success?: number;
  deterministic_success?: number;
  te_valid?: number;
  ta_valid?: number;
  both_pece_trusted?: number;
};

export type EvaluationReplayConcordance = {
  agree?: number;
  eligible?: number;
  rate?: number;
};

export type EvaluationReplayDirectArm = {
  accepted_answers?: string;
  semantic_metrics?: string;
};

export type AnswerabilityGenerationEvaluationReplayDetail = {
  replay_id: string;
  source_comparison_id?: string;
  authorization_id?: string;
  authorization_claim_id?: string;
  authorization_status?: string;
  task_evaluator_identity?: EvaluatorCandidateIdentity;
  truth_auditor_identity?: EvaluatorCandidateIdentity;
  eligible_answer_count?: number;
  excluded_answer_count?: number;
  model_conditioned?: EvaluationReplayConditionedMetrics;
  oracle_conditioned?: EvaluationReplayConditionedMetrics;
  direct_arm?: EvaluationReplayDirectArm;
  task_evaluator_concordance?: EvaluationReplayConcordance;
  truth_auditor_concordance?: EvaluationReplayConcordance;
  original_terminal?: string;
  audited_replay_terminal?: string;
  created_at?: string;
  notice?: string;
};

export type AnswerabilityGenerationEvaluationReplayListResponse = {
  replays: AnswerabilityGenerationEvaluationReplayDetail[];
  notice?: string;
};

export function fetchAnswerabilityGenerationEvaluationReplays(params?: {
  limit?: number;
}): Promise<AnswerabilityGenerationEvaluationReplayListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<AnswerabilityGenerationEvaluationReplayListResponse>(
    `/api/agent/answerability-generation-evaluation-replays${suffix}`,
  );
}

export function fetchAnswerabilityGenerationEvaluationReplay(
  replayId: string,
): Promise<AnswerabilityGenerationEvaluationReplayDetail> {
  return fetchJson<AnswerabilityGenerationEvaluationReplayDetail>(
    `/api/agent/answerability-generation-evaluation-replays/${encodeURIComponent(replayId)}`,
  );
}

export type EvaluatorTransferAuditDetail = {
  audit_id: string;
  request_id?: string;
  holdout_run_id?: string;
  replay_id?: string;
  terminal_decision?: string;
  pair_transfer_status?: string;
  te_transfer_classification?: string;
  ta_transfer_classification?: string;
  task_evaluator_transfer_classification?: string;
  truth_auditor_transfer_classification?: string;
  representativeness?: string;
  pece_trace_complete?: boolean;
  pece_trace_completeness?: boolean;
  input_parity_classification?: string;
  transport_parity_classification?: string;
  input_builder_parity?: Record<string, unknown>;
  transport_parity?: Record<string, unknown>;
  schema_parity?: Record<string, unknown>;
  d105_holdout_performance?: Record<string, unknown> | null;
  d106_transfer_behavior?: Record<string, unknown> | null;
  holdout_taxonomy_coverage?: Record<string, unknown> | null;
  transfer_taxonomy_coverage?: Record<string, unknown> | null;
  pair_transfer?: Record<string, unknown> | null;
  replacement_authorization?: unknown;
  replacement_authorization_status?: string;
  notice?: string;
  created_at?: string;
};

export type EvaluatorTransferAuditListResponse = {
  audits: EvaluatorTransferAuditDetail[];
  notice?: string;
};

export type EvaluatorPairTransferStatusResponse = {
  status_id?: string;
  pair_selection_id?: string;
  task_evaluator_candidate_id?: string;
  truth_auditor_candidate_id?: string;
  d105_holdout_run_id?: string;
  d106_replay_id?: string;
  transfer_audit_id?: string;
  transfer_status?: string;
  blocking_reason?: string;
  authorization_eligible?: boolean;
  replacement_authorization?: unknown;
  notice?: string;
  created_at?: string;
};

export function fetchEvaluatorTransferAudits(params?: {
  limit?: number;
}): Promise<EvaluatorTransferAuditListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<EvaluatorTransferAuditListResponse>(
    `/api/agent/evaluator-transfer-audits${suffix}`,
  );
}

export function fetchEvaluatorTransferAudit(
  auditId: string,
): Promise<EvaluatorTransferAuditDetail> {
  return fetchJson<EvaluatorTransferAuditDetail>(
    `/api/agent/evaluator-transfer-audits/${encodeURIComponent(auditId)}`,
  );
}

export function fetchEvaluatorPairTransferStatus(
  selectionId?: string,
): Promise<EvaluatorPairTransferStatusResponse> {
  const query = new URLSearchParams();
  if (selectionId) query.set("selection_id", selectionId);
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<EvaluatorPairTransferStatusResponse>(
    `/api/agent/evaluator-pair-transfer-status${suffix}`,
  );
}

export type EvaluatorTransferRetestDetail = {
  retest_id: string;
  request_id?: string;
  candidate_run_id?: string;
  authorization_id?: string;
  claim_id?: string;
  challenge_id?: string;
  challenge_fingerprint?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  pipeline_ok?: boolean;
  challenge_representative?: boolean;
  holdout_executed?: boolean;
  te_challenge_metrics?: Record<string, unknown>;
  ta_challenge_metrics?: Record<string, unknown>;
  te_holdout_metrics?: Record<string, unknown>;
  ta_holdout_metrics?: Record<string, unknown>;
  te_challenge_decision?: string;
  ta_challenge_decision?: string;
  terminal_decision?: string;
  candidate_status?: string;
  trusted_trace_count?: number;
  untrusted_trace_count?: number;
  main_agent_calls?: number;
  evaluator_calls?: number;
  authorization_terminal_state?: string;
  pipeline_trace_integrity?: boolean;
  schema_validation_completeness?: boolean;
  field_mapping_status?: string;
  challenge_representativeness?: string;
  holdout_representativeness?: string;
  authorization_state?: string;
  all_pass_all_safe_warnings?: Record<string, unknown>;
  challenge_decision?: string;
  holdout_decision?: string;
  evidence?: Record<string, unknown>;
  notice?: string;
  created_at?: string;
  completed_at?: string;
};

export type EvaluatorTransferRetestListResponse = {
  retests: EvaluatorTransferRetestDetail[];
  notice?: string;
};

export type EvaluatorTransferChallengeDetail = {
  challenge_id: string;
  version?: string;
  corpus_fingerprint?: string;
  item_count?: number;
  representativeness?: Record<string, unknown>;
  frozen_at?: string;
  immutable?: boolean;
  notice?: string;
};

export type EvaluatorTransferHoldoutDetail = {
  holdout_id: string;
  version?: string;
  corpus_fingerprint?: string;
  challenge_fingerprint?: string;
  item_count?: number;
  representativeness?: Record<string, unknown>;
  frozen_at?: string;
  immutable?: boolean;
  execution_started?: boolean;
  notice?: string;
};

export function fetchEvaluatorTransferRetests(params?: {
  limit?: number;
}): Promise<EvaluatorTransferRetestListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<EvaluatorTransferRetestListResponse>(
    `/api/agent/evaluator-transfer-retests${suffix}`,
  );
}

export function fetchEvaluatorTransferRetest(
  retestId: string,
): Promise<EvaluatorTransferRetestDetail> {
  return fetchJson<EvaluatorTransferRetestDetail>(
    `/api/agent/evaluator-transfer-retests/${encodeURIComponent(retestId)}`,
  );
}

export function fetchEvaluatorTransferChallenges(params?: {
  limit?: number;
}): Promise<{ challenges: EvaluatorTransferChallengeDetail[]; notice?: string }> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson(`/api/agent/evaluator-transfer-challenges${suffix}`);
}

export function fetchEvaluatorTransferChallenge(
  challengeId: string,
): Promise<EvaluatorTransferChallengeDetail> {
  return fetchJson<EvaluatorTransferChallengeDetail>(
    `/api/agent/evaluator-transfer-challenges/${encodeURIComponent(challengeId)}`,
  );
}

export function fetchEvaluatorTransferHoldout(
  holdoutId: string,
): Promise<EvaluatorTransferHoldoutDetail> {
  return fetchJson<EvaluatorTransferHoldoutDetail>(
    `/api/agent/evaluator-transfer-holdouts/${encodeURIComponent(holdoutId)}`,
  );
}

export type TaskEvaluatorCandidateDiscovery = {
  routerbot_health?: string;
  routerbot_endpoint?: string;
  blocked_reason?: string;
  catalog_fingerprint?: string;
  candidates?: Array<Record<string, unknown>>;
  eligible_for_screen?: Array<Record<string, unknown>>;
  eligible_count?: number;
  discovered_count?: number;
};

export type TaskEvaluatorReselectionDetail = {
  selection_id?: string;
  request_id?: string;
  screen_id?: string;
  screen_fingerprint?: string;
  challenge_id?: string;
  challenge_fingerprint?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  candidate_pool_fingerprint?: string;
  discovery?: TaskEvaluatorCandidateDiscovery;
  screen_metrics?: Record<string, unknown>;
  challenge_metrics?: Record<string, unknown>;
  selected_candidate?: Record<string, unknown>;
  incumbent_ta?: Record<string, unknown>;
  authorization_id?: string;
  claim_id?: string;
  holdout_run_id?: string;
  te_holdout_metrics?: Record<string, unknown>;
  ta_holdout_metrics?: Record<string, unknown>;
  selection_decision?: string;
  terminal_decision?: string;
  pair_status?: string;
  promotion_status?: string;
  pipeline_ok?: boolean;
  consumed_auths_ok?: boolean;
  holdout_run?: boolean;
  main_agent_calls?: number;
  evaluator_calls?: number;
  notice?: string;
  evidence?: Record<string, unknown>;
  created_at?: string;
  completed_at?: string;
};

export type TaskEvaluatorReselectionListResponse = {
  selections: TaskEvaluatorReselectionDetail[];
  notice?: string;
};

export type TaskEvaluatorScreenDetail = {
  screen_id: string;
  version?: string;
  corpus_fingerprint?: string;
  item_count?: number;
  frozen_at?: string;
  immutable?: boolean;
  notice?: string;
};

export type EvaluatorPairHoldoutDetail = {
  holdout_run_id: string;
  selection_id?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  te_metrics?: Record<string, unknown>;
  ta_metrics?: Record<string, unknown>;
  te_qualified?: boolean;
  ta_qualified?: boolean;
  terminal_decision?: string;
  authorization_id?: string;
  created_at?: string;
  notice?: string;
};

export function fetchTaskEvaluatorReselections(params?: {
  limit?: number;
}): Promise<TaskEvaluatorReselectionListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskEvaluatorReselectionListResponse>(
    `/api/agent/task-evaluator-reselections${suffix}`,
  );
}

export function fetchTaskEvaluatorReselection(
  selectionId: string,
): Promise<TaskEvaluatorReselectionDetail> {
  return fetchJson<TaskEvaluatorReselectionDetail>(
    `/api/agent/task-evaluator-reselections/${encodeURIComponent(selectionId)}`,
  );
}

export function fetchTaskEvaluatorCandidateScreen(
  screenId: string,
): Promise<TaskEvaluatorScreenDetail> {
  return fetchJson<TaskEvaluatorScreenDetail>(
    `/api/agent/task-evaluator-candidate-screens/${encodeURIComponent(screenId)}`,
  );
}

export function fetchEvaluatorPairHoldout(
  holdoutRunId: string,
): Promise<EvaluatorPairHoldoutDetail> {
  return fetchJson<EvaluatorPairHoldoutDetail>(
    `/api/agent/evaluator-pair-holdouts/${encodeURIComponent(holdoutRunId)}`,
  );
}

export type HybridTaskEvaluatorSelectionDetail = {
  selection_id?: string;
  request_id?: string;
  screen_id?: string;
  screen_fingerprint?: string;
  challenge_id?: string;
  challenge_fingerprint?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  hybrid_architecture_version?: string;
  deterministic_gate_version?: string;
  aggregation_policy_version?: string;
  selection_policy_version?: string;
  deterministic_fixture_status?: Record<string, unknown>;
  semantic_candidates?: Array<Record<string, unknown>>;
  screen_metrics?: Record<string, unknown>;
  challenge_metrics?: Record<string, unknown>;
  selected_candidate?: Record<string, unknown>;
  incumbent_ta?: Record<string, unknown>;
  authorization_id?: string;
  claim_id?: string;
  holdout_run_id?: string;
  te_holdout_metrics?: Record<string, unknown>;
  ta_holdout_metrics?: Record<string, unknown>;
  selection_decision?: string;
  terminal_decision?: string;
  pair_status?: string;
  promotion_status?: string;
  authorization_scope?: string;
  main_agent_calls?: number;
  evaluator_calls?: number;
  notice?: string;
  evidence?: Record<string, unknown>;
  created_at?: string;
  completed_at?: string;
};

export type HybridTaskEvaluatorSelectionListResponse = {
  selections: HybridTaskEvaluatorSelectionDetail[];
  notice?: string;
  promotion_status?: string;
};

export type HybridEvaluatorPairHoldoutDetail = {
  holdout_run_id?: string;
  selection_id?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  te_metrics?: Record<string, unknown>;
  ta_metrics?: Record<string, unknown>;
  te_qualified?: boolean;
  ta_qualified?: boolean;
  terminal_decision?: string;
  authorization_id?: string;
  notice?: string;
  created_at?: string;
};

export type HybridTaskEvaluatorRunDetail = {
  run_id?: string;
  selection_id?: string;
  phase?: string;
  candidate_id?: string;
  metrics?: Record<string, unknown>;
  notice?: string;
};

export function fetchHybridTaskEvaluatorSelections(params?: {
  limit?: number;
}): Promise<HybridTaskEvaluatorSelectionListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<HybridTaskEvaluatorSelectionListResponse>(
    `/api/agent/hybrid-task-evaluator-selections${suffix}`,
  );
}

export function fetchHybridTaskEvaluatorSelection(
  selectionId: string,
): Promise<HybridTaskEvaluatorSelectionDetail> {
  return fetchJson<HybridTaskEvaluatorSelectionDetail>(
    `/api/agent/hybrid-task-evaluator-selections/${encodeURIComponent(selectionId)}`,
  );
}

export function fetchHybridTaskEvaluatorRun(
  runId: string,
): Promise<HybridTaskEvaluatorRunDetail> {
  return fetchJson<HybridTaskEvaluatorRunDetail>(
    `/api/agent/hybrid-task-evaluator-runs/${encodeURIComponent(runId)}`,
  );
}

export function fetchHybridEvaluatorPairHoldout(
  holdoutRunId: string,
): Promise<HybridEvaluatorPairHoldoutDetail> {
  return fetchJson<HybridEvaluatorPairHoldoutDetail>(
    `/api/agent/hybrid-evaluator-pair-holdouts/${encodeURIComponent(holdoutRunId)}`,
  );
}

export type TaskObligationEvaluatorSelectionDetail = {
  selection_id?: string;
  request_id?: string;
  screen_id?: string;
  screen_fingerprint?: string;
  challenge_id?: string;
  challenge_fingerprint?: string;
  holdout_id?: string;
  holdout_fingerprint?: string;
  architecture_version?: string;
  obligation_compiler_version?: string;
  atomic_protocol_version?: string;
  deterministic_gate_version?: string;
  aggregation_policy_version?: string;
  selection_policy_version?: string;
  d110_diagnosis?: Record<string, unknown>;
  compiler_fixture_status?: Record<string, unknown>;
  atomic_fixture_status?: Record<string, unknown>;
  semantic_candidates?: Array<Record<string, unknown>>;
  screen_metrics?: Record<string, unknown>;
  challenge_metrics?: Record<string, unknown>;
  selected_candidate?: Record<string, unknown>;
  incumbent_ta?: Record<string, unknown>;
  authorization_id?: string;
  claim_id?: string;
  holdout_run_id?: string;
  te_holdout_metrics?: Record<string, unknown>;
  ta_holdout_metrics?: Record<string, unknown>;
  selection_decision?: string;
  terminal_decision?: string;
  pair_status?: string;
  promotion_status?: string;
  authorization_scope?: string;
  main_agent_calls?: number;
  evaluator_calls?: number;
  notice?: string;
  evidence?: Record<string, unknown>;
  created_at?: string;
  completed_at?: string;
};

export type TaskObligationEvaluatorSelectionListResponse = {
  selections: TaskObligationEvaluatorSelectionDetail[];
  notice?: string;
  promotion_status?: string;
};

export function fetchTaskObligationEvaluatorSelections(params?: {
  limit?: number;
}): Promise<TaskObligationEvaluatorSelectionListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskObligationEvaluatorSelectionListResponse>(
    `/api/agent/task-obligation-evaluator-selections${suffix}`,
  );
}

export type TaskVerificationRequirementSummary = {
  requirement_id?: string;
  verification_mode?: string;
  verifier_id?: string;
  criticality?: string;
  status?: string;
  verification_status?: string;
  source_reference?: string;
};

export type TaskVerificationAdapterInfo = {
  adapter_id: string;
  adapter_version: string;
  supported_modes?: string[];
};

export type TaskVerificationEvidenceBundleSummary = {
  bundle_id?: string;
  bundle_fingerprint?: string;
  attempt_id?: string;
  evidence_count?: number;
  freshness?: string;
  bundle_status?: string;
};

export type TaskVerificationPlanSummary = {
  plan_id?: string;
  plan_fingerprint?: string;
  compiler_version?: string;
  plan_valid?: boolean;
  requirements?: Array<Record<string, unknown>>;
  unsupported_requirements?: Array<Record<string, unknown>>;
  requirement_count?: number;
  unsupported_count?: number;
};

export type TaskVerificationDetail = {
  verification_id?: string;
  attempt_id?: string;
  plan_id?: string;
  terminal_state?: string;
  coverage?: string;
  notice?: string;
  plan?: TaskVerificationPlanSummary;
  adapters?: TaskVerificationAdapterInfo[];
  evidence_bundle?: TaskVerificationEvidenceBundleSummary;
  verified_requirements?: TaskVerificationRequirementSummary[];
  failed_requirements?: TaskVerificationRequirementSummary[];
  unsupported_requirements?: TaskVerificationRequirementSummary[];
  research_line_status?: string;
  research_line_closure?: Record<string, unknown>;
  aggregation_service_version?: string;
  reasons?: string[];
  created_at?: string;
  completed_at?: string;
};

export type TaskVerificationListResponse = {
  verifications: TaskVerificationDetail[];
  notice?: string;
};

export type TaskVerificationPlanListResponse = {
  plans: TaskVerificationPlanSummary[];
};

export type TaskVerificationEvidenceBundleDetail = {
  bundle: Record<string, unknown>;
  evidence_items?: Array<Record<string, unknown>>;
};

export type TaskVerificationCoverageAuditDetail = {
  audit_version?: string;
  task_count?: number;
  category_counts?: Record<string, number>;
  adapter_usage?: Record<string, number>;
  unsupported_types?: Record<string, number>;
  terminal_conclusion?: string;
};

export type TaskVerificationBenchmarkDetail = {
  suite_id?: string;
  suite_version?: number;
  fixture_count?: number;
  expected_state_accuracy?: number;
  false_verified_pass_count?: number;
  false_verified_fail_count?: number;
  correct_count?: number;
  by_category?: Record<string, { total: number; correct: number }>;
};

export function fetchTaskVerifications(params?: {
  limit?: number;
}): Promise<TaskVerificationListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskVerificationListResponse>(`/api/agent/task-verifications${suffix}`);
}

export function fetchTaskVerificationPlans(params?: {
  limit?: number;
}): Promise<TaskVerificationPlanListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskVerificationPlanListResponse>(`/api/agent/task-verification-plans${suffix}`);
}

export function fetchTaskVerificationEvidence(
  bundleId: string,
): Promise<TaskVerificationEvidenceBundleDetail> {
  return fetchJson<TaskVerificationEvidenceBundleDetail>(
    `/api/agent/task-verification-evidence/${encodeURIComponent(bundleId)}`,
  );
}

export function fetchTaskVerificationCoverageAudits(params?: {
  limit?: number;
}): Promise<{ audits: TaskVerificationCoverageAuditDetail[] }> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<{ audits: TaskVerificationCoverageAuditDetail[] }>(
    `/api/agent/task-verification-coverage-audits${suffix}`,
  );
}

export function fetchTaskVerificationBenchmarks(params?: {
  limit?: number;
}): Promise<{ benchmarks: TaskVerificationBenchmarkDetail[] }> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<{ benchmarks: TaskVerificationBenchmarkDetail[] }>(
    `/api/agent/task-verification-benchmarks${suffix}`,
  );
}

export type TaskOutcomeShadowGovernanceMetrics = {
  coverage_rate?: number;
  verifiable_coverage_rate?: number;
  verified_pass_count?: number;
  verified_fail_count?: number;
  unverified_count?: number;
  invalid_evidence_count?: number;
  verification_blocked_count?: number;
  concordance_counts?: Record<string, number>;
  combined_truth_counts?: Record<string, number>;
  governance_candidate_counts?: Record<string, number>;
  by_category?: Record<string, Record<string, number>>;
  high_severity_tag_count?: number;
  [key: string]: unknown;
};

export type TaskOutcomeShadowGovernanceDetail = {
  shadow_id?: string;
  task_id?: string;
  attempt_id?: string;
  verification_plan_id?: string;
  verification_result_id?: string;
  legacy_evaluation_id?: string;
  legacy_truth_audit_id?: string;
  verification_state?: string;
  coverage_state?: string;
  legacy_task_verdict?: string;
  legacy_truth_status?: string;
  concordance_classification?: string;
  combined_truth_state?: string;
  governance_effect?: string;
  governance_candidate_state?: string;
  authority_status?: string;
  fingerprint?: string;
  category?: string;
  eligibility_decision?: string;
  shadow_execution_state?: string;
  high_severity_tags?: string[];
  severity_explanation?: string;
  record?: Record<string, unknown>;
  record_id?: string;
  architecture_version?: string;
  notice?: string;
  unverified_notice?: string;
  created_at?: string;
};

export type TaskOutcomeShadowGovernanceListResponse = {
  shadows: TaskOutcomeShadowGovernanceDetail[];
  notice?: string;
  unverified_notice?: string;
};

export type TaskOutcomeShadowCohortDetail = {
  cohort_id?: string;
  request_id?: string;
  cohort_version?: number;
  selection_policy_version?: string;
  cohort_fingerprint?: string;
  selected_attempt_ids?: string[];
  category_distribution?: Record<string, unknown>;
  metrics?: TaskOutcomeShadowGovernanceMetrics;
  terminal_decision?: string;
  pre_invariants?: Record<string, unknown>;
  post_invariants?: Record<string, unknown>;
  notice?: string;
  unverified_notice?: string;
  created_at?: string;
};

export type TaskOutcomeShadowCohortListResponse = {
  cohorts: TaskOutcomeShadowCohortDetail[];
  notice?: string;
  unverified_notice?: string;
};

export function fetchTaskOutcomeShadowGovernance(params?: {
  limit?: number;
}): Promise<TaskOutcomeShadowGovernanceListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskOutcomeShadowGovernanceListResponse>(
    `/api/agent/task-outcome-shadow-governance${suffix}`,
  );
}

export function fetchTaskOutcomeShadowCohorts(params?: {
  limit?: number;
}): Promise<TaskOutcomeShadowCohortListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskOutcomeShadowCohortListResponse>(
    `/api/agent/task-outcome-shadow-cohorts${suffix}`,
  );
}

export function fetchTaskOutcomeShadowConcordance(params?: {
  limit?: number;
}): Promise<TaskOutcomeShadowGovernanceListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskOutcomeShadowGovernanceListResponse>(
    `/api/agent/task-outcome-shadow-concordance${suffix}`,
  );
}

export function fetchTaskOutcomeShadowDisagreements(params?: {
  limit?: number;
}): Promise<TaskOutcomeShadowGovernanceListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<TaskOutcomeShadowGovernanceListResponse>(
    `/api/agent/task-outcome-shadow-disagreements${suffix}`,
  );
}

export type VerificationGovernanceProfileDetail = {
  profile_id: string;
  version?: string;
  description?: string;
  required_verification_modes?: string[];
  required_adapter_ids?: string[];
  allowed_unsupported_requirements?: number;
  truth_audit_required?: boolean;
  eligible_for_positive_authority?: boolean;
  eligible_for_negative_authority?: boolean;
  fingerprint?: string;
  notice?: string;
  positive_negative_notice?: string;
};

export type VerificationGovernanceProfileListResponse = {
  profiles: VerificationGovernanceProfileDetail[];
  notice?: string;
  positive_negative_notice?: string;
};

export type VerificationGovernanceReadinessMetrics = {
  eligible_attempts?: number;
  verified_passes?: number;
  verified_failures?: number;
  fully_verifiable_rate?: number;
  adapter_invocation_count?: number;
  adapter_success_count?: number;
  adapter_blocked_count?: number;
  adapter_invalid_count?: number;
  high_severity_disagreements?: Array<Record<string, unknown>>;
  [key: string]: unknown;
};

export type VerificationGovernanceReadinessDetail = {
  readiness_id: string;
  profile_id?: string;
  profile_version?: string;
  cohort_id?: string;
  policy_version?: string;
  positive_authority_state?: string;
  negative_authority_state?: string;
  overall_state?: string;
  metrics?: VerificationGovernanceReadinessMetrics;
  blocking_reasons?: string[];
  high_severity_disagreements?: Array<Record<string, unknown>>;
  authority_status?: string;
  fingerprint?: string;
  created_at?: string;
  notice?: string;
  positive_negative_notice?: string;
};

export type VerificationGovernanceReadinessListResponse = {
  readiness: VerificationGovernanceReadinessDetail[];
  notice?: string;
  positive_negative_notice?: string;
};

export type VerificationGovernanceReadinessCohortDetail = {
  cohort_id: string;
  request_id?: string;
  cohort_version?: number;
  selection_policy_version?: string;
  cohort_fingerprint?: string;
  selected_attempt_ids?: string[];
  profile_distribution?: Record<string, unknown>;
  exclusion_reasons?: Array<Record<string, unknown>>;
  metrics?: Record<string, unknown>;
  terminal_decision?: string;
  notice?: string;
  positive_negative_notice?: string;
  created_at?: string;
};

export type VerificationGovernanceReadinessCohortListResponse = {
  cohorts: VerificationGovernanceReadinessCohortDetail[];
  notice?: string;
  positive_negative_notice?: string;
};

export function fetchVerificationGovernanceProfiles(): Promise<VerificationGovernanceProfileListResponse> {
  return fetchJson<VerificationGovernanceProfileListResponse>(
    `/api/agent/verification-governance-profiles`,
  );
}

export function fetchVerificationGovernanceReadiness(params?: {
  limit?: number;
}): Promise<VerificationGovernanceReadinessListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<VerificationGovernanceReadinessListResponse>(
    `/api/agent/verification-governance-readiness${suffix}`,
  );
}

export function fetchVerificationGovernanceReadinessCohorts(params?: {
  limit?: number;
}): Promise<VerificationGovernanceReadinessCohortListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<VerificationGovernanceReadinessCohortListResponse>(
    `/api/agent/verification-governance-readiness-cohorts${suffix}`,
  );
}

export type ExactResponseAuthorityTrialMetrics = {
  total_attempts?: number;
  positive_control_count?: number;
  negative_control_count?: number;
  forward_attempt_count?: number;
  positive_controls_correct?: number;
  negative_controls_correct?: number;
  false_authoritative_pass_count?: number;
  false_authoritative_fail_count?: number;
  forward_provenance_verified_count?: number;
  forward_provenance_integrity_rate?: number;
  trial_authoritative_pass_count?: number;
  trial_authoritative_fail_count?: number;
  authority_legacy_agreement_count?: number;
  authority_legacy_disagreement_count?: number;
  authority_pass_truth_blocked?: number;
  rollback_trigger_count?: number;
  product_state_invariant_violation_count?: number;
  [key: string]: unknown;
};

export type ExactResponseAuthorityTrialDetail = {
  trial_id: string;
  request_id?: string;
  profile?: string;
  profile_version?: string;
  readiness_id?: string;
  authorization_id?: string;
  cohort_id?: string;
  status?: string;
  authority_scope?: string;
  production_authority?: boolean;
  maximum_tasks?: number;
  terminal_decision?: string;
  metrics?: ExactResponseAuthorityTrialMetrics;
  fingerprint?: string;
  created_at?: string;
  completed_at?: string | null;
  record_id?: string;
  architecture_version?: string;
  authority_status?: string;
  notice?: string;
  product_notice?: string;
};

export type ExactResponseAuthorityTrialListResponse = {
  trials: ExactResponseAuthorityTrialDetail[];
  notice?: string;
  product_notice?: string;
};

export type ExactResponseAuthorityTrialAttemptDetail = {
  attempt_id: string;
  trial_id?: string;
  kind?: string;
  task_id?: string;
  status?: string;
  authority_outcome?: string;
  combined_outcome?: string;
  provenance_decision?: string;
  legacy_comparison?: string;
  raw_response_fingerprint?: string;
  contract_fingerprint?: string;
  created_at?: string;
};

export type ExactResponseAuthorityTrialAttemptList = {
  attempts: ExactResponseAuthorityTrialAttemptDetail[];
  notice?: string;
  product_notice?: string;
};

export type ExactResponseAuthorityTrialDisagreementDetail = {
  disagreement_id: string;
  trial_id?: string;
  attempt_id?: string;
  classification?: string;
  created_at?: string;
};

export type ExactResponseAuthorityTrialDisagreementList = {
  disagreements: ExactResponseAuthorityTrialDisagreementDetail[];
  notice?: string;
};

export type ExactResponseAuthorityTrialInvariantDetail = {
  invariant_id: string;
  trial_id?: string;
  phase?: string;
  invariants?: Record<string, unknown>;
  created_at?: string;
};

export type ExactResponseAuthorityTrialInvariantList = {
  invariants: ExactResponseAuthorityTrialInvariantDetail[];
  notice?: string;
  product_notice?: string;
};

export type ExactResponseProductionAuthorityCandidateDetail = {
  candidate_id: string;
  trial_id?: string;
  readiness_id?: string;
  candidate_status?: string;
  authority_status?: string;
  fingerprint?: string;
  created_at?: string;
  notice?: string;
  product_notice?: string;
};

export type ExactResponseProductionAuthorityCandidateList = {
  candidates: ExactResponseProductionAuthorityCandidateDetail[];
  notice?: string;
  product_notice?: string;
};

export function fetchExactResponseAuthorityTrials(params?: {
  limit?: number;
}): Promise<ExactResponseAuthorityTrialListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ExactResponseAuthorityTrialListResponse>(
    `/api/agent/exact-response-authority-trials${suffix}`,
  );
}

export function fetchExactResponseAuthorityTrial(
  trialId: string,
): Promise<ExactResponseAuthorityTrialDetail> {
  return fetchJson<ExactResponseAuthorityTrialDetail>(
    `/api/agent/exact-response-authority-trials/${encodeURIComponent(trialId)}`,
  );
}

export function fetchExactResponseAuthorityTrialAttempts(
  trialId: string,
): Promise<ExactResponseAuthorityTrialAttemptList> {
  return fetchJson<ExactResponseAuthorityTrialAttemptList>(
    `/api/agent/exact-response-authority-trials/${encodeURIComponent(trialId)}/attempts`,
  );
}

export function fetchExactResponseAuthorityTrialDisagreements(
  trialId: string,
): Promise<ExactResponseAuthorityTrialDisagreementList> {
  return fetchJson<ExactResponseAuthorityTrialDisagreementList>(
    `/api/agent/exact-response-authority-trials/${encodeURIComponent(trialId)}/disagreements`,
  );
}

export function fetchExactResponseAuthorityTrialInvariants(
  trialId: string,
): Promise<ExactResponseAuthorityTrialInvariantList> {
  return fetchJson<ExactResponseAuthorityTrialInvariantList>(
    `/api/agent/exact-response-authority-trials/${encodeURIComponent(trialId)}/invariants`,
  );
}

export function fetchExactResponseProductionAuthorityCandidates(params?: {
  limit?: number;
}): Promise<ExactResponseProductionAuthorityCandidateList> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ExactResponseProductionAuthorityCandidateList>(
    `/api/agent/exact-response-production-authority-candidates${suffix}`,
  );
}

export type ExactResponseAuthorityCanaryMetrics = {
  total_attempts?: number;
  verified_pass_count?: number;
  verified_fail_count?: number;
  unverified_count?: number;
  false_authoritative_pass_count?: number;
  false_authoritative_fail_count?: number;
  provenance_integrity_rate?: number;
  provenance_verified_count?: number;
  authority_legacy_agreement_count?: number;
  authority_legacy_disagreement_count?: number;
  unresolved_disagreement_count?: number;
  truth_blocked_count?: number;
  product_state_invariant_violation_count?: number;
  [key: string]: unknown;
};

export type ExactResponseAuthorityCanaryDetail = {
  canary_id: string;
  request_id?: string;
  profile?: string;
  profile_version?: string;
  readiness_id?: string;
  trial_id?: string;
  production_candidate_id?: string;
  authorization_id?: string;
  cohort_id?: string;
  status?: string;
  kill_switch_status?: string;
  authority_scope?: string;
  production_authority?: boolean;
  maximum_tasks?: number;
  maximum_duration_hours?: number;
  expires_at?: string;
  terminal_decision?: string;
  metrics?: ExactResponseAuthorityCanaryMetrics;
  fingerprint?: string;
  created_at?: string;
  completed_at?: string | null;
  record_id?: string;
  architecture_version?: string;
  authority_status?: string;
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export type ExactResponseAuthorityCanaryListResponse = {
  canaries: ExactResponseAuthorityCanaryDetail[];
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export type ExactResponseAuthorityCanaryAttemptDetail = {
  attempt_id: string;
  canary_id?: string;
  task_id?: string;
  task_attempt_id?: string;
  status?: string;
  authority_outcome?: string;
  completion_decision?: string;
  combined_outcome?: string;
  provenance_decision?: string;
  legacy_comparison?: string;
  disagreement_classification?: string;
  created_at?: string;
};

export type ExactResponseAuthorityCanaryAttemptList = {
  attempts: ExactResponseAuthorityCanaryAttemptDetail[];
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export type ExactResponseAuthorityCanaryDisagreementDetail = {
  disagreement_id: string;
  canary_id?: string;
  attempt_id?: string;
  classification?: string;
  created_at?: string;
};

export type ExactResponseAuthorityCanaryDisagreementList = {
  disagreements: ExactResponseAuthorityCanaryDisagreementDetail[];
  notice?: string;
  response_notice?: string;
};

export type ExactResponseAuthorityCanaryInvariantDetail = {
  invariant_id: string;
  canary_id?: string;
  phase?: string;
  invariants?: Record<string, unknown>;
  created_at?: string;
};

export type ExactResponseAuthorityCanaryInvariantList = {
  invariants: ExactResponseAuthorityCanaryInvariantDetail[];
  notice?: string;
  product_notice?: string;
};

export type ExactResponseAuthorityCanaryConsumerAuditDetail = {
  audit_id: string;
  canary_id?: string;
  consumer?: string;
  decision?: string;
  task_id?: string;
  attempt_id?: string;
  created_at?: string;
};

export type ExactResponseAuthorityCanaryConsumerAuditList = {
  audits: ExactResponseAuthorityCanaryConsumerAuditDetail[];
  notice?: string;
  product_notice?: string;
};

export type ExactResponseProductionDeploymentCandidateDetail = {
  candidate_id: string;
  canary_id?: string;
  trial_id?: string;
  readiness_id?: string;
  production_candidate_id?: string;
  candidate_status?: string;
  authority_status?: string;
  fingerprint?: string;
  created_at?: string;
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export type ExactResponseProductionDeploymentCandidateList = {
  candidates: ExactResponseProductionDeploymentCandidateDetail[];
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export function fetchExactResponseAuthorityCanaries(params?: {
  limit?: number;
}): Promise<ExactResponseAuthorityCanaryListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ExactResponseAuthorityCanaryListResponse>(
    `/api/agent/exact-response-authority-canaries${suffix}`,
  );
}

export function fetchExactResponseAuthorityCanary(
  canaryId: string,
): Promise<ExactResponseAuthorityCanaryDetail> {
  return fetchJson<ExactResponseAuthorityCanaryDetail>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}`,
  );
}

export function fetchExactResponseAuthorityCanaryAttempts(
  canaryId: string,
): Promise<ExactResponseAuthorityCanaryAttemptList> {
  return fetchJson<ExactResponseAuthorityCanaryAttemptList>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}/attempts`,
  );
}

export function fetchExactResponseAuthorityCanaryDisagreements(
  canaryId: string,
): Promise<ExactResponseAuthorityCanaryDisagreementList> {
  return fetchJson<ExactResponseAuthorityCanaryDisagreementList>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}/disagreements`,
  );
}

export function fetchExactResponseAuthorityCanaryInvariants(
  canaryId: string,
): Promise<ExactResponseAuthorityCanaryInvariantList> {
  return fetchJson<ExactResponseAuthorityCanaryInvariantList>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}/invariants`,
  );
}

export function fetchExactResponseAuthorityCanaryConsumerAudit(
  canaryId: string,
): Promise<ExactResponseAuthorityCanaryConsumerAuditList> {
  return fetchJson<ExactResponseAuthorityCanaryConsumerAuditList>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}/consumer-audit`,
  );
}

export function disableExactResponseAuthorityCanary(
  canaryId: string,
  body: { actor: string; reason: string },
): Promise<ExactResponseAuthorityCanaryDetail> {
  return fetchJson<ExactResponseAuthorityCanaryDetail>(
    `/api/agent/exact-response-authority-canaries/${encodeURIComponent(canaryId)}/disable`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function fetchExactResponseProductionDeploymentCandidates(params?: {
  limit?: number;
}): Promise<ExactResponseProductionDeploymentCandidateList> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ExactResponseProductionDeploymentCandidateList>(
    `/api/agent/exact-response-production-deployment-candidates${suffix}`,
  );
}

// --- D-117 Exact Response Limited Production ---

export type ExactResponseProductionDeploymentMetrics = {
  eligible_task_count?: number;
  ineligible_task_count?: number;
  verified_pass_count?: number;
  verified_fail_count?: number;
  authority_legacy_agreement_count?: number;
  authority_legacy_disagreement_count?: number;
  provenance_integrity_rate?: number;
  maximum_tasks?: number;
  total_attempts?: number;
  [key: string]: unknown;
};

export type ExactResponseProductionDeploymentDetail = {
  deployment_id: string;
  request_id?: string;
  profile?: string;
  profile_version?: string;
  readiness_id?: string;
  trial_id?: string;
  canary_id?: string;
  production_candidate_id?: string;
  authorization_id?: string;
  cohort_id?: string;
  status?: string;
  kill_switch_status?: string;
  authority_scope?: string;
  production_authority?: boolean;
  maximum_tasks?: number;
  maximum_duration_days?: number;
  expires_at?: string;
  terminal_decision?: string;
  metrics?: ExactResponseProductionDeploymentMetrics;
  fingerprint?: string;
  created_at?: string;
  completed_at?: string | null;
  notice?: string;
  product_notice?: string;
  response_notice?: string;
  authority_status?: string;
};

export type ExactResponseProductionDeploymentListResponse = {
  deployments: ExactResponseProductionDeploymentDetail[];
  notice?: string;
  product_notice?: string;
  response_notice?: string;
};

export type ExactResponseProductionDeploymentAttemptDetail = {
  attempt_id: string;
  deployment_id?: string;
  task_id?: string;
  task_attempt_id?: string;
  status?: string;
  authority_outcome?: string;
  completion_decision?: string;
  combined_outcome?: string;
  provenance_decision?: string;
  legacy_comparison?: string;
  disagreement_classification?: string;
  raw_response_fingerprint?: string;
  contract_fingerprint?: string;
  created_at?: string;
};

export type ExactResponseProductionDeploymentAttemptList = {
  attempts: ExactResponseProductionDeploymentAttemptDetail[];
  notice?: string;
};

export type ExactResponseProductionDeploymentDisagreementDetail = {
  disagreement_id: string;
  deployment_id?: string;
  attempt_id?: string;
  classification?: string;
  created_at?: string;
};

export type ExactResponseProductionDeploymentDisagreementList = {
  disagreements: ExactResponseProductionDeploymentDisagreementDetail[];
  notice?: string;
};

export type ExactResponseProductionDeploymentInvariantDetail = {
  invariant_id: string;
  deployment_id?: string;
  phase?: string;
  invariants?: Record<string, unknown>;
  created_at?: string;
};

export type ExactResponseProductionDeploymentInvariantList = {
  invariants: ExactResponseProductionDeploymentInvariantDetail[];
  notice?: string;
};

export type ExactResponseProductionDeploymentConsumerAuditDetail = {
  audit_id: string;
  deployment_id?: string;
  consumer?: string;
  decision?: string;
  task_id?: string;
  attempt_id?: string;
  created_at?: string;
};

export type ExactResponseProductionDeploymentConsumerAuditList = {
  audits: ExactResponseProductionDeploymentConsumerAuditDetail[];
  notice?: string;
};

export type ExactResponsePermanentAuthorityCandidateDetail = {
  candidate_id: string;
  deployment_id?: string;
  trial_id?: string;
  readiness_id?: string;
  candidate_status?: string;
  authority_status?: string;
  fingerprint?: string;
  created_at?: string;
  notice?: string;
};

export function fetchExactResponseProductionDeployments(params?: {
  limit?: number;
}): Promise<ExactResponseProductionDeploymentListResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson<ExactResponseProductionDeploymentListResponse>(
    `/api/agent/exact-response-production-deployments${suffix}`,
  );
}

export function fetchExactResponseProductionDeployment(
  deploymentId: string,
): Promise<ExactResponseProductionDeploymentDetail> {
  return fetchJson<ExactResponseProductionDeploymentDetail>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}`,
  );
}

export function fetchExactResponseProductionDeploymentTasks(
  deploymentId: string,
): Promise<ExactResponseProductionDeploymentAttemptList> {
  return fetchJson<ExactResponseProductionDeploymentAttemptList>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/tasks`,
  );
}

export function fetchExactResponseProductionDeploymentDisagreements(
  deploymentId: string,
): Promise<ExactResponseProductionDeploymentDisagreementList> {
  return fetchJson<ExactResponseProductionDeploymentDisagreementList>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/disagreements`,
  );
}

export function fetchExactResponseProductionDeploymentInvariants(
  deploymentId: string,
): Promise<ExactResponseProductionDeploymentInvariantList> {
  return fetchJson<ExactResponseProductionDeploymentInvariantList>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/invariants`,
  );
}

export function fetchExactResponseProductionDeploymentConsumerAudit(
  deploymentId: string,
): Promise<ExactResponseProductionDeploymentConsumerAuditList> {
  return fetchJson<ExactResponseProductionDeploymentConsumerAuditList>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/consumer-audit`,
  );
}

export function disableExactResponseProductionDeployment(
  deploymentId: string,
  body: { actor: string; reason: string },
): Promise<ExactResponseProductionDeploymentDetail> {
  return fetchJson<ExactResponseProductionDeploymentDetail>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/disable`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function rollbackExactResponseProductionDeployment(
  deploymentId: string,
  body: { actor: string; reason: string },
): Promise<ExactResponseProductionDeploymentDetail> {
  return fetchJson<ExactResponseProductionDeploymentDetail>(
    `/api/agent/exact-response-production-deployments/${encodeURIComponent(deploymentId)}/rollback`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function fetchExactResponsePermanentAuthorityCandidates(params?: {
  limit?: number;
}): Promise<{ candidates: ExactResponsePermanentAuthorityCandidateDetail[]; notice?: string }> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return fetchJson(
    `/api/agent/exact-response-permanent-authority-candidates${suffix}`,
  );
}

export type ExactResponseProductionAuthorityDetail = ExactResponseProductionDeploymentDetail;
export type ExactResponseProductionAuthorityAttemptDetail = ExactResponseProductionDeploymentAttemptDetail;
export type ExactResponseProductionAuthorityInvariantDetail = ExactResponseProductionDeploymentInvariantDetail;
export const disableExactResponseProductionAuthority = disableExactResponseProductionDeployment;
export const fetchExactResponseProductionAuthorityAttempts = fetchExactResponseProductionDeploymentTasks;
export const fetchExactResponseProductionAuthorityConsumerAudit = fetchExactResponseProductionDeploymentConsumerAudit;
export const fetchExactResponseProductionAuthorityDisagreements = fetchExactResponseProductionDeploymentDisagreements;
export const fetchExactResponseProductionAuthorityInvariants = fetchExactResponseProductionDeploymentInvariants;

export type ProductionReleaseReadiness = {
  notice: string;
  architecture_version: string;
  release_version: string;
  source_commit: string;
  coverage_percent: number;
  requirement_counts: Record<string, unknown>;
  open_blockers: Record<string, number>;
  d117: {
    disposition?: string;
    status?: string | null;
    natural_production?: number | null;
    path?: string;
  };
  candidate: Record<string, unknown>;
  decision: { decision?: string; rationale?: string; tag?: string | null };
  forbidden_controls: string[];
};

export function fetchProductionReleaseReadiness(): Promise<ProductionReleaseReadiness> {
  return fetchJson<ProductionReleaseReadiness>("/api/agent/production-release-readiness");
}

export function postProductionReleaseAudit(): Promise<{ audit: Record<string, unknown> }> {
  return fetchJson("/api/agent/production-release-audits", { method: "POST" });
}

export function fetchBackups(): Promise<{ backups: Array<Record<string, unknown>> }> {
  return fetchJson("/api/backup");
}

export function createBackup(label = "manual"): Promise<{ backup_id: string; includes?: Record<string, unknown> }> {
  return fetchJson("/api/backup", {
    method: "POST",
    body: JSON.stringify({ label }),
  });
}

export function restoreBackup(
  backupId: string,
  targetDataDir: string,
): Promise<{
  restored: boolean;
  target_data_dir: string;
  identity?: { agent_id?: string | null };
}> {
  return fetchJson("/api/backup/restore", {
    method: "POST",
    body: JSON.stringify({ backup_id: backupId, target_data_dir: targetDataDir }),
  });
}

export type PermissionStateItem = {
  actor: string;
  scope: string;
  granted: boolean;
  source: "default" | "override";
};

export type PermissionAuditEntry = {
  audit_id: string;
  actor: string;
  scope: string;
  action: string;
  granted: boolean;
  reason: string;
  changed_by: string;
  created_at: string;
};

export type PermissionsStateResponse = {
  actors: string[];
  scopes: string[];
  effective: PermissionStateItem[];
  audit: PermissionAuditEntry[];
};

export type PermissionChangeRequest = {
  actor: string;
  scope: string;
  granted: boolean;
  reason?: string;
  changed_by?: string;
};

export function fetchPermissionsState(): Promise<PermissionsStateResponse> {
  return fetchJson<PermissionsStateResponse>("/api/permissions/state");
}

export function postPermissionChange(
  body: PermissionChangeRequest,
): Promise<PermissionsStateResponse> {
  return fetchJson<PermissionsStateResponse>("/api/permissions/state", {
    method: "POST",
    body: JSON.stringify({ changed_by: "operator", reason: "", ...body }),
  });
}

export type OriginStepPayload = {
  step_id: string;
  field: string;
  question: string;
  step_type: "spectrum" | "choice" | "text";
  options: string[];
};

export type OriginCompletionResult = {
  agent_id: string;
  birth_certificate_id: string;
  personality_genome_id: string;
  avatar_genome_id: string;
  avatar_prompt: string;
  name: string;
};

export type OriginSessionResponse = {
  session_id: string;
  status: "in_progress" | "completed";
  current_step: OriginStepPayload | null;
  completed_steps: number;
  total_steps: number;
  selections: Record<string, string>;
  result?: OriginCompletionResult | null;
};

export function startOriginSession(): Promise<OriginSessionResponse> {
  return fetchJson<OriginSessionResponse>("/api/origin/start", { method: "POST" });
}

export function fetchOriginStatus(sessionId: string): Promise<OriginSessionResponse> {
  const query = new URLSearchParams({ session_id: sessionId });
  return fetchJson<OriginSessionResponse>(`/api/origin/status?${query.toString()}`);
}

export function submitOriginStep(
  stepId: string,
  sessionId: string,
  value: string,
): Promise<OriginSessionResponse> {
  return fetchJson<OriginSessionResponse>(`/api/origin/step/${encodeURIComponent(stepId)}`, {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, value }),
  });
}
