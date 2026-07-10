import type { EvolutionReadinessResponse, EvolutionReviewResponse } from "@/lib/api";

type EvolutionGovernancePanelProps = {
  readiness: EvolutionReadinessResponse | null;
  review: EvolutionReviewResponse | null;
  loading?: boolean;
  error?: string | null;
  onReview?: () => void;
  reviewing?: boolean;
  compact?: boolean;
};

function formatLabel(label: string): string {
  return label.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

function governanceStatusFromReadiness(readiness: EvolutionReadinessResponse): string {
  if (readiness.blocking_reasons.length > 0 || readiness.readiness_label === "blocked") {
    return "Blocked";
  }
  if (readiness.readiness_label === "near_evolution") {
    return "Ready to evolve";
  }
  return "Needs more evidence";
}

export default function EvolutionGovernancePanel({
  readiness,
  review,
  loading = false,
  error = null,
  onReview,
  reviewing = false,
  compact = false,
}: EvolutionGovernancePanelProps) {
  if (loading) {
    return (
      <section
        className="evolution-governance-panel"
        aria-label="Evolution governance"
        aria-busy="true"
        data-testid="evolution-governance-panel"
      >
        <p className="evolution-governance-loading" role="status">
          Loading evolution governance…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="evolution-governance-panel evolution-governance-panel--error"
        aria-label="Evolution governance"
        data-testid="evolution-governance-panel"
      >
        <p className="evolution-governance-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!readiness) {
    return null;
  }

  const governanceStatus = governanceStatusFromReadiness(readiness);

  return (
    <section
      className={`evolution-governance-panel${compact ? " evolution-governance-panel--compact" : ""}`}
      aria-label="Evolution governance inspection"
      data-testid="evolution-governance-panel"
    >
      <h3 className="evolution-governance-title">Evolution governance</h3>
      <p className="evolution-governance-status" data-testid="evolution-governance-status">
        Evolution governance: <strong>{governanceStatus}</strong>
      </p>
      <p className="evolution-governance-stage" data-testid="evolution-governance-current-stage">
        Current stage: <strong>{review?.current_stage ?? readiness.current_stage}</strong>
      </p>
      {readiness.candidate_next_stage ? (
        <p className="evolution-governance-next" data-testid="evolution-governance-next-stage">
          Candidate next stage: <strong>{readiness.candidate_next_stage}</strong>
        </p>
      ) : null}
      {review?.evolved && review.previous_stage && review.new_stage ? (
        <p className="evolution-governance-achieved" data-testid="evolution-governance-achieved">
          Evolution achieved: {review.previous_stage} → {review.new_stage}
        </p>
      ) : null}
      {review?.avatar_update_note ? (
        <p className="evolution-governance-avatar-note" data-testid="evolution-governance-avatar-note">
          {review.avatar_update_note}
        </p>
      ) : null}
      {!compact && review?.inspection_note ? (
        <p className="evolution-governance-note">{review.inspection_note}</p>
      ) : null}
      {onReview ? (
        <button
          type="button"
          className="evolution-governance-review-btn"
          data-testid="evolution-governance-review-btn"
          onClick={onReview}
          disabled={reviewing}
        >
          {reviewing ? "Running governance review…" : "Run governance review"}
        </button>
      ) : null}
      {!compact ? (
        <p className="evolution-governance-readiness-label" data-testid="evolution-readiness-label">
          Readiness: {formatLabel(readiness.readiness_label)}
        </p>
      ) : null}
    </section>
  );
}
