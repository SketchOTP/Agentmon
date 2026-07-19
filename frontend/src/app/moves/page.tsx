"use client";

import { useCallback, useEffect, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelPanel } from "@/components/pixel";
import {
  type MovesResponse,
  type MoveSkill,
  type SkillsmithProposal,
  applyMoveLifecycleAction,
  fetchMoves,
  fetchSkillsmithProposals,
} from "@/lib/api";

import "./moves.css";

const ACTION_LABELS: Record<string, string> = {
  promote_to_active: "Operator governance: promote to active",
  archive_move: "Operator governance: archive move",
  quarantine_move: "Operator governance: quarantine move",
  restore_to_testing: "Operator governance: restore to testing",
};

export default function MovesPage() {
  const [data, setData] = useState<MovesResponse | null>(null);
  const [proposals, setProposals] = useState<SkillsmithProposal[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadMoves = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [moves, skillsmith] = await Promise.all([fetchMoves(), fetchSkillsmithProposals()]);
      setData(moves);
      setProposals(skillsmith.proposals);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load moves");
      setData(null);
      setProposals([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMoves();
  }, [loadMoves]);

  const capacity = data?.slot_capacity ?? 0;
  const skills = data?.skills ?? [];
  const emptySlots = Math.max(0, capacity - skills.length);
  const apiEmpty = !loading && !error && data !== null && skills.length === 0 && capacity === 0;

  return (
    <section className="moves-page">
      <header className="moves-header">
        <h1>Moves</h1>
        <p className="moves-lead">
          Active skill slots unlocked by level. Equipped moves load from the skills
          table; empty slots stay open until skills are promoted. Readiness and
          lifecycle proposals are telemetry-based guidance only—not mastery or rank.
          Operator governance actions require explicit confirmation and never run automatically.
        </p>
      </header>

      {loading && <LoadingState message="Loading move deck…" />}
      {!loading && error && <ErrorState message={error} onRetry={() => void loadMoves()} />}
      {apiEmpty && (
        <EmptyState
          title="No moves learned!"
          message="Win battles in the Battle Arena to learn and equip moves. If slots stay at zero after onboarding, check Origin Sequence completion."
        />
      )}

      {!loading && !error && data && !apiEmpty && (
        <>
          <PixelPanel title="Move deck stats" testId="moves-stats-panel">
            <div className="moves-stats-grid">
              <div className="moves-stat">
                <span className="moves-stat-label">Agent Level</span>
                <span className="moves-stat-value">{data.agent_level}</span>
              </div>
              <div className="moves-stat">
                <span className="moves-stat-label">Active Slots</span>
                <span className="moves-stat-value">
                  {skills.length} / {capacity}
                </span>
              </div>
              <div className="moves-stat">
                <span className="moves-stat-label">Open Slots</span>
                <span className="moves-stat-value">{emptySlots}</span>
              </div>
            </div>
          </PixelPanel>

          <PixelPanel title="Equipped moves" testId="moves-slot-grid">
            <div className="moves-slot-grid">
              {skills.map((skill) => (
                <MoveCard key={skill.id} skill={skill} active onActionComplete={() => void loadMoves()} />
              ))}
              {Array.from({ length: emptySlots }, (_, index) => (
                <div key={`empty-${index}`} className="move-card move-card-empty">
                  <span className="move-slot-badge move-slot-inactive">empty</span>
                  <p className="move-empty-label">Open slot</p>
                  <p className="move-empty-hint">Unlock or promote a skill to equip here.</p>
                </div>
              ))}
            </div>

            {skills.length === 0 && capacity > 0 && (
              <EmptyState
                title="All slots open"
                message="No skills are equipped yet. Open slots are shown above — promote or unlock moves to fill them."
              />
            )}
          </PixelPanel>

          <PixelPanel title="Skillsmith proposals" testId="skillsmith-proposals-section">
            <p className="skillsmith-proposals-lead">
              Candidate moves learned from repeated successful battles. Runtime governance
              (duplicate auditor, skill evaluator, librarian) autonomously promotes safe
              moves to probation or rejects duplicates — operator review is override only.
            </p>
            {proposals.length === 0 ? (
              <EmptyState
                title="Skillsmith is scouting"
                message="No candidate moves yet. Win more battles with repeatable patterns to spark Skillsmith proposals."
              />
            ) : (
              <div className="skillsmith-proposals-grid">
                {proposals.map((proposal) => (
                  <SkillsmithProposalCard key={proposal.id} proposal={proposal} />
                ))}
              </div>
            )}
          </PixelPanel>
        </>
      )}
    </section>
  );
}

const MASTERY_DECISION_LABELS: Record<string, string> = {
  promote_to_mastered: "Promoted",
  continue_active: "Continue active",
  block_mastery: "Blocked",
  needs_more_evidence: "Needs more evidence",
};

function formatMasteryDecision(decision: string): string {
  if (!decision) return "";
  return MASTERY_DECISION_LABELS[decision] ?? formatSnakeLabel(decision);
}

function formatSnakeLabel(label: string): string {
  return label
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function MoveCard({
  skill,
  active,
  onActionComplete,
}: {
  skill: MoveSkill;
  active: boolean;
  onActionComplete: () => void;
}) {
  const readinessClass = `move-readiness-${skill.readiness_label.replace(/_/g, "-")}`;
  const proposalClass = `move-proposal-${skill.lifecycle_proposal.replace(/_/g, "-")}`;
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const runAction = async (action: string) => {
    setPendingAction(action);
    setActionError(null);
    try {
      await applyMoveLifecycleAction(skill.id, action);
      setConfirmAction(null);
      onActionComplete();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Lifecycle action failed");
    } finally {
      setPendingAction(null);
    }
  };

  return (
    <article className={`move-card ${active ? "move-card-active" : ""}`}>
      <div className="move-card-head">
        <span className={`move-slot-badge ${active ? "move-slot-active" : "move-slot-inactive"}`}>
          {active ? "active" : "inactive"}
        </span>
        <span
          className={`move-status-badge${
            skill.status === "probation"
              ? " move-status-probation"
              : skill.status === "mastered"
                ? " move-status-mastered"
                : ""
          }`}
        >
          {skill.status}
        </span>
        <span
          className={`move-readiness-badge ${readinessClass}`}
          title="Lifecycle readiness from battle telemetry — not mastery"
        >
          Readiness: {formatSnakeLabel(skill.readiness_label)}
        </span>
      </div>
      <h2 className="move-name">{skill.name}</h2>
      <p className="move-purpose">{skill.purpose}</p>
      <p className="move-readiness-reason">{skill.readiness_reason}</p>
      <div className="move-proposal-block">
        <span
          className={`move-proposal-badge ${proposalClass}`}
          title="Governed lifecycle proposal — requires Librarian review before any change"
        >
          Lifecycle proposal: {formatSnakeLabel(skill.lifecycle_proposal)}
        </span>
        <p className="move-proposal-reason">{skill.lifecycle_proposal_reason}</p>
      </div>
      {skill.status === "active" && skill.mastery_readiness_label ? (
        <div className="move-mastery-readiness-block">
          <span
            className={`move-mastery-readiness-badge move-mastery-${skill.mastery_readiness_label.replace(/_/g, "-")}`}
            title="Mastery readiness from battle evidence — governed promotion is autonomous"
          >
            Mastery readiness: {formatSnakeLabel(skill.mastery_readiness_label)}
          </span>
          {skill.mastery_readiness_reason ? (
            <p className="move-mastery-readiness-reason">{skill.mastery_readiness_reason}</p>
          ) : null}
          {skill.mastery_blocking_reasons.length > 0 ? (
            <ul className="move-mastery-blocking-list">
              {skill.mastery_blocking_reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {skill.status === "active" || skill.status === "mastered" ? (
        <div className="move-mastery-governance-block">
          <span
            className={`move-mastery-governance-badge${
              skill.status === "mastered" ? " move-mastery-governance-mastered" : ""
            }`}
            title="Runtime mastery governance — no operator approval required"
          >
            Mastery status:{" "}
            {skill.mastery_governance.mastery_status ||
              (skill.status === "mastered" ? "Mastered" : "Active")}
          </span>
          {skill.mastery_governance.mastery_decision ? (
            <p className="move-mastery-governance-meta">
              Decision{" "}
              <strong>{formatMasteryDecision(skill.mastery_governance.mastery_decision)}</strong>
              {skill.mastery_governance.evidence_count > 0 ? (
                <>
                  {" "}
                  · Evidence <strong>{skill.mastery_governance.evidence_count}</strong>
                </>
              ) : null}
            </p>
          ) : skill.mastery_governance.evidence_count > 0 ? (
            <p className="move-mastery-governance-meta">
              Evidence <strong>{skill.mastery_governance.evidence_count}</strong>
            </p>
          ) : null}
          {skill.mastery_governance.mastery_decision_reason ? (
            <p className="move-mastery-governance-reason">
              {skill.mastery_governance.mastery_decision_reason}
            </p>
          ) : null}
          {skill.mastery_governance.blocking_reasons.length > 0 ? (
            <ul className="move-mastery-blocking-list">
              {skill.mastery_governance.blocking_reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          ) : null}
          {skill.status === "mastered" && skill.mastery_xp_awarded ? (
            <p className="move-mastery-xp-meta">
              Mastery XP: <strong>+{skill.mastery_xp_delta}</strong> awarded
            </p>
          ) : null}
          <p className="move-mastery-governance-note">
            Autonomous runtime governance — operator approval is override only. Mastery XP
            is separate from battle task XP; no evolution or avatar changes from mastery alone.
          </p>
        </div>
      ) : null}
      {skill.status === "probation" || skill.probation_trial.trial_status ? (
        <div className="move-probation-trial-block">
          <span
            className="move-probation-trial-badge"
            title="Probation battle trial — active promotion is not mastery"
          >
            Trial: {formatSnakeLabel(skill.probation_trial.trial_status || "collecting_evidence")}
          </span>
          <p className="move-probation-trial-meta">
            Evidence <strong>{skill.probation_trial.trial_evidence_count}</strong>
            {skill.probation_trial.probation_decision ? (
              <>
                {" "}
                · Decision{" "}
                <strong>{formatSnakeLabel(skill.probation_trial.probation_decision)}</strong>
              </>
            ) : null}
          </p>
          {skill.probation_trial.probation_decision_reason ? (
            <p className="move-probation-trial-reason">
              {skill.probation_trial.probation_decision_reason}
            </p>
          ) : null}
          {skill.probation_trial.hallucination_involvement ? (
            <p className="move-probation-trial-warning">Hallucination flagged in trial evidence.</p>
          ) : null}
          {skill.probation_trial.evidence_task_ids.length > 0 ? (
            <p className="move-probation-trial-evidence">
              Evidence tasks:{" "}
              {skill.probation_trial.evidence_task_ids.map((taskId) => taskId.slice(0, 8)).join(", ")}
            </p>
          ) : null}
        </div>
      ) : null}
      {skill.status === "active" && skill.probation_trial.probation_decision === "promote_to_active" ? (
        <p className="move-active-promotion-note">
          Promoted to <strong>active</strong> from probation trial — not mastered.
        </p>
      ) : null}
      {skill.status === "rejected" && skill.probation_trial.probation_decision ? (
        <p className="move-probation-rejected-note">Not usable — rejected from probation trial.</p>
      ) : null}
      {skill.allowed_lifecycle_actions.length > 0 ? (
        <div className="move-lifecycle-actions">
          {skill.allowed_lifecycle_actions.map((action) => (
            <button
              key={action}
              type="button"
              className="move-lifecycle-action-btn"
              disabled={pendingAction !== null}
              onClick={() => setConfirmAction(action)}
            >
              {ACTION_LABELS[action] ?? formatSnakeLabel(action)}
            </button>
          ))}
        </div>
      ) : null}
      {confirmAction ? (
        <div className="move-lifecycle-confirm" role="dialog" aria-label="Confirm lifecycle action">
          <p className="move-lifecycle-confirm-text">
            Confirm <strong>{ACTION_LABELS[confirmAction] ?? confirmAction}</strong> for{" "}
            <strong>{skill.name}</strong>?
          </p>
          <p className="move-lifecycle-confirm-reason">
            Proposal reason: {skill.lifecycle_proposal_reason}
          </p>
          <div className="move-lifecycle-confirm-actions">
            <button
              type="button"
              className="move-lifecycle-confirm-btn move-lifecycle-confirm-cancel"
              disabled={pendingAction !== null}
              onClick={() => setConfirmAction(null)}
            >
              Cancel
            </button>
            <button
              type="button"
              className="move-lifecycle-confirm-btn move-lifecycle-confirm-apply"
              disabled={pendingAction !== null}
              onClick={() => void runAction(confirmAction)}
            >
              {pendingAction === confirmAction ? "Applying…" : "Confirm"}
            </button>
          </div>
        </div>
      ) : null}
      {actionError ? <p className="move-lifecycle-error">{actionError}</p> : null}
      <div className="move-usage">
        <span className="move-usage-stat">
          Uses <strong>{skill.usage.usage_count}</strong>
        </span>
        <span className="move-usage-stat">
          Helped <strong>{skill.usage.helped_count}</strong>
        </span>
        <span className="move-usage-stat">
          Hurt <strong>{skill.usage.hurt_count}</strong>
        </span>
        <span className="move-usage-stat">
          Irrelevant <strong>{skill.usage.irrelevant_count}</strong>
        </span>
        {skill.usage.last_used_at ? (
          <span className="move-usage-last">
            Last used {new Date(skill.usage.last_used_at).toLocaleString()}
            {skill.usage.last_task_id ? (
              <>
                {" "}
                ·{" "}
                <a className="move-task-link" href={`/battle-console?task=${skill.usage.last_task_id}`}>
                  task {skill.usage.last_task_id.slice(0, 8)}
                </a>
              </>
            ) : null}
          </span>
        ) : (
          <span className="move-usage-last move-usage-empty">No battle usage yet</span>
        )}
      </div>
      <div className="move-meta">
        <span className="move-domain-badge">{skill.domain}</span>
        <span className="move-trust-badge">{skill.trust_level}</span>
      </div>
    </article>
  );
}

function SkillsmithProposalCard({ proposal }: { proposal: SkillsmithProposal }) {
  const duplicateClass = `skillsmith-duplicate-${proposal.duplicate_risk.replace(/_/g, "-")}`;
  const statusClass = `skillsmith-status-${proposal.status.replace(/_/g, "-")}`;
  const hasGovernance = Boolean(
    proposal.librarian_decision || proposal.duplicate_verdict || proposal.evaluation_verdict,
  );
  return (
    <article
      className={`skillsmith-proposal-card${
        proposal.status === "rejected" ? " skillsmith-proposal-rejected" : ""
      }${proposal.status === "probation" ? " skillsmith-proposal-probation" : ""}`}
    >
      <div className="skillsmith-proposal-head">
        <span className={`skillsmith-proposal-status ${statusClass}`}>{proposal.status}</span>
        <span className={`skillsmith-duplicate-badge ${duplicateClass}`}>
          Duplicate risk: {proposal.duplicate_risk}
        </span>
      </div>
      <h3 className="skillsmith-proposal-name">{proposal.name}</h3>
      <p className="skillsmith-proposal-purpose">{proposal.purpose}</p>
      <p className="skillsmith-proposal-reason">{proposal.proposal_reason}</p>
      {hasGovernance ? (
        <div className="skillsmith-governance-block">
          {proposal.duplicate_verdict ? (
            <p className="skillsmith-governance-row">
              <span className="skillsmith-governance-label">Duplicate audit:</span>{" "}
              {formatSnakeLabel(proposal.duplicate_verdict)}
            </p>
          ) : null}
          {proposal.evaluation_verdict ? (
            <p className="skillsmith-governance-row">
              <span className="skillsmith-governance-label">Evaluator:</span>{" "}
              {formatSnakeLabel(proposal.evaluation_verdict)}
            </p>
          ) : null}
          {proposal.librarian_decision ? (
            <p className="skillsmith-governance-row">
              <span className="skillsmith-governance-label">Librarian:</span>{" "}
              {formatSnakeLabel(proposal.librarian_decision)}
            </p>
          ) : null}
          {proposal.librarian_reason ? (
            <p className="skillsmith-governance-reason">{proposal.librarian_reason}</p>
          ) : null}
          {proposal.governance_evaluated_at ? (
            <p className="skillsmith-governance-timestamp">
              Governed {new Date(proposal.governance_evaluated_at).toLocaleString()}
            </p>
          ) : null}
        </div>
      ) : (
        <p className="skillsmith-governance-pending">
          Awaiting autonomous governance scan — no operator approval required.
        </p>
      )}
      <div className="skillsmith-proposal-meta">
        <span className="move-domain-badge">{proposal.domain}</span>
        <span className="skillsmith-confidence">
          Confidence <strong>{Math.round(proposal.confidence * 100)}%</strong>
        </span>
        <span className="skillsmith-evidence-count">
          Evidence tasks <strong>{proposal.evidence_task_count}</strong>
        </span>
      </div>
      {proposal.evidence_task_ids.length > 0 ? (
        <p className="skillsmith-evidence-ids">
          Evidence:{" "}
          {proposal.evidence_task_ids.map((taskId) => taskId.slice(0, 8)).join(", ")}
        </p>
      ) : null}
      <p className="skillsmith-safety-notes">{proposal.safety_notes}</p>
      {proposal.status === "rejected" ? (
        <p className="skillsmith-not-usable">Not usable — rejected by governance.</p>
      ) : null}
    </article>
  );
}
