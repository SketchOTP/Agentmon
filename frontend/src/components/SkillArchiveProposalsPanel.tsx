"use client";

import { useState } from "react";

import type {
  SkillArchiveExecutionResponse,
  SkillArchiveProposalsResponse,
} from "@/lib/api";

type SkillArchiveProposalsPanelProps = {
  data: SkillArchiveProposalsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
  onExecuteArchive?: (proposalId: string) => Promise<SkillArchiveExecutionResponse>;
};

function severityClass(severity: string): string {
  return `skill-archive-severity skill-archive-severity--${severity}`;
}

function formatProposalType(proposalType: string): string {
  return proposalType.replace(/_/g, " ");
}

export default function SkillArchiveProposalsPanel({
  data,
  loading = false,
  error = null,
  compact = false,
  onExecuteArchive,
}: SkillArchiveProposalsPanelProps) {
  const [executingProposalId, setExecutingProposalId] = useState<string | null>(null);
  const [executionResults, setExecutionResults] = useState<
    Record<string, SkillArchiveExecutionResponse>
  >({});

  async function handleExecute(proposalId: string) {
    if (!onExecuteArchive) {
      return;
    }
    setExecutingProposalId(proposalId);
    try {
      const result = await onExecuteArchive(proposalId);
      setExecutionResults((prev) => ({ ...prev, [proposalId]: result }));
    } finally {
      setExecutingProposalId(null);
    }
  }

  if (loading) {
    return (
      <section
        className="skill-archive-panel"
        aria-label="Skill Archive Proposals"
        aria-busy="true"
        data-testid="skill-archive-proposals-panel"
      >
        <p className="skill-archive-loading" role="status">
          Deriving skill archive proposals…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="skill-archive-panel skill-archive-panel--error"
        aria-label="Skill Archive Proposals"
        data-testid="skill-archive-proposals-panel"
      >
        <p className="skill-archive-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!data) {
    return null;
  }

  return (
    <section
      className={`skill-archive-panel${compact ? " skill-archive-panel--compact" : ""}`}
      aria-label="Skill Archive Proposals"
      data-testid="skill-archive-proposals-panel"
    >
      <header className="skill-archive-head">
        <h3 className="skill-archive-title">Skill Archive Proposals</h3>
        <span className="skill-archive-overall" data-testid="skill-archive-proposals-overall">
          {data.overall_status}
        </span>
      </header>
      <p className="skill-archive-note" data-testid="skill-archive-proposals-note">
        Governed archive execution for duplicate weaker skills only. No delete, merge, or
        quarantine in this layer.
      </p>

      {data.missing_signals.length > 0 ? (
        <p className="skill-archive-muted" data-testid="skill-archive-proposals-missing-signals">
          missing signals: {data.missing_signals.join(", ")}
        </p>
      ) : null}

      {data.proposals.length === 0 ? (
        <p className="skill-archive-muted" data-testid="skill-archive-proposals-empty">
          No skill archive proposals within current bounds.
        </p>
      ) : (
        <ul className="skill-archive-list">
          {data.proposals.map((proposal) => {
            const executable =
              proposal.proposal_type === "archive_duplicate_skill_candidate" &&
              (proposal.execution?.executable ?? proposal.execution_supported);
            const executionResult = executionResults[proposal.proposal_id];
            const lastDecision =
              executionResult?.decision ?? proposal.execution?.last_decision ?? null;
            const executionState = proposal.execution?.execution_state ?? null;
            const outcomeReviewStatus =
              proposal.outcome_review?.status ?? proposal.execution?.outcome_review_status ?? null;

            return (
              <li
                key={proposal.proposal_id}
                className="skill-archive-item"
                data-testid={`skill-archive-proposal-${proposal.proposal_type}`}
              >
                <div className="skill-archive-item-head">
                  <span className="skill-archive-type">
                    {formatProposalType(proposal.proposal_type)}
                  </span>
                  <span className={severityClass(proposal.severity)} data-testid="skill-archive-severity">
                    {proposal.severity}
                  </span>
                  <span
                    className="skill-archive-execution"
                    data-testid="skill-archive-execution-supported"
                  >
                    Executable: {executable ? "yes" : "no"}
                  </span>
                  {executionState ? (
                    <span
                      className="skill-archive-execution-state"
                      data-testid="skill-archive-execution-state"
                    >
                      Execution state: {executionState}
                    </span>
                  ) : null}
                  {outcomeReviewStatus ? (
                    <span
                      className="skill-archive-outcome-review"
                      data-testid="skill-archive-outcome-review-status"
                    >
                      Outcome review: {outcomeReviewStatus}
                    </span>
                  ) : null}
                </div>

                <p className="skill-archive-pair" data-testid="skill-archive-candidate-retain">
                  candidate: {proposal.candidate_skill.name} ({proposal.candidate_skill.id}) → retain:{" "}
                  {proposal.retain_skill.name} ({proposal.retain_skill.id})
                </p>

                <p
                  className="skill-archive-muted"
                  data-testid={`skill-archive-execution-status-${proposal.proposal_type}`}
                >
                  {lastDecision ? `Last decision: ${lastDecision}` : "Last decision: none"}
                  {executionState ? ` · Execution state: ${executionState}` : ""}
                  {outcomeReviewStatus ? ` · Outcome review: ${outcomeReviewStatus}` : ""}
                  {executionResult?.tombstone_id
                    ? ` · Tombstone created: ${executionResult.tombstone_id}`
                    : proposal.execution?.tombstone_id
                      ? ` · Tombstone: ${proposal.execution.tombstone_id}`
                      : ""}
                  {proposal.execution?.blocked_reason
                    ? ` · Blocked reason: ${proposal.execution.blocked_reason}`
                    : executionResult?.reason
                      ? ` · Blocked reason: ${executionResult.reason}`
                      : ""}
                </p>

                {proposal.reasons.length > 0 ? (
                  <ul className="skill-archive-reasons" data-testid="skill-archive-reasons">
                    {proposal.reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                ) : null}

                {proposal.blocking_reasons.length > 0 ? (
                  <ul
                    className="skill-archive-blocking"
                    data-testid="skill-archive-blocking-reasons"
                  >
                    {proposal.blocking_reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                ) : null}

                <p className="skill-archive-action" data-testid="skill-archive-recommended-action">
                  {proposal.outcome_review?.status === "inconsistent"
                    ? "Investigate archive outcome integrity"
                    : proposal.recommended_action}
                </p>

                {executionResult ? (
                  <p
                    className="skill-archive-muted"
                    data-testid="skill-archive-execution-result"
                  >
                    Execution result: {executionResult.decision}
                    {executionResult.tombstone_id
                      ? ` · archived candidate · tombstone ${executionResult.tombstone_id}`
                      : ""}
                  </p>
                ) : null}

                {executable && onExecuteArchive ? (
                  <button
                    type="button"
                    className="btn-secondary skill-archive-execute-btn"
                    data-testid="skill-archive-duplicate-btn"
                    disabled={executingProposalId === proposal.proposal_id}
                    onClick={() => handleExecute(proposal.proposal_id)}
                  >
                    {executingProposalId === proposal.proposal_id
                      ? "Archiving duplicate skill…"
                      : "Archive duplicate skill"}
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
