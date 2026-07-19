"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import BattleScene from "@/components/battle/BattleScene";
import ResultCard from "@/components/ResultCard";
import AgentGrowthPanel from "@/components/AgentGrowthPanel";
import { DialogBox } from "@/components/pixel";
import LivingStatePanel from "@/components/LivingStatePanel";
import BrainHealthPanel from "@/components/BrainHealthPanel";
import BrainRepairProposalsPanel from "@/components/BrainRepairProposalsPanel";
import BrainDedupeProposalsPanel from "@/components/BrainDedupeProposalsPanel";
import DedupeLinkReadinessPanel from "@/components/DedupeLinkReadinessPanel";
import SkillArchiveProposalsPanel from "@/components/SkillArchiveProposalsPanel";
import ArchiveOutcomeReviewPanel from "@/components/ArchiveOutcomeReviewPanel";
import EvolutionSignalIntegrationPanel from "@/components/EvolutionSignalIntegrationPanel";
import TaskHistoryList from "@/components/TaskHistoryList";
import {
  type AgentProfile,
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
  type MoveSkill,
  type MovesResponse,
  type TaskHistoryItem,
  type TaskListResponse,
  type TaskSubmitResponse,
  fetchAgentSummary,
  fetchBrainHealth,
  fetchBrainRepairProposals,
  fetchBrainDedupeProposals,
  fetchDedupeLinkInfluenceReadiness,
  fetchSkillArchiveProposals,
  fetchSkillArchiveOutcomeReviews,
  executeBrainDedupeProposal,
  executeBrainRepairProposal,
  executeSkillArchiveProposal,
  fetchEvolutionReadiness,
  fetchEvolutionSignalIntegrationAudit,
  fetchLivingState,
  fetchJson,
  fetchMoves,
  runAvatarEvolutionGenomeReview,
  runAvatarEvolutionImageReview,
  runEvolutionReview,
} from "@/lib/api";
import { type BattleSceneState } from "@/lib/battleScene";

import "./battle.css";

export default function BattleConsolePage() {
  const [prompt, setPrompt] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [latestResult, setLatestResult] = useState<TaskHistoryItem | null>(null);
  const [evaluationFailed, setEvaluationFailed] = useState(false);

  const [tasks, setTasks] = useState<TaskHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const [growth, setGrowth] = useState<AgentProfile | null>(null);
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
  const [evolutionReview, setEvolutionReview] = useState<EvolutionReviewResponse | null>(null);
  const [avatarGenomeReview, setAvatarGenomeReview] =
    useState<AvatarEvolutionGenomeReviewResponse | null>(null);
  const [avatarImageReview, setAvatarImageReview] =
    useState<AvatarEvolutionImageReviewResponse | null>(null);
  const [growthLoading, setGrowthLoading] = useState(true);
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
  const [brainDedupeExecutingId, setBrainDedupeExecutingId] = useState<string | null>(null);
  const [brainDedupeLastExecution, setBrainDedupeLastExecution] =
    useState<BrainDedupeExecutionResponse | null>(null);
  const [brainRepairExecutingId, setBrainRepairExecutingId] = useState<string | null>(null);
  const [brainRepairLastExecution, setBrainRepairLastExecution] =
    useState<BrainRepairExecutionResponse | null>(null);
  const [evolutionReviewing, setEvolutionReviewing] = useState(false);
  const [avatarGenomeReviewing, setAvatarGenomeReviewing] = useState(false);
  const [avatarImageReviewing, setAvatarImageReviewing] = useState(false);
  const [growthError, setGrowthError] = useState<string | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [livingStateError, setLivingStateError] = useState<string | null>(null);
  const [brainHealthError, setBrainHealthError] = useState<string | null>(null);
  const [brainRepairProposalsError, setBrainRepairProposalsError] = useState<string | null>(null);
  const [brainDedupeProposalsError, setBrainDedupeProposalsError] = useState<string | null>(null);

  const [moves, setMoves] = useState<MovesResponse | null>(null);
  const [movesLoading, setMovesLoading] = useState(true);
  const [movesError, setMovesError] = useState<string | null>(null);
  const [selectedMoveIds, setSelectedMoveIds] = useState<string[]>([]);

  const selectionCap = moves?.slot_capacity ?? 4;
  const equippedCount = moves?.skills.length ?? 0;

  const dialogLines = useMemo(() => {
    const lines: string[] = [];
    if (submitting) {
      lines.push("Evaluating… this may take 10–30 seconds");
    } else if (submitError) {
      lines.push(submitError);
    } else if (latestResult) {
      lines.push(`Battle ${latestResult.status}.`);
      if (latestResult.evaluation?.verdict) {
        lines.push(`Verdict: ${latestResult.evaluation.verdict}`);
      } else if (evaluationFailed) {
        lines.push("Evaluation could not be scored.");
      }
    } else if (growth?.name) {
      lines.push(`${growth.name} is ready for battle.`);
    } else {
      lines.push("Awaiting your prompt…");
    }
    return lines;
  }, [submitting, submitError, latestResult, evaluationFailed, growth?.name]);

  const battleSceneState = useMemo((): BattleSceneState => {
    const agentName = growth?.name ?? "AgentMon";
    const foeLabel =
      latestResult?.user_prompt?.slice(0, 24) ??
      (prompt.trim() ? prompt.trim().slice(0, 24) : "Wild Task");
    const foeHpMax = 1;
    let foeHp = foeHpMax;
    if (submitting) {
      foeHp = foeHpMax;
    } else if (latestResult && !evaluationFailed) {
      foeHp = 0;
    }
    const agentHpMax = 100;
    const agentHp =
      latestResult && evaluationFailed ? Math.max(20, Math.floor(agentHpMax * 0.6)) : agentHpMax;
    return {
      agentName,
      foeLabel,
      foeHp,
      foeHpMax,
      agentHp,
      agentHpMax,
      dialogLines,
    };
  }, [growth?.name, latestResult, prompt, submitting, evaluationFailed, dialogLines]);

  const loadMoves = useCallback(async () => {
    setMovesLoading(true);
    setMovesError(null);
    try {
      setMoves(await fetchMoves());
    } catch (err) {
      setMovesError(err instanceof Error ? err.message : "Failed to load moves");
      setMoves(null);
    } finally {
      setMovesLoading(false);
    }
  }, []);

  const loadGrowth = useCallback(async () => {
    setGrowthLoading(true);
    setReadinessLoading(true);
    setLivingStateLoading(true);
    setBrainHealthLoading(true);
    setBrainRepairProposalsLoading(true);
    setBrainDedupeProposalsLoading(true);
    setDedupeLinkReadinessLoading(true);
    setSkillArchiveProposalsLoading(true);
    setArchiveOutcomeReviewsLoading(true);
    setSignalIntegrationAuditLoading(true);
    setGrowthError(null);
    setReadinessError(null);
    setLivingStateError(null);
    setBrainHealthError(null);
    setBrainRepairProposalsError(null);
    setBrainDedupeProposalsError(null);
    setDedupeLinkReadinessError(null);
    setSkillArchiveProposalsError(null);
    setArchiveOutcomeReviewsError(null);
    setSignalIntegrationAuditError(null);
    try {
      const summary = await fetchAgentSummary();
      setGrowth(summary.agent);
    } catch (err) {
      setGrowthError(err instanceof Error ? err.message : "Failed to load agent growth");
      setGrowth(null);
    } finally {
      setGrowthLoading(false);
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
  }, []);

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

  const handleSkillArchiveExecute = useCallback(async (proposalId: string) => {
    const result = await executeSkillArchiveProposal(proposalId);
    setSkillArchiveProposals(await fetchSkillArchiveProposals());
    setArchiveOutcomeReviews(await fetchSkillArchiveOutcomeReviews());
    return result;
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

  const handleEvolutionReview = useCallback(async () => {
    setEvolutionReviewing(true);
    try {
      const review = await runEvolutionReview();
      setEvolutionReview(review);
      if (review.evolved) {
        const summary = await fetchAgentSummary();
        setGrowth(summary.agent);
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

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await fetchJson<TaskListResponse>("/api/tasks?limit=50&offset=0");
      setTasks(data.tasks);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to load task history");
      setTasks([]);
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
    void loadGrowth();
    void loadMoves();
  }, [loadHistory, loadGrowth, loadMoves]);

  function toggleMoveSelection(skillId: string) {
    setSelectedMoveIds((prev) => {
      if (prev.includes(skillId)) {
        return prev.filter((id) => id !== skillId);
      }
      if (prev.length >= selectionCap) {
        return prev;
      }
      return [...prev, skillId];
    });
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || submitting) return;

    setSubmitting(true);
    setSubmitError(null);
    setLatestResult(null);
    setEvaluationFailed(false);

    try {
      const payload: { prompt: string; skill_ids?: string[] } = { prompt: trimmed };
      if (selectedMoveIds.length > 0) {
        payload.skill_ids = selectedMoveIds;
      }

      const submit = await fetchJson<TaskSubmitResponse>("/api/tasks", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const history = await fetchJson<TaskListResponse>("/api/tasks?limit=50&offset=0");
      setTasks(history.tasks);

      const task =
        history.tasks.find((item) => item.id === submit.task_id) ??
        ({
          id: submit.task_id,
          user_prompt: trimmed,
          status: submit.status,
          started_at: null,
          completed_at: null,
          difficulty: "normal",
          domain: "general",
          attempt: submit.output
            ? { output: submit.output, model_used: "", latency_ms: null }
            : null,
          evaluation: null,
          truth_audit: null,
          unknowns: [],
          xp_delta: submit.xp_delta,
          selection_mode: submit.selection_mode,
          selection_reason: submit.selection_reason,
          move_usage: submit.move_usage,
          post_battle_learning: submit.post_battle_learning ?? null,
        } satisfies TaskHistoryItem);
      setLatestResult(task);
      setExpandedId(submit.task_id);

      const failed =
        submit.attempt_status === "unscorable" ||
        submit.status === "unscorable" ||
        !task?.evaluation;
      setEvaluationFailed(failed);

      if (!history.tasks.find((item) => item.id === submit.task_id) && submit.task_id) {
        setSubmitError(
          "Task completed but details could not be loaded. Check task history below.",
        );
      }

      await Promise.all([loadGrowth(), loadMoves()]);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Task submission failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="battle-console">
      <header>
        <h1>Battle Console</h1>
        <p className="battle-console-lead">
          Submit prompts to your AgentMon. AgentMon chooses its own moves for each battle—run the
          evaluation pipeline and review scores, truth audits, and XP changes.
        </p>
      </header>

      <section className="battle-primary" data-testid="battle-primary">
        <div className="battle-stage-grid">
          <div className="battle-arena-canvas" aria-label="Battle scene canvas">
            <BattleScene state={battleSceneState} />
          </div>

          <section
            className="battle-moves-panel battle-moves-autonomous"
            aria-label="Autonomous move selection"
            data-testid="battle-move-panel"
          >
            <h2 className="battle-moves-title">Moves</h2>
            <p className="battle-moves-lead" data-testid="battle-autonomous-lead">
              AgentMon chooses its own moves for each battle. Selection is deterministic autonomy from
              prompt fit and usage telemetry—not operator gameplay.
            </p>
            {!movesLoading && !movesError && (
              <p className="battle-moves-state" data-testid="battle-move-equipped-count">
                {equippedCount} move{equippedCount === 1 ? "" : "s"} available · up to {selectionCap}{" "}
                slots
              </p>
            )}
            {movesLoading && (
              <p className="battle-moves-state" role="status">
                Loading available moves…
              </p>
            )}
            {!movesLoading && movesError && (
              <p className="battle-moves-state battle-moves-error" role="status">
                {movesError}
              </p>
            )}

            <details className="battle-debug-override" data-testid="battle-debug-override">
              <summary>Debug override: force moves for this battle</summary>
              <p className="battle-debug-override-lead">
                Operator/debug only. Forced moves are telemetry-tagged as operator_forced and do not
                represent normal AgentMon behavior.
              </p>
              {!movesLoading && !movesError && (moves?.skills.length ?? 0) === 0 && (
                <p className="battle-moves-state">No moves available to force.</p>
              )}
              {!movesLoading && !movesError && (moves?.skills.length ?? 0) > 0 && (
                <>
                  <span className="battle-moves-count" data-testid="battle-move-selected-count">
                    {selectedMoveIds.length} / {selectionCap} forced
                  </span>
                  <ul className="battle-moves-list">
                    {(moves?.skills ?? []).map((skill) => (
                      <BattleMoveOption
                        key={skill.id}
                        skill={skill}
                        checked={selectedMoveIds.includes(skill.id)}
                        disabled={
                          submitting ||
                          (!selectedMoveIds.includes(skill.id) &&
                            selectedMoveIds.length >= selectionCap)
                        }
                        onToggle={() => toggleMoveSelection(skill.id)}
                      />
                    ))}
                  </ul>
                </>
              )}
            </details>
          </section>
        </div>

        <section className="battle-arena-dialog" aria-label="Battle dialog">
          <DialogBox lines={dialogLines} />
        </section>

        <form className="battle-prompt-panel" onSubmit={(e) => void handleSubmit(e)}>
          <label htmlFor="battle-prompt">Prompt</label>
          <textarea
            id="battle-prompt"
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ask your AgentMon to complete a task…"
            disabled={submitting}
          />
          <div className="battle-prompt-actions">
            <button type="submit" className="btn-primary" disabled={submitting || !prompt.trim()}>
              {submitting ? "Evaluating…" : "Submit"}
            </button>
            {submitting && (
              <span className="battle-loading-msg" role="status">
                Evaluating… this may take 10–30 seconds
              </span>
            )}
          </div>
        </form>
      </section>

      <AgentGrowthPanel
        agent={growth}
        readiness={readiness}
        evolutionReview={evolutionReview}
        avatarGenomeReview={avatarGenomeReview}
        avatarImageReview={avatarImageReview}
        readinessLoading={readinessLoading}
        readinessError={readinessError}
        onEvolutionReview={() => void handleEvolutionReview()}
        onAvatarGenomeReview={() => void handleAvatarGenomeReview()}
        onAvatarImageReview={() => void handleAvatarImageReview()}
        evolutionReviewing={evolutionReviewing}
        avatarGenomeReviewing={avatarGenomeReviewing}
        avatarImageReviewing={avatarImageReviewing}
        loading={growthLoading}
        error={growthError}
      />

      <LivingStatePanel
        state={livingState}
        loading={livingStateLoading}
        error={livingStateError}
        compact
      />

      <BrainHealthPanel
        health={brainHealth}
        loading={brainHealthLoading}
        error={brainHealthError}
        compact
      />

      <BrainRepairProposalsPanel
        data={brainRepairProposals}
        loading={brainRepairProposalsLoading}
        error={brainRepairProposalsError}
        compact
        executingProposalId={brainRepairExecutingId}
        lastExecution={brainRepairLastExecution}
        onExecuteSyncGap={(proposalId) => void handleBrainRepairSyncGap(proposalId)}
      />

      <BrainDedupeProposalsPanel
        data={brainDedupeProposals}
        loading={brainDedupeProposalsLoading}
        error={brainDedupeProposalsError}
        compact
        executingProposalId={brainDedupeExecutingId}
        lastExecution={brainDedupeLastExecution}
        onExecuteLink={(proposalId) => void handleBrainDedupeLink(proposalId)}
      />

      <DedupeLinkReadinessPanel
        data={dedupeLinkReadiness}
        loading={dedupeLinkReadinessLoading}
        error={dedupeLinkReadinessError}
        compact
      />

      <SkillArchiveProposalsPanel
        data={skillArchiveProposals}
        loading={skillArchiveProposalsLoading}
        error={skillArchiveProposalsError}
        compact
        onExecuteArchive={(proposalId) => handleSkillArchiveExecute(proposalId)}
      />

      <ArchiveOutcomeReviewPanel
        data={archiveOutcomeReviews}
        loading={archiveOutcomeReviewsLoading}
        error={archiveOutcomeReviewsError}
        compact
      />

      <EvolutionSignalIntegrationPanel
        data={signalIntegrationAudit}
        loading={signalIntegrationAuditLoading}
        error={signalIntegrationAuditError}
        compact
      />


      {submitError && (
        <div className="alert alert-error" role="alert">
          <strong>Submission error</strong>
          <p>{submitError}</p>
        </div>
      )}

      {historyError && (
        <div className="alert alert-error" role="alert">
          <strong>History error</strong>
          <p>{historyError}</p>
        </div>
      )}

      {latestResult && (
        <section className="battle-result-section" aria-live="polite">
          <h2>Latest result</h2>
          <ResultCard task={latestResult} evaluationFailed={evaluationFailed} />
        </section>
      )}

      <TaskHistoryList
        tasks={tasks}
        loading={historyLoading}
        expandedId={expandedId}
        onExpandedChange={setExpandedId}
      />
    </section>
  );
}

function BattleMoveOption({
  skill,
  checked,
  disabled,
  onToggle,
}: {
  skill: MoveSkill;
  checked: boolean;
  disabled: boolean;
  onToggle: () => void;
}) {
  return (
    <li className="battle-move-item">
      <label className="battle-move-label">
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={onToggle}
          data-testid={`battle-move-${skill.id}`}
        />
        <span className="battle-move-body">
          <span className="battle-move-name">{skill.name}</span>
          <span className="battle-move-purpose">{skill.purpose}</span>
          <span className="battle-move-meta">
            <span className="battle-move-domain">{skill.domain}</span>
            <span className="battle-move-status">{skill.status}</span>
          </span>
          <span className="battle-move-usage" data-testid={`battle-move-usage-${skill.id}`}>
            Uses {skill.usage.usage_count} · Helped {skill.usage.helped_count} · Hurt{" "}
            {skill.usage.hurt_count} · Irrelevant {skill.usage.irrelevant_count}
          </span>
        </span>
      </label>
    </li>
  );
}
