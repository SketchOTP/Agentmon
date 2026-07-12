import type { SkillArchiveProposalsResponse } from "@/lib/api";

type SkillArchiveProposalsPanelProps = {
  data: SkillArchiveProposalsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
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
}: SkillArchiveProposalsPanelProps) {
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
        Proposal-only layer: future Librarian review may recommend archive. No archive, delete,
        merge, or quarantine execution in this layer.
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
          {data.proposals.map((proposal) => (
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
                  execution_supported: {String(proposal.execution_supported)}
                </span>
              </div>

              <p className="skill-archive-pair" data-testid="skill-archive-candidate-retain">
                candidate: {proposal.candidate_skill.name} ({proposal.candidate_skill.id}) → retain:{" "}
                {proposal.retain_skill.name} ({proposal.retain_skill.id})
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
                {proposal.recommended_action}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
