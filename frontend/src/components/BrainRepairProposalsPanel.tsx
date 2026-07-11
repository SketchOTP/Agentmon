import type { BrainRepairProposalsResponse } from "@/lib/api";

type BrainRepairProposalsPanelProps = {
  data: BrainRepairProposalsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function severityClass(severity: string): string {
  return `brain-repair-severity brain-repair-severity--${severity}`;
}

function formatProposalType(proposalType: string): string {
  return proposalType.replace(/_/g, " ");
}

export default function BrainRepairProposalsPanel({
  data,
  loading = false,
  error = null,
  compact = false,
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

      {data.proposals.length === 0 ? (
        <p className="brain-repair-muted" data-testid="brain-repair-proposals-empty">
          No repair proposals from current Brain Health signals.
        </p>
      ) : (
        <ul className="brain-repair-list">
          {data.proposals.map((proposal) => (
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
              <p className="brain-repair-muted">
                affected: {proposal.affected_refs.length} · governance required:{" "}
                {proposal.requires_governance_service ? "yes" : "no"}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
