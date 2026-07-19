import type { AvatarEvolutionGenomeReviewResponse } from "@/lib/api";

type AvatarEvolutionGenomePanelProps = {
  review: AvatarEvolutionGenomeReviewResponse | null;
  loading?: boolean;
  error?: string | null;
  onReview?: () => void;
  reviewing?: boolean;
  compact?: boolean;
};

export default function AvatarEvolutionGenomePanel({
  review,
  loading = false,
  error = null,
  onReview,
  reviewing = false,
  compact = false,
}: AvatarEvolutionGenomePanelProps) {
  if (loading) {
    return (
      <section
        className="avatar-evolution-genome-panel"
        aria-label="Avatar evolution genome"
        aria-busy="true"
        data-testid="avatar-evolution-genome-panel"
      >
        <p className="avatar-evolution-genome-loading" role="status">
          Loading avatar genome evolution…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="avatar-evolution-genome-panel avatar-evolution-genome-panel--error"
        aria-label="Avatar evolution genome"
        data-testid="avatar-evolution-genome-panel"
      >
        <p className="avatar-evolution-genome-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  return (
    <section
      className={`avatar-evolution-genome-panel${compact ? " avatar-evolution-genome-panel--compact" : ""}`}
      aria-label="Avatar evolution genome inspection"
      data-testid="avatar-evolution-genome-panel"
    >
      <h3 className="avatar-evolution-genome-title">Avatar genome evolution</h3>
      {review?.mutated || review?.decision === "already_mutated" ? (
        <p
          className="avatar-evolution-genome-updated"
          data-testid="avatar-evolution-genome-updated"
        >
          Avatar genome updated from evolution.
        </p>
      ) : null}
      <p
        className="avatar-evolution-genome-pending"
        data-testid="avatar-evolution-genome-pending"
      >
        {review?.image_generation_note ??
          "Image regeneration pending future directive."}
      </p>
      {review?.new_stage ? (
        <p className="avatar-evolution-genome-stage" data-testid="avatar-evolution-genome-stage">
          Evolution stage: <strong>{review.new_stage}</strong>
        </p>
      ) : null}
      {review?.genome_version ? (
        <p className="avatar-evolution-genome-version" data-testid="avatar-evolution-genome-version">
          Genome version: <strong>{review.genome_version}</strong>
        </p>
      ) : null}
      {review?.inspection_note && !compact ? (
        <p className="avatar-evolution-genome-note">{review.inspection_note}</p>
      ) : null}
      {onReview ? (
        <button
          type="button"
          className="avatar-evolution-genome-review-btn"
          data-testid="avatar-evolution-genome-review-btn"
          onClick={onReview}
          disabled={reviewing}
        >
          {reviewing ? "Reviewing genome mutation…" : "Review avatar genome evolution"}
        </button>
      ) : null}
    </section>
  );
}
