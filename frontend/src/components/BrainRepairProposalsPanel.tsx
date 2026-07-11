import type {
  BrainRepairExecutionResponse,
  BrainRepairProposalsResponse,
} from "@/lib/api";

type BrainRepairProposalsPanelProps = {
  data: BrainRepairProposalsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
  executingProposalId?: string | null;
  lastExecution?: BrainRepairExecutionResponse | null;
  onExecuteSyncGap?: (proposalId: string) => void;
};

function severityClass(severity: string): string {
  return `brain-repair-severity brain-repair-severity--${severity}`;
}

function formatProposalType(proposalType: string): string {
  return proposalType.replace(/_/g, " ");
}

const SYNC_GAP_TYPE = "repair_sqlite_kuzu_sync_gap";

export default function BrainRepairProposalsPanel({
  data,
  loading = false,
  error = null,
  compact = false,
  executingProposalId = null,
  lastExecution = null,
  onExecuteSyncGap,
}: BrainRepairProposalsPanelProps) {
  if (loading) {
    return (
      <section
        className="brain-repair-panel"
        aria-label="Brain Repair Proposals"
        aria-busy="true"
        data-testid="brain-repair-proposals-panel"
      >
        <p className="brain-repair-loading" role="status">
          Deriving repair proposals…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="brain-repair-panel brain-repair-panel--error"
        aria-label="Brain Repair Proposals"
        data-testid="brain-repair-proposals-panel"
      >
        <p className="brain-repair-error" role="status">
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
      className={`brain-repair-panel${compact ? " brain-repair-panel--compact" : ""}`}
      aria-label="Brain Repair Proposals"
      data-testid="brain-repair-proposals-panel"
    >
      <header className="brain-repair-head">
        <h3 className="brain-repair-title">Brain Repair Proposals</h3>
        <span className="brain-repair-status" data-testid="brain-repair-proposals-status">
          {data.proposals.length} proposed
        </span>
      </header>
      <p className="brain-repair-note">{data.inspection_note}</p>

      {lastExecution ? (
        <p
          className="brain-repair-summary"
          data-testid="brain-repair-execution-result"
          role="status"
        >
          Last repair: {lastExecution.decision}
          {lastExecution.repaired_refs.length > 0
            ? ` · repaired ${lastExecution.repaired_refs.length}`
            : ""}
          {lastExecution.blocked_refs.length > 0
            ? ` · blocked ${lastExecution.blocked_refs.length}`
            : ""}
        </p>
      ) : null}

      {data.proposals.length === 0 ? (
        <p className="brain-repair-muted" data-testid="brain-repair-proposals-empty">
          No repair proposals from current Brain Health signals.
        </p>
      ) : (
        <ul className="brain-repair-list">
          {data.proposals.map((proposal) => {
            const executable = proposal.execution?.executable ?? false;
            const isSyncGap = proposal.proposal_type === SYNC_GAP_TYPE;
            return (
              <li
                key={proposal.proposal_id}
                className="brain-repair-item"
                data-testid={`brain-repair-proposal-${proposal.proposal_type}`}
              >
                <div className="brain-repair-item-head">
                  <span className={severityClass(proposal.severity)}>{proposal.severity}</span>
                  <span className="brain-repair-type">{formatProposalType(proposal.proposal_type)}</span>
                  <span className="brain-repair-item-status">{proposal.status}</span>
                </div>
                <p className="brain-repair-summary">{proposal.summary}</p>
                <p className="brain-repair-action" data-testid="brain-repair-recommended-action">
                  {proposal.recommended_action}
                </p>
                <p
                  className="brain-repair-muted"
                  data-testid={`brain-repair-executable-${proposal.proposal_type}`}
                >
                  executable: {executable ? "yes" : "no"}
                  {proposal.execution?.last_repair_decision
                    ? ` · last decision: ${proposal.execution.last_repair_decision}`
                    : ""}
                  {typeof proposal.execution?.repaired_refs_count === "number"
                    ? ` · repaired refs: ${proposal.execution.repaired_refs_count}`
                    : ""}
                  {typeof proposal.execution?.blocked_refs_count === "number" &&
                  proposal.execution.blocked_refs_count > 0
                    ? ` · blocked refs: ${proposal.execution.blocked_refs_count}`
                    : ""}
                </p>
                <p className="brain-repair-muted">
                  affected: {proposal.affected_refs.length} · governance required:{" "}
                  {proposal.requires_governance_service ? "yes" : "no"}
                </p>
                {isSyncGap && onExecuteSyncGap ? (
                  <button
                    type="button"
                    className="btn-secondary brain-repair-execute-btn"
                    data-testid="brain-repair-kuzu-projection-btn"
                    disabled={!executable || executingProposalId === proposal.proposal_id}
                    onClick={() => onExecuteSyncGap(proposal.proposal_id)}
                  >
                    {executingProposalId === proposal.proposal_id
                      ? "Repairing Kuzu projection…"
                      : "Repair Kuzu projection"}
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
