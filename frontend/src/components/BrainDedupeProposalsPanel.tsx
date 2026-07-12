import type {
  BrainDedupeExecutionResponse,
  BrainDedupeProposalsResponse,
} from "@/lib/api";

type BrainDedupeProposalsPanelProps = {
  data: BrainDedupeProposalsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
  executingProposalId?: string | null;
  lastExecution?: BrainDedupeExecutionResponse | null;
  onExecuteLink?: (proposalId: string) => void;
};

function severityClass(severity: string): string {
  return `brain-dedupe-severity brain-dedupe-severity--${severity}`;
}

function formatProposalType(proposalType: string): string {
  return proposalType.replace(/_/g, " ");
}

function formatSimilarityValue(value: boolean | number | null | undefined): string {
  if (value === null || value === undefined) {
    return "missing_signal";
  }
  if (typeof value === "boolean") {
    return value ? "yes" : "no";
  }
  return value.toFixed(2);
}

const EXECUTABLE_DEDUPE_TYPES = new Set([
  "duplicate_skills",
  "duplicate_unknowns",
  "duplicate_tombstone_resurrection_risk",
]);

export default function BrainDedupeProposalsPanel({
  data,
  loading = false,
  error = null,
  compact = false,
  executingProposalId = null,
  lastExecution = null,
  onExecuteLink,
}: BrainDedupeProposalsPanelProps) {
  if (loading) {
    return (
      <section
        className="brain-dedupe-panel"
        aria-label="Brain Dedupe Proposals"
        aria-busy="true"
        data-testid="brain-dedupe-proposals-panel"
      >
        <p className="brain-dedupe-loading" role="status">
          Deriving duplicate candidate proposals…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="brain-dedupe-panel brain-dedupe-panel--error"
        aria-label="Brain Dedupe Proposals"
        data-testid="brain-dedupe-proposals-panel"
      >
        <p className="brain-dedupe-error" role="status">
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
      className={`brain-dedupe-panel${compact ? " brain-dedupe-panel--compact" : ""}`}
      aria-label="Brain Dedupe Proposals"
      data-testid="brain-dedupe-proposals-panel"
    >
      <header className="brain-dedupe-head">
        <h3 className="brain-dedupe-title">Brain Dedupe Proposals</h3>
        <span className="brain-dedupe-status" data-testid="brain-dedupe-proposals-status">
          {data.proposals.length} candidate duplicate{data.proposals.length === 1 ? "" : "s"}
        </span>
      </header>
      <p className="brain-dedupe-note">{data.inspection_note}</p>

      {lastExecution ? (
        <p
          className="brain-dedupe-summary"
          data-testid="brain-dedupe-execution-result"
          role="status"
        >
          Last link: {lastExecution.decision}
          {lastExecution.linked_refs.length > 0
            ? ` · linked ${lastExecution.linked_refs.length}`
            : ""}
          {lastExecution.warning ? " · warning" : ""}
        </p>
      ) : null}

      {data.missing_signals.length > 0 ? (
        <p className="brain-dedupe-muted" data-testid="brain-dedupe-missing-signals">
          missing signals: {data.missing_signals.join(", ")}
        </p>
      ) : null}

      {data.unsupported_metrics.length > 0 ? (
        <ul className="brain-dedupe-unsupported-list" data-testid="brain-dedupe-unsupported-metrics">
          {data.unsupported_metrics.map((metric) => (
            <li key={metric.metric} data-testid={`brain-dedupe-unsupported-${metric.metric}`}>
              {metric.metric}: {metric.status}
              {metric.reason ? ` — ${metric.reason}` : ""}
            </li>
          ))}
        </ul>
      ) : null}

      {data.proposals.length === 0 ? (
        <p className="brain-dedupe-muted" data-testid="brain-dedupe-proposals-empty">
          No duplicate candidate pairs detected within current bounds.
        </p>
      ) : (
        <ul className="brain-dedupe-list">
          {data.proposals.map((proposal) => {
            const executable = proposal.execution?.executable ?? proposal.execution_supported;
            const isLinkable = EXECUTABLE_DEDUPE_TYPES.has(proposal.proposal_type);
            return (
              <li
                key={proposal.proposal_id}
                className="brain-dedupe-item"
                data-testid={`brain-dedupe-proposal-${proposal.proposal_type}`}
              >
                <div className="brain-dedupe-item-head">
                  <span className={severityClass(proposal.severity)}>{proposal.severity}</span>
                  <span className="brain-dedupe-type">{formatProposalType(proposal.proposal_type)}</span>
                  <span className="brain-dedupe-item-status">{proposal.status}</span>
                </div>
                <p className="brain-dedupe-pair" data-testid="brain-dedupe-candidate-pair">
                  {proposal.candidate_a.label} ({proposal.candidate_a.type}) ↔{" "}
                  {proposal.candidate_b.label} ({proposal.candidate_b.type})
                </p>
                <ul className="brain-dedupe-reasons" data-testid="brain-dedupe-reasons">
                  {proposal.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
                <dl className="brain-dedupe-similarity" data-testid="brain-dedupe-similarity">
                  <div>
                    <dt>exact name</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.exact_name)}</dd>
                  </div>
                  <div>
                    <dt>normalized name</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.normalized_name)}</dd>
                  </div>
                  <div>
                    <dt>embedding</dt>
                    <dd data-testid="brain-dedupe-embedding-similarity">
                      {formatSimilarityValue(proposal.similarity.embedding_similarity)}
                    </dd>
                  </div>
                  <div>
                    <dt>procedure</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.procedure_similarity)}</dd>
                  </div>
                  <div>
                    <dt>schema</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.schema_similarity)}</dd>
                  </div>
                  <div>
                    <dt>usage context</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.usage_context_similarity)}</dd>
                  </div>
                  <div>
                    <dt>tombstone</dt>
                    <dd>{formatSimilarityValue(proposal.similarity.tombstone_similarity)}</dd>
                  </div>
                </dl>
                <p className="brain-dedupe-action" data-testid="brain-dedupe-recommended-action">
                  {proposal.recommended_action}
                </p>
                {proposal.readiness_influence ? (
                  <p
                    className="brain-dedupe-muted"
                    data-testid="brain-dedupe-readiness-influence"
                  >
                    Readiness influence: visible only · label{" "}
                    {proposal.readiness_influence.readiness_label} ·{" "}
                    {proposal.readiness_influence.explanation}
                  </p>
                ) : null}
                <p
                  className="brain-dedupe-muted"
                  data-testid={`brain-dedupe-executable-${proposal.proposal_type}`}
                >
                  executable: {executable ? "yes" : "no"}
                  {proposal.execution?.last_decision
                    ? ` · last decision: ${proposal.execution.last_decision}`
                    : ""}
                  {typeof proposal.execution?.linked_refs_count === "number"
                    ? ` · linked refs: ${proposal.execution.linked_refs_count}`
                    : ""}
                  {proposal.execution?.blocked_reason
                    ? ` · blocked: ${proposal.execution.blocked_reason}`
                    : ""}
                </p>
                {isLinkable && onExecuteLink ? (
                  <button
                    type="button"
                    className="btn-secondary brain-dedupe-execute-btn"
                    data-testid="brain-dedupe-link-evidence-btn"
                    disabled={!executable || executingProposalId === proposal.proposal_id}
                    onClick={() => onExecuteLink(proposal.proposal_id)}
                  >
                    {executingProposalId === proposal.proposal_id
                      ? "Linking duplicate evidence…"
                      : "Link duplicate evidence"}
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
