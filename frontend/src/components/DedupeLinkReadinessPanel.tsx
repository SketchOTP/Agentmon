import type { DedupeLinkInfluenceReadinessResponse } from "@/lib/api";

type DedupeLinkReadinessPanelProps = {
  data: DedupeLinkInfluenceReadinessResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function labelClass(label: string): string {
  return `dedupe-readiness-label dedupe-readiness-label--${label}`;
}

function formatLinkType(linkType: string): string {
  return linkType.replace(/_/g, " ").toLowerCase();
}

export default function DedupeLinkReadinessPanel({
  data,
  loading = false,
  error = null,
  compact = false,
}: DedupeLinkReadinessPanelProps) {
  if (loading) {
    return (
      <section
        className="dedupe-readiness-panel"
        aria-label="Dedupe Link Readiness"
        aria-busy="true"
        data-testid="dedupe-link-readiness-panel"
      >
        <p className="dedupe-readiness-loading" role="status">
          Inspecting dedupe link readiness…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="dedupe-readiness-panel dedupe-readiness-panel--error"
        aria-label="Dedupe Link Readiness"
        data-testid="dedupe-link-readiness-panel"
      >
        <p className="dedupe-readiness-error" role="status">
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
      className={`dedupe-readiness-panel${compact ? " dedupe-readiness-panel--compact" : ""}`}
      aria-label="Dedupe Link Readiness"
      data-testid="dedupe-link-readiness-panel"
    >
      <header className="dedupe-readiness-head">
        <h3 className="dedupe-readiness-title">Dedupe Link Readiness</h3>
        <span className="dedupe-readiness-overall" data-testid="dedupe-link-readiness-overall">
          {data.overall_status}
        </span>
      </header>
      <p className="dedupe-readiness-note" data-testid="dedupe-link-readiness-influence-note">
        Readiness influence: visible only. Allowed future influence: Brain Health scoring /
        proposal severity. Forbidden current influence: move selection / archive / merge /
        lifecycle mutation.
      </p>

      {data.missing_signals.length > 0 ? (
        <p className="dedupe-readiness-muted" data-testid="dedupe-link-readiness-missing-signals">
          missing signals: {data.missing_signals.join(", ")}
        </p>
      ) : null}

      {data.items.length === 0 ? (
        <p className="dedupe-readiness-muted" data-testid="dedupe-link-readiness-empty">
          No dedupe links to evaluate within current bounds.
        </p>
      ) : (
        <ul className="dedupe-readiness-list">
          {data.items.map((item) => (
            <li
              key={item.readiness_id}
              className="dedupe-readiness-item"
              data-testid={`dedupe-link-readiness-item-${item.link_type}`}
            >
              <div className="dedupe-readiness-item-head">
                <span className="dedupe-readiness-type">{formatLinkType(item.link_type)}</span>
                <span
                  className={labelClass(item.readiness_label)}
                  data-testid="dedupe-link-readiness-item-label"
                >
                  {item.readiness_label}
                </span>
                <span className="dedupe-readiness-confidence" data-testid="dedupe-link-readiness-item-confidence">
                  confidence {item.confidence.toFixed(2)}
                </span>
              </div>

              <p className="dedupe-readiness-pair" data-testid="dedupe-link-readiness-candidate-refs">
                {item.candidate_refs
                  .map((ref) => `${ref.label ?? ref.id} (${ref.type})`)
                  .join(" ↔ ")}
              </p>

              <p className="dedupe-readiness-future" data-testid="dedupe-link-readiness-allowed-future">
                <span className="dedupe-readiness-future-tag">future-only</span>
                {item.allowed_future_influences.length > 0
                  ? ` allowed later: ${item.allowed_future_influences.join(", ")}`
                  : " no future influence permitted yet"}
              </p>

              {item.blocking_reasons.length > 0 ? (
                <ul
                  className="dedupe-readiness-blocking"
                  data-testid="dedupe-link-readiness-blocking-reasons"
                >
                  {item.blocking_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
