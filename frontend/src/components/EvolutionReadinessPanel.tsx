import type { EvolutionReadinessResponse } from "@/lib/api";

type EvolutionReadinessPanelProps = {
  readiness: EvolutionReadinessResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function formatLabel(label: string): string {
  return label.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

export default function EvolutionReadinessPanel({
  readiness,
  loading = false,
  error = null,
  compact = false,
}: EvolutionReadinessPanelProps) {
  if (loading) {
    return (
      <section
        className="evolution-readiness-panel"
        aria-label="Evolution readiness"
        aria-busy="true"
        data-testid="evolution-readiness-panel"
      >
        <p className="evolution-readiness-loading" role="status">
          Loading evolution readiness…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="evolution-readiness-panel evolution-readiness-panel--error"
        aria-label="Evolution readiness"
        data-testid="evolution-readiness-panel"
      >
        <p className="evolution-readiness-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!readiness) {
    return null;
  }

  const metPreview = readiness.met_requirements.slice(0, compact ? 2 : 4);
  const missingPreview = readiness.missing_requirements.slice(0, compact ? 2 : 4);
  const blockedPreview = readiness.blocking_reasons.slice(0, compact ? 1 : 3);

  return (
    <section
      className={`evolution-readiness-panel${compact ? " evolution-readiness-panel--compact" : ""}`}
      aria-label="Evolution readiness inspection"
      data-testid="evolution-readiness-panel"
    >
      <div className="evolution-readiness-head">
        <h3 className="evolution-readiness-title">Evolution readiness</h3>
        <span className="evolution-readiness-label" data-testid="evolution-readiness-label">
          {formatLabel(readiness.readiness_label)}
        </span>
      </div>
      {readiness.candidate_next_stage ? (
        <p className="evolution-readiness-next" data-testid="evolution-readiness-next-stage">
          Next candidate stage: <strong>{readiness.candidate_next_stage}</strong>
        </p>
      ) : null}
      {metPreview.length > 0 ? (
        <p className="evolution-readiness-met" data-testid="evolution-readiness-met">
          Met: {metPreview.join("; ")}
        </p>
      ) : null}
      {missingPreview.length > 0 ? (
        <p className="evolution-readiness-missing" data-testid="evolution-readiness-missing">
          Missing: {missingPreview.join("; ")}
        </p>
      ) : null}
      {blockedPreview.length > 0 ? (
        <p className="evolution-readiness-blocked" data-testid="evolution-readiness-blocked">
          Blocked: {blockedPreview.join("; ")}
        </p>
      ) : null}
      {readiness.missing_signals.length > 0 && !compact ? (
        <p className="evolution-readiness-signals" data-testid="evolution-readiness-missing-signals">
          Missing signals: {readiness.missing_signals.join(", ")}
        </p>
      ) : null}
      <p className="evolution-readiness-note">{readiness.inspection_note}</p>
    </section>
  );
}
