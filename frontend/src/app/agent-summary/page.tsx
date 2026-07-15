"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import {
  type AgentSummaryResponse,
  type AvatarEvolutionGenomeReviewResponse,
  type AvatarEvolutionImageReviewResponse,
  type EvolutionReadinessResponse,
  type EvolutionReviewResponse,
  type LivingStateResponse,
  type BrainHealthResponse,
  type BrainRepairExecutionResponse,
  type BrainRepairProposalsResponse,
  type BrainDedupeExecutionResponse,
  type BrainDedupeProposalsResponse,
  type DedupeLinkInfluenceReadinessResponse,
  type SkillArchiveProposalsResponse,
  type SkillArchiveOutcomeReviewsResponse,
  type EvolutionSignalIntegrationAuditResponse,
  type ProviderEvaluatorConfidenceEvidenceResponse,
  fetchProviderEvaluatorConfidenceEvidence,
  type GoldenEvalRunListResponse,
  fetchGoldenEvalRuns,
  type GoldenEvalRemediationCampaignListResponse,
  fetchGoldenEvalRemediationCampaigns,
  type RouterBotCapabilityComparisonListResponse,
  fetchRouterBotCapabilityComparisons,
  type FailureLessonListResponse,
  fetchFailureLessons,
  type NeighborhoodNode,
  fetchAgentSummary,
  fetchBrainHealth,
  fetchBrainRepairProposals,
  fetchBrainDedupeProposals,
  fetchDedupeLinkInfluenceReadiness,
  fetchSkillArchiveProposals,
  fetchSkillArchiveOutcomeReviews,
  executeSkillArchiveProposal,
  executeBrainDedupeProposal,
  executeBrainRepairProposal,
  fetchEvolutionReadiness,
  fetchEvolutionSignalIntegrationAudit,
  fetchLivingState,
  runAvatarEvolutionGenomeReview,
  runAvatarEvolutionImageReview,
  runEvolutionReview,
} from "@/lib/api";

import AvatarEvolutionGenomePanel from "@/components/AvatarEvolutionGenomePanel";
import AvatarEvolutionImagePanel from "@/components/AvatarEvolutionImagePanel";
import EvolutionReadinessPanel from "@/components/EvolutionReadinessPanel";
import EvolutionGovernancePanel from "@/components/EvolutionGovernancePanel";
import LivingStatePanel from "@/components/LivingStatePanel";
import BrainHealthPanel from "@/components/BrainHealthPanel";
import BrainRepairProposalsPanel from "@/components/BrainRepairProposalsPanel";
import BrainDedupeProposalsPanel from "@/components/BrainDedupeProposalsPanel";
import DedupeLinkReadinessPanel from "@/components/DedupeLinkReadinessPanel";
import SkillArchiveProposalsPanel from "@/components/SkillArchiveProposalsPanel";
import ArchiveOutcomeReviewPanel from "@/components/ArchiveOutcomeReviewPanel";
import EvolutionSignalIntegrationPanel from "@/components/EvolutionSignalIntegrationPanel";
import EvaluationTrustEvidencePanel from "@/components/EvaluationTrustEvidencePanel";
import GoldenEvalRunsPanel from "@/components/GoldenEvalRunsPanel";
import GoldenEvalRemediationPanel from "@/components/GoldenEvalRemediationPanel";
import RouterBotCapabilitySelectionPanel from "@/components/RouterBotCapabilitySelectionPanel";
import LearnedConstraintsPanel from "@/components/LearnedConstraintsPanel";

import "./summary.css";

const LABEL_COLORS: Record<string, string> = {
  Agent: "#38bdf8",
  Task: "#a78bfa",
  AvatarGenome: "#f472b6",
  KnowledgeClaim: "#4ade80",
  Source: "#fbbf24",
  Unknown: "#fb923c",
  ResearchResult: "#2dd4bf",
  XPEvent: "#f87171",
};

function labelColor(label: string): string {
  return LABEL_COLORS[label] ?? "#94a3b8";
}

function MiniNeighborhoodGraph({
  agentId,
  agentName,
  nodes,
}: {
  agentId: string;
  agentName: string;
  nodes: NeighborhoodNode[];
}) {
  const layout = useMemo(() => {
    const width = 320;
    const height = 240;
    const cx = width / 2;
    const cy = height / 2;
    const radius = Math.min(width, height) * 0.36;
    const center = { id: agentId, x: cx, y: cy, label: "Agent", display_name: agentName };

    const neighbors = nodes.map((node, index) => {
      const angle = (2 * Math.PI * index) / Math.max(nodes.length, 1) - Math.PI / 2;
      return {
        ...node,
        x: cx + radius * Math.cos(angle),
        y: cy + radius * Math.sin(angle),
      };
    });

    return { width, height, center, neighbors };
  }, [agentId, agentName, nodes]);

  return (
    <svg
      className="summary-neighborhood-svg"
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      role="img"
      aria-label={`Agent neighborhood graph with ${nodes.length} neighbors`}
    >
      <defs>
        <filter id="summary-glow" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="1.5" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {layout.neighbors.map((node) => (
        <line
          key={`edge-${node.id}`}
          className="summary-graph-edge"
          x1={layout.center.x}
          y1={layout.center.y}
          x2={node.x}
          y2={node.y}
        />
      ))}

      <g className="summary-graph-node summary-graph-node--center" filter="url(#summary-glow)">
        <circle cx={layout.center.x} cy={layout.center.y} r={18} fill={labelColor("Agent")} />
        <text x={layout.center.x} y={layout.center.y + 32} textAnchor="middle" className="summary-graph-label">
          {agentName}
        </text>
      </g>

      {layout.neighbors.map((node) => (
        <g key={node.id} className="summary-graph-node">
          <circle cx={node.x} cy={node.y} r={14} fill={labelColor(node.label)} />
          <text x={node.x} y={node.y + 24} textAnchor="middle" className="summary-graph-label">
            {node.label}
          </text>
          <title>{node.display_name}</title>
        </g>
      ))}
    </svg>
  );
}

function formatTraitKey(key: string): string {
  return key.replace(/_/g, " ");
}

export default function AgentSummaryPage() {
  const [data, setData] = useState<AgentSummaryResponse | null>(null);
  const [readiness, setReadiness] = useState<EvolutionReadinessResponse | null>(null);
  const [livingState, setLivingState] = useState<LivingStateResponse | null>(null);
  const [brainHealth, setBrainHealth] = useState<BrainHealthResponse | null>(null);
  const [brainRepairProposals, setBrainRepairProposals] =
    useState<BrainRepairProposalsResponse | null>(null);
  const [brainDedupeProposals, setBrainDedupeProposals] =
    useState<BrainDedupeProposalsResponse | null>(null);
  const [dedupeLinkReadiness, setDedupeLinkReadiness] =
    useState<DedupeLinkInfluenceReadinessResponse | null>(null);
  const [skillArchiveProposals, setSkillArchiveProposals] =
    useState<SkillArchiveProposalsResponse | null>(null);
  const [archiveOutcomeReviews, setArchiveOutcomeReviews] =
    useState<SkillArchiveOutcomeReviewsResponse | null>(null);
  const [signalIntegrationAudit, setSignalIntegrationAudit] =
    useState<EvolutionSignalIntegrationAuditResponse | null>(null);
  const [evaluationTrustEvidence, setEvaluationTrustEvidence] =
    useState<ProviderEvaluatorConfidenceEvidenceResponse | null>(null);
  const [goldenEvalRuns, setGoldenEvalRuns] = useState<GoldenEvalRunListResponse | null>(null);
  const [goldenEvalRemediation, setGoldenEvalRemediation] =
    useState<GoldenEvalRemediationCampaignListResponse | null>(null);
  const [routerBotComparisons, setRouterBotComparisons] =
    useState<RouterBotCapabilityComparisonListResponse | null>(null);
  const [failureLessons, setFailureLessons] = useState<FailureLessonListResponse | null>(null);
  const [evolutionReview, setEvolutionReview] = useState<EvolutionReviewResponse | null>(null);
  const [avatarGenomeReview, setAvatarGenomeReview] =
    useState<AvatarEvolutionGenomeReviewResponse | null>(null);
  const [avatarImageReview, setAvatarImageReview] =
    useState<AvatarEvolutionImageReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [readinessLoading, setReadinessLoading] = useState(true);
  const [livingStateLoading, setLivingStateLoading] = useState(true);
  const [brainHealthLoading, setBrainHealthLoading] = useState(true);
  const [brainRepairProposalsLoading, setBrainRepairProposalsLoading] = useState(true);
  const [brainDedupeProposalsLoading, setBrainDedupeProposalsLoading] = useState(true);
  const [dedupeLinkReadinessLoading, setDedupeLinkReadinessLoading] = useState(true);
  const [dedupeLinkReadinessError, setDedupeLinkReadinessError] = useState<string | null>(null);
  const [skillArchiveProposalsLoading, setSkillArchiveProposalsLoading] = useState(true);
  const [skillArchiveProposalsError, setSkillArchiveProposalsError] = useState<string | null>(null);
  const [archiveOutcomeReviewsLoading, setArchiveOutcomeReviewsLoading] = useState(true);
  const [archiveOutcomeReviewsError, setArchiveOutcomeReviewsError] = useState<string | null>(null);
  const [signalIntegrationAuditLoading, setSignalIntegrationAuditLoading] = useState(true);
  const [signalIntegrationAuditError, setSignalIntegrationAuditError] = useState<string | null>(null);
  const [evaluationTrustEvidenceLoading, setEvaluationTrustEvidenceLoading] = useState(true);
  const [evaluationTrustEvidenceError, setEvaluationTrustEvidenceError] = useState<string | null>(
    null,
  );
  const [goldenEvalRunsLoading, setGoldenEvalRunsLoading] = useState(true);
  const [goldenEvalRunsError, setGoldenEvalRunsError] = useState<string | null>(null);
  const [goldenEvalRemediationLoading, setGoldenEvalRemediationLoading] = useState(true);
  const [goldenEvalRemediationError, setGoldenEvalRemediationError] = useState<string | null>(
    null,
  );
  const [routerBotComparisonsLoading, setRouterBotComparisonsLoading] = useState(true);
  const [routerBotComparisonsError, setRouterBotComparisonsError] = useState<string | null>(null);
  const [failureLessonsLoading, setFailureLessonsLoading] = useState(true);
  const [failureLessonsError, setFailureLessonsError] = useState<string | null>(null);
  const [brainDedupeExecutingId, setBrainDedupeExecutingId] = useState<string | null>(null);
  const [brainDedupeLastExecution, setBrainDedupeLastExecution] =
    useState<BrainDedupeExecutionResponse | null>(null);
  const [brainRepairExecutingId, setBrainRepairExecutingId] = useState<string | null>(null);
  const [brainRepairLastExecution, setBrainRepairLastExecution] =
    useState<BrainRepairExecutionResponse | null>(null);
  const [evolutionReviewing, setEvolutionReviewing] = useState(false);
  const [avatarGenomeReviewing, setAvatarGenomeReviewing] = useState(false);
  const [avatarImageReviewing, setAvatarImageReviewing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [livingStateError, setLivingStateError] = useState<string | null>(null);
  const [brainHealthError, setBrainHealthError] = useState<string | null>(null);
  const [brainRepairProposalsError, setBrainRepairProposalsError] = useState<string | null>(null);
  const [brainDedupeProposalsError, setBrainDedupeProposalsError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setReadinessLoading(true);
    setLivingStateLoading(true);
    setBrainHealthLoading(true);
    setBrainRepairProposalsLoading(true);
    setBrainDedupeProposalsLoading(true);
    setDedupeLinkReadinessLoading(true);
    setSkillArchiveProposalsLoading(true);
    setArchiveOutcomeReviewsLoading(true);
    setSignalIntegrationAuditLoading(true);
    setEvaluationTrustEvidenceLoading(true);
    setGoldenEvalRunsLoading(true);
    setError(null);
    setReadinessError(null);
    setLivingStateError(null);
    setBrainHealthError(null);
    setBrainRepairProposalsError(null);
    setBrainDedupeProposalsError(null);
    setDedupeLinkReadinessError(null);
    setSkillArchiveProposalsError(null);
    setArchiveOutcomeReviewsError(null);
    setSignalIntegrationAuditError(null);
    setEvaluationTrustEvidenceError(null);
    setGoldenEvalRunsError(null);
    try {
      setData(await fetchAgentSummary());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent summary");
      setData(null);
    } finally {
      setLoading(false);
    }
    try {
      setReadiness(await fetchEvolutionReadiness());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to load evolution readiness",
      );
      setReadiness(null);
    } finally {
      setReadinessLoading(false);
    }
    try {
      setLivingState(await fetchLivingState());
    } catch (err) {
      setLivingStateError(
        err instanceof Error ? err.message : "Failed to load living state",
      );
      setLivingState(null);
    } finally {
      setLivingStateLoading(false);
    }
    try {
      setBrainHealth(await fetchBrainHealth());
    } catch (err) {
      setBrainHealthError(
        err instanceof Error ? err.message : "Failed to load Brain Health",
      );
      setBrainHealth(null);
    } finally {
      setBrainHealthLoading(false);
    }
    try {
      setBrainRepairProposals(await fetchBrainRepairProposals());
    } catch (err) {
      setBrainRepairProposalsError(
        err instanceof Error ? err.message : "Failed to load Brain Repair Proposals",
      );
      setBrainRepairProposals(null);
    } finally {
      setBrainRepairProposalsLoading(false);
    }
    try {
      setBrainDedupeProposals(await fetchBrainDedupeProposals());
    } catch (err) {
      setBrainDedupeProposalsError(
        err instanceof Error ? err.message : "Failed to load Brain Dedupe Proposals",
      );
      setBrainDedupeProposals(null);
    } finally {
      setBrainDedupeProposalsLoading(false);
    }
    try {
      setDedupeLinkReadiness(await fetchDedupeLinkInfluenceReadiness());
    } catch (err) {
      setDedupeLinkReadinessError(
        err instanceof Error ? err.message : "Failed to load Dedupe Link Readiness",
      );
      setDedupeLinkReadiness(null);
    } finally {
      setDedupeLinkReadinessLoading(false);
    }
    try {
      setSkillArchiveProposals(await fetchSkillArchiveProposals());
    } catch (err) {
      setSkillArchiveProposalsError(
        err instanceof Error ? err.message : "Failed to load Skill Archive Proposals",
      );
      setSkillArchiveProposals(null);
    } finally {
      setSkillArchiveProposalsLoading(false);
    }
    try {
      setArchiveOutcomeReviews(await fetchSkillArchiveOutcomeReviews());
    } catch (err) {
      setArchiveOutcomeReviewsError(
        err instanceof Error ? err.message : "Failed to load Archive Outcome Reviews",
      );
      setArchiveOutcomeReviews(null);
    } finally {
      setArchiveOutcomeReviewsLoading(false);
    }
    try {
      setSignalIntegrationAudit(await fetchEvolutionSignalIntegrationAudit());
    } catch (err) {
      setSignalIntegrationAuditError(
        err instanceof Error ? err.message : "Failed to load Evolution Signal Integration audit",
      );
      setSignalIntegrationAudit(null);
    } finally {
      setSignalIntegrationAuditLoading(false);
    }
    try {
      setEvaluationTrustEvidence(await fetchProviderEvaluatorConfidenceEvidence({ limit: 20 }));
    } catch (err) {
      setEvaluationTrustEvidenceError(
        err instanceof Error ? err.message : "Failed to load evaluation trust evidence",
      );
      setEvaluationTrustEvidence(null);
    } finally {
      setEvaluationTrustEvidenceLoading(false);
    }
    try {
      setGoldenEvalRuns(await fetchGoldenEvalRuns({ limit: 10 }));
    } catch (err) {
      setGoldenEvalRunsError(
        err instanceof Error ? err.message : "Failed to load Golden Eval runs",
      );
      setGoldenEvalRuns(null);
    } finally {
      setGoldenEvalRunsLoading(false);
    }
    try {
      setGoldenEvalRemediation(await fetchGoldenEvalRemediationCampaigns({ limit: 10 }));
    } catch (err) {
      setGoldenEvalRemediationError(
        err instanceof Error ? err.message : "Failed to load remediation campaigns",
      );
      setGoldenEvalRemediation(null);
    } finally {
      setGoldenEvalRemediationLoading(false);
    }
    try {
      setRouterBotComparisons(await fetchRouterBotCapabilityComparisons({ limit: 10 }));
    } catch (err) {
      setRouterBotComparisonsError(
        err instanceof Error ? err.message : "Failed to load RouterBot comparisons",
      );
      setRouterBotComparisons(null);
    } finally {
      setRouterBotComparisonsLoading(false);
    }
    try {
      setFailureLessons(await fetchFailureLessons({ limit: 20 }));
    } catch (err) {
      setFailureLessonsError(
        err instanceof Error ? err.message : "Failed to load learned constraints",
      );
      setFailureLessons(null);
    } finally {
      setFailureLessonsLoading(false);
    }
  }, []);

  const refreshGoldenEvalRuns = useCallback(async () => {
    setGoldenEvalRunsLoading(true);
    setGoldenEvalRunsError(null);
    try {
      setGoldenEvalRuns(await fetchGoldenEvalRuns({ limit: 10 }));
    } catch (err) {
      setGoldenEvalRunsError(
        err instanceof Error ? err.message : "Failed to load Golden Eval runs",
      );
      setGoldenEvalRuns(null);
    } finally {
      setGoldenEvalRunsLoading(false);
    }
  }, []);

  const refreshGoldenEvalRemediation = useCallback(async () => {
    setGoldenEvalRemediationLoading(true);
    setGoldenEvalRemediationError(null);
    try {
      setGoldenEvalRemediation(await fetchGoldenEvalRemediationCampaigns({ limit: 10 }));
    } catch (err) {
      setGoldenEvalRemediationError(
        err instanceof Error ? err.message : "Failed to load remediation campaigns",
      );
      setGoldenEvalRemediation(null);
    } finally {
      setGoldenEvalRemediationLoading(false);
    }
  }, []);

  const refreshRouterBotComparisons = useCallback(async () => {
    setRouterBotComparisonsLoading(true);
    setRouterBotComparisonsError(null);
    try {
      setRouterBotComparisons(await fetchRouterBotCapabilityComparisons({ limit: 10 }));
    } catch (err) {
      setRouterBotComparisonsError(
        err instanceof Error ? err.message : "Failed to load RouterBot comparisons",
      );
      setRouterBotComparisons(null);
    } finally {
      setRouterBotComparisonsLoading(false);
    }
  }, []);

  const refreshFailureLessons = useCallback(async () => {
    setFailureLessonsLoading(true);
    setFailureLessonsError(null);
    try {
      setFailureLessons(await fetchFailureLessons({ limit: 20 }));
    } catch (err) {
      setFailureLessonsError(
        err instanceof Error ? err.message : "Failed to load learned constraints",
      );
      setFailureLessons(null);
    } finally {
      setFailureLessonsLoading(false);
    }
  }, []);

  const remediationSourceRunId = useMemo(() => {
    const failed = goldenEvalRuns?.runs?.find(
      (run) => run.benchmark_passed === false || (run.case_counts?.failed ?? 0) > 0,
    );
    return failed?.run_id ?? goldenEvalRuns?.runs?.[0]?.run_id ?? null;
  }, [goldenEvalRuns]);

  const handleBrainDedupeLink = useCallback(async (proposalId: string) => {
    setBrainDedupeExecutingId(proposalId);
    try {
      const result = await executeBrainDedupeProposal(proposalId);
      setBrainDedupeLastExecution(result);
      setBrainDedupeProposals(await fetchBrainDedupeProposals());
    } catch (err) {
      setBrainDedupeProposalsError(
        err instanceof Error ? err.message : "Failed to execute Brain dedupe link",
      );
    } finally {
      setBrainDedupeExecutingId(null);
    }
  }, []);

  const handleBrainRepairSyncGap = useCallback(async (proposalId: string) => {
    setBrainRepairExecutingId(proposalId);
    try {
      const result = await executeBrainRepairProposal(proposalId);
      setBrainRepairLastExecution(result);
      setBrainRepairProposals(await fetchBrainRepairProposals());
      setBrainHealth(await fetchBrainHealth());
    } catch (err) {
      setBrainRepairProposalsError(
        err instanceof Error ? err.message : "Failed to execute Brain repair",
      );
    } finally {
      setBrainRepairExecutingId(null);
    }
  }, []);

  const handleSkillArchiveExecute = useCallback(async (proposalId: string) => {
    const result = await executeSkillArchiveProposal(proposalId);
    setSkillArchiveProposals(await fetchSkillArchiveProposals());
    setArchiveOutcomeReviews(await fetchSkillArchiveOutcomeReviews());
    return result;
  }, []);

  const handleEvolutionReview = useCallback(async () => {
    setEvolutionReviewing(true);
    try {
      const review = await runEvolutionReview();
      setEvolutionReview(review);
      if (review.evolved) {
        setData(await fetchAgentSummary());
      }
      setReadiness(await fetchEvolutionReadiness());
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to run evolution review",
      );
    } finally {
      setEvolutionReviewing(false);
    }
  }, []);

  const handleAvatarGenomeReview = useCallback(async () => {
    setAvatarGenomeReviewing(true);
    try {
      const review = await runAvatarEvolutionGenomeReview();
      setAvatarGenomeReview(review);
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to review avatar genome evolution",
      );
    } finally {
      setAvatarGenomeReviewing(false);
    }
  }, []);

  const handleAvatarImageReview = useCallback(async () => {
    setAvatarImageReviewing(true);
    try {
      const review = await runAvatarEvolutionImageReview();
      setAvatarImageReview(review);
    } catch (err) {
      setReadinessError(
        err instanceof Error ? err.message : "Failed to review avatar evolution image",
      );
    } finally {
      setAvatarImageReviewing(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const xpPct =
    data && data.agent.xp_to_next_level > 0
      ? Math.min(100, (data.agent.current_level_xp / data.agent.xp_to_next_level) * 100)
      : 0;

  const personalityTraits = data
    ? Object.entries(data.genome.personality).filter(
        ([key]) => !key.endsWith("_score") && key !== "starting_type",
      )
    : [];

  return (
    <section className="summary-page">
      <header className="summary-header">
        <h1>Agent Summary</h1>
        <p className="summary-lead">
          Profile, birth certificate, XP progress, and a static snapshot of immediate graph neighbors.
        </p>
      </header>

      {loading && <LoadingState message="Loading agent summary…" />}
      {!loading && error && (
        <ErrorState message={error} onRetry={() => void loadSummary()} />
      )}

      {!loading && !error && data && (
        <div className="summary-grid">
          <article className="summary-panel summary-living-state-panel">
            <LivingStatePanel
              state={livingState}
              loading={livingStateLoading}
              error={livingStateError}
            />
          </article>

          <article className="summary-panel summary-brain-health-panel">
            <BrainHealthPanel
              health={brainHealth}
              loading={brainHealthLoading}
              error={brainHealthError}
            />
          </article>

          <article className="summary-panel summary-brain-repair-panel">
            <BrainRepairProposalsPanel
              data={brainRepairProposals}
              loading={brainRepairProposalsLoading}
              error={brainRepairProposalsError}
              executingProposalId={brainRepairExecutingId}
              lastExecution={brainRepairLastExecution}
              onExecuteSyncGap={(proposalId) => void handleBrainRepairSyncGap(proposalId)}
            />
          </article>

          <article className="summary-panel summary-brain-dedupe-panel">
            <BrainDedupeProposalsPanel
              data={brainDedupeProposals}
              loading={brainDedupeProposalsLoading}
              error={brainDedupeProposalsError}
              executingProposalId={brainDedupeExecutingId}
              lastExecution={brainDedupeLastExecution}
              onExecuteLink={(proposalId) => void handleBrainDedupeLink(proposalId)}
            />
          </article>

          <article className="summary-panel summary-dedupe-readiness-panel">
            <DedupeLinkReadinessPanel
              data={dedupeLinkReadiness}
              loading={dedupeLinkReadinessLoading}
              error={dedupeLinkReadinessError}
            />
          </article>

          <article className="summary-panel summary-skill-archive-panel">
            <SkillArchiveProposalsPanel
              data={skillArchiveProposals}
              loading={skillArchiveProposalsLoading}
              error={skillArchiveProposalsError}
              onExecuteArchive={(proposalId) => handleSkillArchiveExecute(proposalId)}
            />
          </article>

          <article className="summary-panel summary-archive-outcome-panel">
            <ArchiveOutcomeReviewPanel
              data={archiveOutcomeReviews}
              loading={archiveOutcomeReviewsLoading}
              error={archiveOutcomeReviewsError}
            />
          </article>

          <article className="summary-panel summary-profile-card">
            <div className="summary-profile-badge">{data.agent.evolution_stage}</div>
            <h2>{data.agent.name}</h2>
            <p className="summary-species">{data.agent.species_name}</p>
            <dl className="summary-profile-meta">
              <div>
                <dt>Level</dt>
                <dd>{data.agent.level}</dd>
              </div>
              <div>
                <dt>Total XP</dt>
                <dd>{data.agent.total_xp}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{new Date(data.agent.created_at).toLocaleDateString()}</dd>
              </div>
            </dl>
          </article>

          <article className="summary-panel summary-xp-panel">
            <h3>Level Progress</h3>
            <div className="summary-xp-bar-track" aria-label="XP progress to next level">
              <div
                className="summary-xp-bar-fill"
                style={{ width: `${xpPct}%` }}
              />
            </div>
            <p className="summary-xp-caption">
              {data.agent.current_level_xp} / {data.agent.xp_to_next_level} XP to level{" "}
              {data.agent.level + 1}
            </p>
          </article>

          <article className="summary-panel summary-evolution-readiness-panel">
            <EvolutionGovernancePanel
              readiness={readiness}
              review={evolutionReview}
              loading={readinessLoading}
              error={readinessError}
              onReview={() => void handleEvolutionReview()}
              reviewing={evolutionReviewing}
            />
            <EvolutionReadinessPanel
              readiness={readiness}
              loading={readinessLoading}
              error={readinessError}
            />
            <EvolutionSignalIntegrationPanel
              data={signalIntegrationAudit}
              loading={signalIntegrationAuditLoading}
              error={signalIntegrationAuditError}
            />
            <EvaluationTrustEvidencePanel
              data={evaluationTrustEvidence}
              loading={evaluationTrustEvidenceLoading}
              error={evaluationTrustEvidenceError}
            />
            <GoldenEvalRunsPanel
              data={goldenEvalRuns}
              loading={goldenEvalRunsLoading}
              error={goldenEvalRunsError}
              onRefresh={() => void refreshGoldenEvalRuns()}
            />
            <GoldenEvalRemediationPanel
              data={goldenEvalRemediation}
              loading={goldenEvalRemediationLoading}
              error={goldenEvalRemediationError}
              onRefresh={() => void refreshGoldenEvalRemediation()}
              defaultSourceRunId={remediationSourceRunId}
            />
            <RouterBotCapabilitySelectionPanel
              data={routerBotComparisons}
              loading={routerBotComparisonsLoading}
              error={routerBotComparisonsError}
              onRefresh={() => void refreshRouterBotComparisons()}
            />
            <LearnedConstraintsPanel
              data={failureLessons}
              loading={failureLessonsLoading}
              error={failureLessonsError}
              onRefresh={() => void refreshFailureLessons()}
            />
            <AvatarEvolutionGenomePanel
              review={avatarGenomeReview}
              onReview={() => void handleAvatarGenomeReview()}
              reviewing={avatarGenomeReviewing}
            />
            <AvatarEvolutionImagePanel
              review={avatarImageReview}
              onReview={() => void handleAvatarImageReview()}
              reviewing={avatarImageReviewing}
            />
          </article>

          <article className="summary-panel summary-stats-panel">
            <h3>Stats</h3>
            <div className="summary-stats-grid">
              <div className="summary-stat">
                <span className="summary-stat-label">Level</span>
                <span className="summary-stat-value">{data.agent.level}</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat-label">Total XP</span>
                <span className="summary-stat-value">{data.agent.total_xp}</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat-label">Tasks</span>
                <span className="summary-stat-value">{data.stats.total_tasks}</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat-label">Skills</span>
                <span className="summary-stat-value">{data.stats.total_skills}</span>
              </div>
            </div>
          </article>

          {data.birth_certificate && (
            <article className="summary-panel summary-cert-panel">
              <h3>Birth Certificate</h3>
              <dl className="summary-cert-grid">
                <div>
                  <dt>Species</dt>
                  <dd>{data.birth_certificate.species}</dd>
                </div>
                <div>
                  <dt>Nature</dt>
                  <dd>{data.birth_certificate.nature}</dd>
                </div>
                <div>
                  <dt>Starting Type</dt>
                  <dd>{data.birth_certificate.starting_type}</dd>
                </div>
                <div>
                  <dt>Born</dt>
                  <dd>{data.birth_certificate.born_date}</dd>
                </div>
                <div className="summary-cert-wide">
                  <dt>Starter Moves</dt>
                  <dd>{data.birth_certificate.starter_moves.join(", ") || "—"}</dd>
                </div>
              </dl>
            </article>
          )}

          {personalityTraits.length > 0 && (
            <article className="summary-panel summary-genome-panel">
              <h3>Personality Genome</h3>
              <dl className="summary-trait-grid">
                {personalityTraits.slice(0, 12).map(([key, value]) => (
                  <div key={key}>
                    <dt>{formatTraitKey(key)}</dt>
                    <dd>{String(value)}</dd>
                  </div>
                ))}
              </dl>
            </article>
          )}

          <article className="summary-panel summary-neighborhood-panel">
            <h3>Neighborhood</h3>
            <p className="summary-neighborhood-hint">
              Direct KuzuDB neighbors only — static preview, max 10 nodes.
            </p>
            {data.neighborhood.nodes.length === 0 ? (
              <p className="summary-neighborhood-empty" role="status">
                No connections yet — complete tasks to grow your Brain
              </p>
            ) : (
              <MiniNeighborhoodGraph
                agentId={data.agent.id}
                agentName={data.agent.name}
                nodes={data.neighborhood.nodes}
              />
            )}
          </article>
        </div>
      )}
    </section>
  );
}
