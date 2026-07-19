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
- `backend/app/services/agent_loop_service.py` — main agent loop; sequential eval/truth/unknown threads (D-089)
- `backend/app/services/xp_service.py` — XP formula, ledger replay, award_mastery_xp_once idempotent skill_mastered
- `backend/app/api/agent.py` — GET summary + POST recompute-level + GET living-state + GET brain-health
- `backend/app/services/brain_health_service.py` — read-only Brain Health aggregation (D-073)
- `backend/app/services/brain_repair_proposal_service.py` — read-only repair proposals from Brain Health (D-074)
- `backend/app/services/brain_repair_execution_service.py` — governed Kuzu sync-gap repair execution (D-075)
- `backend/app/services/brain_deduper_proposal_service.py` — read-only duplicate candidate proposals (D-076)
- `backend/app/services/brain_dedupe_execution_service.py` — governed non-destructive dedupe link execution (D-077)
- `backend/app/services/dedupe_link_influence_readiness_service.py` — read-only dedupe link readiness evaluation (D-078)
- `backend/app/services/dedupe_link_influence_service.py` — readiness→Brain Health/proposal severity influence (D-079)
- `backend/app/services/skill_archive_proposal_service.py` — proposal-only archive recommendations from duplicate evidence (D-080)
- `backend/app/services/skill_archive_execution_service.py` — governed archive_duplicate_skill_candidate execution (D-081)
- `backend/app/services/skill_archive_outcome_review_service.py` — read-only archive outcome integrity review (D-082)
- `backend/app/schemas/skill_archive_outcome_review.py` — Archive Outcome Review API models (D-082)
- `backend/app/schemas/skill_archive_proposal.py` — Skill Archive Proposal API models (D-080)
- `backend/app/schemas/dedupe_link_influence_readiness.py` — Dedupe Link Readiness API models
- `backend/app/schemas/brain_health.py` — Brain Health API models
- `backend/app/schemas/brain_repair_proposal.py` — Brain Repair Proposal API models
- `backend/app/schemas/brain_repair_execution.py` — Brain Repair Execution API models
- `backend/app/schemas/brain_dedupe_proposal.py` — Brain Dedupe Proposal API models
- `backend/app/schemas/brain_dedupe_execution.py` — Brain Dedupe Execution API models
- `frontend/src/components/DedupeLinkReadinessPanel.tsx` — Dedupe Link Readiness inspection UI
- `frontend/src/components/ArchiveOutcomeReviewPanel.tsx` — Archive Outcome Review inspection UI (D-082)
- `frontend/src/components/SkillArchiveProposalsPanel.tsx` — Skill Archive Proposals inspection UI (D-080)
- `frontend/src/components/BrainDedupeProposalsPanel.tsx` — Brain Dedupe Proposals UI with link execution
- `frontend/src/components/BrainRepairProposalsPanel.tsx` — Brain Repair Proposals UI section
- `backend/app/services/living_state_service.py` — read-only living state aggregation (D-072)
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
- `backend/tests/test_mastery_xp.py` — mastery XP idempotency, growth sync, Kuzu XPEvent, no evolution/avatar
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
- `backend/tests/conftest.py` — shared fixtures with Kuzu gc cleanup + post-battle depth reset
- `backend/tests/test_task_pipeline_determinism.py` — D-089 isolation/idempotency regression tests
- `scripts/run_task_pipeline_stability_gate.py` — D-089 repeated task-pipeline stability gate

## Frontend
- `frontend/src/app/layout.tsx` — dashboard shell, nav, theme toggle
- `frontend/src/app/operator-pages.css` — shared operator/governance pixel page chrome
- `frontend/src/app/provider-lab/page.tsx` — Provider Lab live status UI
- `frontend/src/app/battle-console/page.tsx` — Battle Console prompt submit, canvas arena, history
- `frontend/src/app/battle-console/battle.css` — Battle Console page and arena styles
- `frontend/src/lib/battleScene.ts` — pure drawBattleScene helper and BattleSceneState
- `frontend/src/components/battle/BattleScene.tsx` — battle canvas component (320×180)
- `frontend/scripts/check_battle_scene.mjs` — text check for battleScene exports
- `frontend/tests/battle-scene.spec.ts` — Playwright smoke for battle canvas + move panel
- `frontend/src/app/unknown-quests/page.tsx` — Unknown Quests board and research details
- `frontend/src/app/unknown-quests/quests.css` — Unknown Quests page styles
- `backend/app/api/moves.py` — GET/POST/PATCH/archive moves via SkillLifecycleService
- `backend/app/services/move_mastery_readiness_service.py` — read-only mastery readiness for active moves
- `backend/app/services/evolution_readiness_service.py` — evolution readiness inspection; consumes Brain Health gate (D-084)
- `backend/app/services/evolution_brain_health_gate_service.py` — evolution-safe Brain Health gate projection (D-084)
- `backend/app/services/evolution_golden_eval_gate_service.py` — governed Golden Eval gate + PECE confidence (D-085/D-087)
- `backend/app/services/evolution_evaluation_confidence_gate_service.py` — read-only PECE trust validation (D-087/D-088)
- `backend/app/services/evolution_task_performance_confidence_service.py` — task eval PECE projection (D-088)
- `backend/app/services/evolution_truth_audit_confidence_service.py` — truth audit PECE projection (D-088)
- `backend/app/services/provider_evaluator_confidence_evidence_service.py` — append-only eval trust evidence (D-086)
- `backend/app/services/evolution_signal_integration_audit_service.py` — read-only signal-to-readiness integration audit (D-083)
- `backend/app/services/evolution_governance_service.py` — governed evolution review and EvolutionEvent persistence
- `backend/app/schemas/evolution_readiness.py` — evolution readiness API models
- `backend/app/schemas/evolution_signal_integration_audit.py` — evolution signal integration audit API models (D-083)
- `backend/app/schemas/evolution_review.py` — evolution governance review API models
- `backend/tests/test_evolution_readiness.py` — evolution readiness gates, no-mutation proofs
- `backend/tests/test_evolution_brain_health_gate.py` — Brain Health gate integration tests (D-084)
- `backend/tests/test_evolution_golden_eval_gate.py` — Golden Eval gate integration tests (D-085)
- `backend/tests/test_evolution_evaluation_confidence_gate.py` — PECE confidence gate tests (D-087)
- `backend/tests/test_evolution_task_truth_confidence.py` — task/truth PECE readiness tests (D-088)
- `backend/tests/evolution_pece_helpers.py` — shared PECE test helpers (D-088)
- `backend/tests/test_provider_evaluator_confidence_evidence.py` — confidence evidence foundation tests (D-086)
- `frontend/src/components/EvaluationTrustEvidencePanel.tsx` — read-only evaluation trust evidence UI (D-086)
- `backend/tests/test_evolution_signal_integration_audit.py` — signal integration audit classifications, no-mutation proofs (D-083)
- `backend/tests/test_evolution_governance.py` — evolution governance review, stage sync, no-avatar proofs
- `backend/app/services/move_mastery_governance_service.py` — autonomous active→mastered promotion gate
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
- `frontend/src/components/LoadingState.tsx` — shared loading UI (pixel-loading class)
- `frontend/src/components/EmptyState.tsx` — shared empty UI wrapper → PixelEmptyState
- `frontend/src/components/ErrorState.tsx` — shared error UI with retry (pixel-error class)
- `frontend/src/components/pixel/` — PixelPanel, PixelButton, StatBar, TypeBadge, DialogBox, PixelEmptyState + pixel.css
- `frontend/src/components/hub/TrainerCard.tsx` — hub overlay trainer stats card (level/XP/stage)
- `frontend/src/components/hub/HubScene.tsx` — canvas world-map hub with door hit-testing and keyboard nav
- `frontend/src/app/page.tsx` — Home hub page (HubScene + TrainerCard + game menu)
- `frontend/tests/hub.spec.ts` — Playwright smoke for hub canvas and battle-console nav
- `frontend/tests/pixel-primitives.spec.ts` — Playwright smoke for pixel empty state hook
- `frontend/src/components/TaskHistoryList.tsx` — expandable task history list
- `frontend/src/lib/api.ts` — backend API client for dashboard pages
- `frontend/src/lib/routes.ts` — 16 dashboard route definitions
- `frontend/src/lib/hubRoutes.ts` — hub primary doors + hubMenuRoutes helper
- `frontend/src/components/PlaceholderPage.tsx` — generic page shell
- `frontend/src/components/EvolutionReadinessPanel.tsx` — read-only evolution readiness inspection UI
- `frontend/src/components/EvolutionSignalIntegrationPanel.tsx` — read-only evolution signal integration audit UI (D-083)
- `frontend/src/components/EvolutionGovernancePanel.tsx` — evolution governance decision and review UI
- `frontend/src/app/globals.css` — vanilla CSS theme variables

- `docs/cocoindex-code.md` — semantic search reference
- `docs/serena-tools.md` — symbol navigation reference
- `docs/mimir-tools.md` — Mimir memory reference
- `docs/project-continuity.md` — Mimir fallback continuity
- `backend/docs/NAVIGATION_SERVICES.md` — dev navigation start/stop/health (D-094R)
- `scripts/check_navigation_services.py` — navigation health probe (D-094R)
- `backend/app/services/avatar_evolution_service.py` — governed avatar genome mutation from EvolutionEvent
- `backend/app/services/avatar_image_regeneration_service.py` — avatar image/prompt from approved evolved genome
- `backend/tests/test_avatar_evolution_genome.py` — avatar evolution genome idempotency and no-image proofs
- `backend/tests/test_avatar_evolution_image.py` — evolution image prompt-only, provider, idempotency proofs

## Golden Eval execution (D-091)
- `backend/app/golden_eval/suites/` — immutable suite registry (`core-specialist` v1)
- `backend/app/services/golden_eval_execution_service.py` — governed execution, aggregation, PECE link
- `scripts/run_golden_eval.py` — CLI for same execution service as API
- `frontend/src/components/GoldenEvalRunsPanel.tsx` — operator inspection + governed trigger

## Domain badges (D-092)
- `backend/app/domain_badges/definitions.py` — immutable badge definition registry + SQLite seed
- `backend/app/services/evolution_domain_badge_evidence_service.py` — read-only badge provenance projection
## Golden eval remediation (D-093 / D-096)
- `backend/app/remediation/` — policy, overlap, wave taxonomy registry
- `backend/app/services/golden_eval_competency_gap_service.py` — gap derive/resolve
- `backend/app/services/golden_eval_remediation_task_service.py` — taxonomy task generation
- `backend/app/services/golden_eval_remediation_campaign_service.py` — campaign orchestrator (D-093 + adaptive waves)
- `backend/app/services/remediation_behavior_metrics_service.py` — raw-output formatting/factual metrics (D-096)
- `backend/app/services/main_agent_prompt_contract_audit_service.py` — read-only prompt contract audit (D-096)
- `backend/app/schemas/golden_eval_remediation.py` — API models
- `scripts/run_golden_eval_remediation.py` — CLI for live campaigns (`--policy adaptive-remediation-v1`)
- `scripts/export_d096_prompt_provider_diagnosis.py` — D-095 probe diagnosis export
- `backend/tests/test_adaptive_golden_eval_remediation.py` — D-096 acceptance proofs
- `backend/tests/test_golden_eval_remediation.py` — D-093 acceptance proofs

## RouterBot capability selection (D-097)
- `backend/app/services/routerbot_capability_comparison_service.py` — shadow comparison orchestrator
- `backend/app/services/routerbot_runtime_service.py` — external RouterBot OpenAI client
- `backend/app/services/routerbot_circuit_service.py` — bounded health circuit
- `backend/app/services/lm_studio_failsafe_service.py` — final local fail-safe
- `backend/app/remediation/routerbot_comparison_suite.py` — 16-task comparison suite
- `backend/app/remediation/routerbot_selection_policy.py` — routerbot-frontier-selection-v1
- `backend/app/schemas/routerbot_capability_comparison.py` — API models
- `scripts/run_routerbot_capability_comparison.py` — CLI entrypoint
- `backend/tests/test_routerbot_capability_comparison.py` — D-097 acceptance proofs
- `frontend/tests/battle-console.spec.ts` — agent-summary RouterBot panel Playwright coverage
- `frontend/tests/routerbot-capability-selection.spec.ts` — dedicated RouterBot spec entrypoint
- `frontend/src/components/RouterBotCapabilitySelectionPanel.tsx` — governance UI panel
- `scripts/d097v_live_closure_preflight.py` — D-097V backup/preflight/manifest CLI

## Contract enforcement (D-098)
- `backend/app/services/main_agent_response_envelope.py` — MainAgentResponseEnvelope@1 validate/fingerprint
- `backend/app/services/main_agent_response_contract_service.py` — compile_provider_native_envelope_schema
- `backend/app/services/provider_contract_capability_fixtures.py` — adversarial capability fixtures
- `backend/app/services/provider_contract_capability_service.py` — RouterBot capability probe + persist
- `backend/app/services/main_agent_contract_enforcement_service.py` — deterministic enforcement mode selection
- `backend/app/services/main_agent_response_projection_service.py` — envelope → task answer projection
- `backend/app/services/contract_validation_outcomes.py` — validation failure semantics
- `backend/app/services/contract_enforcement_comparison_service.py` — paired shadow comparison orchestrator
- `backend/app/remediation/contract_enforcement_comparison_suite.py` — 12-task comparison suite
- `backend/app/remediation/contract_enforcement_selection_policy.py` — contract-enforcement-selection-v1
- `backend/app/schemas/contract_enforcement.py` — API models
- `scripts/run_contract_enforcement_comparison.py` — CLI entrypoint
- `backend/tests/test_contract_enforcement.py` — D-098 acceptance proofs (47)

## Failure lessons (D-095)
- `backend/app/services/failure_lesson_service.py` — trusted failure → idempotent lesson/evidence persistence
- `backend/app/services/failure_lesson_generalization_service.py` — approved failure-code → instruction mapping
- `backend/app/services/failure_lesson_mapper_service.py` — deterministic failure-code inference
- `backend/app/services/failure_lesson_safety_service.py` — anti-leakage gate
- `backend/app/services/failure_lesson_retrieval_service.py` — bounded retrieval + provenance events
- `backend/app/services/main_agent_context_service.py` — LEARNED CONSTRAINTS compiler
- `scripts/backfill_failure_lessons.py` — historical trusted-failure backfill
- `frontend/src/components/LearnedConstraintsPanel.tsx` — read-only Agent Summary panel
- `backend/tests/test_failure_lessons.py` — pipeline acceptance proofs

## D-098 Contract Enforcement UI
- `frontend/src/components/ContractEnforcementPanel.tsx` — Provider Lab contract enforcement read-only panel
- `frontend/tests/contract-enforcement.spec.ts` — Playwright proofs for Contract Enforcement panel

## D-099 Exact Transport Adaptation
- `backend/app/services/main_agent_transport_adapter_service.py` — exact-transport-adapter-v1 wrap bare payloads
- `backend/app/services/transport_adaptation_comparison_service.py` — three-arm prompt/native/adapted comparison
- `backend/app/remediation/transport_adaptation_comparison_suite.py` — 12-task transport suite
- `backend/app/remediation/transport_adaptation_selection_policy.py` — exact-transport-adapter-selection-v1
- `backend/app/schemas/transport_adaptation.py` — API models
- `scripts/run_transport_adaptation_comparison.py` — CLI entrypoint
- `scripts/d099v_transport_acceptance_closure.py` — D-099V evidence reconstruction + invariant audit
- `scripts/build_d099_d098_classification.py` — D-098 raw response class reconstruction
- `backend/tests/test_transport_adapter.py` — D-099 acceptance proofs
- `frontend/src/components/TransportAdaptationPanel.tsx` — Provider Lab transport adaptation panel
- `frontend/tests/transport-adaptation.spec.ts` — Playwright proofs

## D-100 Semantic Task Framing
- `backend/app/services/main_agent_semantic_framing_service.py` — versioned framing profiles + conflict detection
- `backend/app/services/main_agent_semantic_framing_audit_service.py` — read-only framing audit JSON
- `backend/app/services/semantic_task_performance_service.py` — semantic/formatting/factual metrics
- `backend/app/remediation/semantic_framing_comparison_suite.py` — 18-task semantic-framing-comparison@1
- `backend/app/remediation/semantic_framing_selection_policy.py` — semantic-framing-selection-v1
- `backend/app/schemas/semantic_framing.py` — API models
- `backend/app/services/semantic_framing_comparison_service.py` — three-arm framing comparison orchestrator
- `scripts/run_semantic_framing_comparison.py` — D-100 CLI with preflight/invariants
- `scripts/d100v_semantic_framing_acceptance_closure.py` — D-100V model provenance reconstruction + flake audit
## Semantic answer representation (D-101)
- `backend/app/services/semantic_answer_representation_comparison_service.py` — two-arm SAR shadow comparison orchestrator
- `backend/app/schemas/semantic_answer_representation.py` — SAR comparison API models + schema response
- `backend/app/remediation/semantic_answer_representation_comparison_suite.py` — 20-task SAR comparison suite
- `backend/app/remediation/semantic_answer_representation_selection_policy.py` — SAR selection policy v1
- `scripts/run_semantic_answer_representation_comparison.py` — D-101 CLI with preflight/invariants
- `backend/tests/test_semantic_answer_representation.py` — D-101AD 54-proof acceptance tests
- `frontend/src/components/SemanticAnswerRepresentationPanel.tsx` — read-only Provider Lab SAR panel
- `frontend/tests/semantic-answer-representation.spec.ts` — D-101AE Playwright UI proofs
- `backend/tests/test_semantic_framing.py` — D-100AB 50 acceptance proofs — read-only semantic framing evidence panel
- `frontend/tests/semantic-framing.spec.ts` — D-100AC Playwright UI proofs
- `scripts/export_d100_d099_semantic_baseline.py` — D-099 adapted-arm baseline export

## D-101 Typed Semantic Answer Representation
- `backend/app/services/semantic_task_packet_service.py` — SemanticTaskPacket@1 deterministic packets
- `backend/app/services/semantic_answer_representation.py` — SemanticAnswerRepresentation@1 schema
- `backend/app/services/semantic_answer_validation_service.py` — representation validation (no CoT)
- `backend/app/services/semantic_answer_renderer_service.py` — deterministic non-mutating renderer
- `backend/app/services/semantic_answer_representation_comparison_service.py` — two-arm orchestrator
- `backend/app/remediation/semantic_answer_representation_comparison_suite.py` — 20-task suite
- `backend/app/remediation/semantic_answer_representation_selection_policy.py` — selection-v1 policy
- `backend/app/schemas/semantic_answer_representation.py` — API models
- `scripts/run_semantic_answer_representation_comparison.py` — live CLI
- `backend/tests/test_semantic_answer_representation.py` — D-101AD proofs
- `frontend/src/components/SemanticAnswerRepresentationPanel.tsx` — Provider Lab panel
- `frontend/tests/semantic-answer-representation.spec.ts` — Playwright proofs
- `.architect/d101v_typed_execution_reconstruction.json` — D-101V typed-arm delivery reconstruction
- `semantic_answer_representation_comparison_corrections` — append-only D-101V decision/metric provenance

## Semantic micro-operations (D-102)
- `backend/app/services/semantic_micro_operation_service.py` — two-arm SMO staged comparison orchestrator
- `backend/app/services/semantic_micro_operations.py` — EvidenceSelection/Answerability/Payload contracts
- `backend/app/schemas/semantic_micro_operations.py` — SMO comparison API models + contracts response
- `backend/app/remediation/semantic_micro_operation_comparison_suite.py` — 24-task SMO comparison suite
- `backend/app/remediation/semantic_micro_operation_selection_policy.py` — SMO selection policy v1
- `scripts/run_semantic_micro_operation_comparison.py` — D-102 CLI with preflight/invariants
- `backend/tests/test_semantic_micro_operations.py` — D-102AG 54-proof acceptance tests
- `frontend/src/components/SemanticMicroOperationsPanel.tsx` — read-only Provider Lab SMO panel
- `frontend/tests/semantic-micro-operations.spec.ts` — D-102AH Playwright UI proofs

## Answerability-generation isolation (D-103)
- `backend/app/services/semantic_task_oracle_service.py` — SemanticTaskOracle@1 fixture validation + fingerprints
- `backend/app/services/semantic_answer_oracle_scorer.py` — deterministic post-generation oracle scorer
- `backend/app/services/answerability_generation_comparison_service.py` — three-arm AGI comparison orchestrator
- `backend/app/schemas/answerability_generation.py` — D-103 comparison API models
- `backend/app/remediation/answerability_generation_comparison_suite.py` — 24-task AGI suite with oracle fixtures
- `backend/app/remediation/answerability_generation_selection_policy.py` — AGI selection policy v1
- `frontend/tests/answerability-generation.spec.ts` — D-103AD Playwright UI proofs
- `frontend/src/components/AnswerabilityGenerationPanel.tsx` — D-103Y read-only AGI panel
- `backend/tests/test_answerability_generation.py` — D-103AC backend acceptance proofs

## Evaluator calibration (D-104)
- `backend/app/evaluator_calibration/` — frozen corpus, scoring, prompts, policy, denominator
- `backend/app/services/evaluator_calibration_service.py` — replay orchestrator + authorization
- `backend/app/services/evaluator_role_audit_service.py` — Task Evaluator / Truth Auditor role audit
- `backend/app/services/evaluator_oracle_validation_service.py` — deterministic oracle fixture validation
- `scripts/run_evaluator_calibration.py` — CLI diagnostic/confirmation + artifacts
- `frontend/src/components/EvaluatorCalibrationPanel.tsx` — Provider Lab read-only panel
- `backend/tests/test_evaluator_calibration.py` — D-104AC acceptance proofs
- `backend/app/evaluator_candidate/` — holdout@2, discovery, screening/selection policy, ranking
- `backend/app/schemas/evaluator_candidate_selection.py` — D-105 API request/response pydantic models
- `backend/app/services/evaluator_candidate_selection_service.py` — D-105 candidate screen/holdout orchestrator
- `frontend/src/components/EvaluatorCandidateSelectionPanel.tsx` — D-105 read-only Provider Lab panel
- `frontend/src/components/AuthorizedEvaluationReplayPanel.tsx` — D-106 read-only evaluation replay panel
- `frontend/src/components/EvaluatorTransferAuditPanel.tsx` — D-107 read-only transfer validity audit panel
- `frontend/tests/evaluator-candidate-selection.spec.ts` — D-105AE Playwright UI proofs
- `backend/tests/test_evaluator_candidate_selection.py` — D-105AD injectable acceptance proofs
- `scripts/run_evaluator_candidate_comparison.py` — D-105 CLI: discover, freeze manifests, screening/holdout runs
- `backend/app/services/authorized_evaluation_replay_service.py` — D-106 authorized D-103 evaluation replay orchestrator
- `backend/app/schemas/authorized_evaluation_replay.py` — D-106 replay API pydantic models
- `backend/tests/test_authorized_evaluation_replay.py` — D-106 authorization/replay acceptance proofs
- `scripts/run_authorized_d103_evaluation_replay.py` — D-106 CLI live replay + preflight artifacts
- `frontend/tests/authorized-evaluation-replay.spec.ts` — D-106Y Playwright UI proofs
- `frontend/tests/evaluator-transfer-audit.spec.ts` — D-107 Playwright transfer audit UI proofs

## Evaluator transfer audit (D-107)
- `backend/app/services/evaluator_transfer_audit_service.py` — holdout/transfer falsification audit orchestrator
- `backend/app/evaluator_transfer/` — taxonomy, parity, distribution, classifiers, PECE fixtures
- `backend/app/schemas/evaluator_transfer_audit.py` — D-107 API pydantic models
- `backend/tests/test_evaluator_transfer_audit.py` — D-107 acceptance proofs
- `scripts/run_evaluator_transfer_audit.py` — offline transfer audit CLI (no provider calls)

## Evaluator transfer retest (D-108)
- `backend/app/services/evaluator_transfer_retest_service.py` — challenge/holdout retest orchestrator + auth
- `backend/app/evaluator_transfer/trace_integrity.py` — fail-closed invocation trace contract
- `backend/app/evaluator_transfer/field_mapping.py` — TE/TA schema field maps + fixtures
- `backend/app/evaluator_transfer/challenge_corpus.py` — frozen evaluator-transfer-challenge@1
- `backend/app/evaluator_transfer/holdout_corpus.py` — frozen evaluator-transfer-holdout@1
- `backend/app/evaluator_transfer/retest_fixtures.py` — fresh PECE fixture proofs
- `backend/app/evaluator_transfer/retest_metrics.py` — role metrics + terminal decisions
- `scripts/run_evaluator_transfer_retest.py` — live retest CLI
- `frontend/src/components/EvaluatorTransferRetestPanel.tsx` — Provider Lab retest panel
- `backend/tests/test_evaluator_transfer_retest.py` — D-108 acceptance proofs

## Task evaluator reselection (D-109)
- `backend/app/task_evaluator_reselection/screen_corpus.py` — frozen task-evaluator-candidate-screen@1
- `backend/app/task_evaluator_reselection/policy.py` — screen/challenge/holdout qualify + terminal decisions
- `backend/app/task_evaluator_reselection/discovery.py` — RouterBot TE candidate discovery with D-109E eligibility
- `backend/app/services/task_evaluator_reselection_service.py` — screen→challenge→pair holdout orchestrator
- `backend/app/schemas/task_evaluator_reselection.py` — D-109 API pydantic models + PairHoldoutDetail
- `backend/app/api/agent.py` — task-evaluator-reselections + screen + pair-holdout routes
- `scripts/run_task_evaluator_reselection.py` — live reselection CLI
- `frontend/src/components/TaskEvaluatorReselectionPanel.tsx` — read-only Provider Lab panel
- `frontend/tests/task-evaluator-reselection.spec.ts` — Playwright panel proofs
- `backend/tests/test_task_evaluator_reselection.py` — D-109 acceptance proofs (13 tests)

## Hybrid task evaluator (D-110)
- `backend/app/hybrid_task_evaluator/*` — contract, gate, semantic, aggregation, fixtures, candidates, policy
- `backend/app/services/hybrid_task_evaluator_service.py` — gate→screen→challenge→auth→holdout orchestrator
- `backend/app/schemas/hybrid_task_evaluator.py` — D-110 API pydantic models + detail mappers
- `backend/app/api/agent.py` — hybrid-task-evaluator-selections + runs + pair-holdout routes
- `scripts/run_hybrid_task_evaluator_selection.py` — live hybrid selection CLI

## Task obligation adjudication (D-111)
- `backend/app/task_obligation_adjudication/*` — compiler, atomic judgment, aggregation, policy, fixtures
- `backend/app/services/task_obligation_adjudication_service.py` — atomic obligation screen/challenge/holdout orchestrator
- `frontend/src/components/HybridTaskEvaluatorPanel.tsx` — read-only Provider Lab panel
- `frontend/tests/hybrid-task-evaluator.spec.ts` — Playwright panel proofs
- `backend/tests/test_hybrid_task_evaluator.py` — D-110 acceptance proofs (26 tests)

## Task verification (D-112)
- `backend/app/task_verification/` — plan compiler, adapters, evidence bundle, aggregation, benchmark, audit
- `backend/app/task_verification/plan_compiler.py` — compile_task_verification_plan from task-authoritative inputs
- `backend/app/task_verification/adapters/` — response_contract, artifact, file_diff, test, api, db, static, grounding
- `backend/app/task_verification/aggregation.py` — aggregate_verification fail-closed terminal states
- `backend/app/task_verification/benchmark.py` — 26-fixture benchmark suite

## Task outcome shadow governance (D-113)
- `backend/app/task_outcome_shadow_governance/` — shadow verification concordance, cohort, metrics, policy (pure logic)
- `backend/app/task_outcome_shadow_governance/concordance.py` — legacy vs verification concordance classification
- `backend/app/task_outcome_shadow_governance/cohort.py` — deterministic cohort selection
- `backend/app/task_outcome_shadow_governance/policy.py` — terminal shadow governance decisions

## Verification governance readiness (D-114)
- `backend/app/verification_governance_readiness/` — profiles, assignment, cohort, metrics, policy
- `backend/app/services/verification_governance_readiness_service.py` — append-only readiness audit
- `scripts/run_verification_governance_readiness.py` — live CLI readiness audit
- `frontend/src/components/VerificationGovernanceReadinessPanel.tsx` — read-only Provider Lab panel

## Exact response authority trial (D-115)
- `backend/app/exact_response_authority_trial/` — contract, cohort, eligibility, evaluator, policy
- `backend/app/services/exact_response_authority_trial_service.py` — isolated trial orchestrator
- `scripts/run_exact_response_authority_trial.py` — live CLI for bounded authority trial
- `frontend/src/components/ExactResponseAuthorityTrialPanel.tsx` — read-only Provider Lab panel

## Exact response authority canary (D-116)
- `backend/app/exact_response_authority_canary/` — ordinary-pipeline canary cohort/policy/kill-switch
- `backend/app/services/exact_response_authority_canary_service.py` — canary orchestrator
- `scripts/run_exact_response_authority_canary.py` — live canary CLI

## Exact response limited production (D-117 / D-117C)
- `backend/app/exact_response_limited_production/` — eligibility, policy, kill-switch, consequence hold
- `backend/app/exact_response_limited_production/sample.py` — sample classification + ledger row builder
- `backend/app/exact_response_limited_production/policy.py` — natural-only thresholds; stub/ineligible probe counts
- `backend/app/services/exact_response_limited_production_service.py` — limited production orchestrator; sample ledger; natural-production thresholds
- `scripts/run_exact_response_limited_production.py` — live activation CLI
- Live deployment: `erpd-d048060bd00daaadff54ebd3` (do not recreate)
- `frontend/src/components/ExactResponseProductionAuthorityPanel.tsx` — Provider Lab panel
## Production release (D-118)
- `backend/app/production_release/` — release contract models + readiness service
- `backend/app/api/production_release.py` — /api/agent/production-release-* routes
- `backend/app/services/backup_restore_service.py` — user backup/restore with checksums
- `backend/app/api/backup.py` — /api/backup routes
- `.agent/AGENTMON_V1_RELEASE_CONTRACT.md` — frozen v1 release contract (local)
- `scripts/export_d118_master_brief_coverage.py` — coverage export to .architect
- `scripts/run_backup_restore_release_drill.py` — backup/restore drill
- `frontend/src/app/production-readiness/page.tsx` — Production Readiness UI
- `frontend/src/app/backup-restore/page.tsx` — Backup/Restore UI
- `docs/superpowers/plans/2026-07-19-d118-production-release-convergence.md` — D-118 execution plan

## Production release (D-118)
- `backend/app/production_release/` — release contract, readiness, blockers
- `backend/app/high_risk/` — HighRiskTaskClassification + governance decisions
- `backend/app/api/permissions.py` — effective permissions + audit
- `backend/app/api/diagnostics.py` — redacted diagnostic bundle
- `frontend/src/app/onboarding/page.tsx` — Origin Sequence UI with resume
- `scripts/build_release_artifacts.py` — Windows/Linux RC artifact builder
- `scripts/run_agentmon_release_soak.py` — release soak harness

## Production release evidence (D-118W3)
- `backend/app/production_release/evidence.py` — frozen evidence models + deterministic promotion
- `scripts/generate_d118w3_requirement_evidence_map.py` — 38-requirement evidence class map
- `scripts/promote_release_evidence.py` — promote from sealed manifest
- `scripts/run_origin_release_acceptance.py` — onboarding variant harness
- `scripts/run_first_battle_acceptance_matrix.py` — first-battle matrix harness
- `scripts/compare_release_artifact_builds.py` — dual-build reproducibility compare
- `.architect/d118w3_*` — local W3 evidence artifacts (not committed)

## D-118W4 release gates
- `scripts/run_first_battle_acceptance_matrix.py` — 10-case first-battle acceptance harness
- `scripts/run_migration_matrix.py` — SQLite/Kuzu migration matrix harness
- `scripts/run_accessibility_gate.py` — accessibility gate wrapper (frontend Playwright probe)
- `frontend/a11y_gate_probe.mjs` — landmark/keyboard a11y probe
- `scripts/run_linux_clean_journey.py` — full Linux clean-machine artifact journey
- `backend/app/db/sqlite.py` — schema_epoch unsupported-schema gate

## D-118W6 external qualification
- `.architect/d118w6_terminal_decision.json` — W6 terminal RC decision
- `.architect/d118w6_windows_clean_install.json` — Windows gate evidence (blocked)
- `.architect/d118w5_soak_evidence/` — 8h soak at 871de64 (shared with W5 restart)
- `dist/release/final-build-1/` — authoritative Windows/Linux artifacts @ 871de64
- `dist/release/final-build-2/` — reproducibility pair @ 871de64

## D-118W7 external operator certification
- `.architect/d118w7_terminal_decision.json` — W7 terminal RC decision
- `.architect/d118w7_sbom/` — sealed-artifact SBOM generation report
- `.architect/d118w7_windows_clean_install/` — Windows gate evidence (blocked)
- `.architect/d118w7_human_acceptance/` — non-builder acceptance (not run)
- `.architect/d118w7_independent_audit/` — independent audit (not run)
- `dist/release/final-build-1/sbom.cdx.json` — CycloneDX SBOM @ 871de64
- `dist/release/final-build-2/sbom.cdx.json` — CycloneDX SBOM repro pair

## Design specs
- `docs/superpowers/specs/2026-07-19-pixel-world-dashboard-design.md` — Pixel World dashboard redesign (hub+battle canvas)
- `docs/superpowers/plans/2026-07-19-pixel-world-dashboard.md` — Pixel World dashboard implementation plan (10 tasks)
