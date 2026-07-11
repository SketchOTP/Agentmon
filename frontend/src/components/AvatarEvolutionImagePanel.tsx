import type { AvatarEvolutionImageReviewResponse } from "@/lib/api";

type AvatarEvolutionImagePanelProps = {
  review: AvatarEvolutionImageReviewResponse | null;
  loading?: boolean;
  error?: string | null;
  onReview?: () => void;
  reviewing?: boolean;
  compact?: boolean;
};

export default function AvatarEvolutionImagePanel({
  review,
  loading = false,
  error = null,
  onReview,
  reviewing = false,
  compact = false,
}: AvatarEvolutionImagePanelProps) {
  if (loading) {
    return (
      <section
        className="avatar-evolution-image-panel"
        aria-label="Avatar evolution image"
        aria-busy="true"
        data-testid="avatar-evolution-image-panel"
      >
        <p className="avatar-evolution-image-loading" role="status">
          Loading avatar image evolution…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="avatar-evolution-image-panel avatar-evolution-image-panel--error"
        aria-label="Avatar evolution image"
        data-testid="avatar-evolution-image-panel"
      >
        <p className="avatar-evolution-image-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  const showGenerated =
    review?.decision === "generated" ||
    (review?.decision === "already_generated" && review.status === "generated");
  const showPromptReady =
    review?.decision === "prompt_ready" ||
    review?.status === "pending_manual_image";

  return (
    <section
      className={`avatar-evolution-image-panel${compact ? " avatar-evolution-image-panel--compact" : ""}`}
      aria-label="Avatar evolution image inspection"
      data-testid="avatar-evolution-image-panel"
    >
      <h3 className="avatar-evolution-image-title">Avatar image evolution</h3>
      {showGenerated ? (
        <p
          className="avatar-evolution-image-generated"
          data-testid="avatar-evolution-image-generated"
        >
          Evolved avatar image generated.
        </p>
      ) : null}
      {showPromptReady ? (
        <p
          className="avatar-evolution-image-prompt-ready"
          data-testid="avatar-evolution-image-prompt-ready"
        >
          Evolved avatar prompt ready for manual image generation.
        </p>
      ) : null}
      {review?.inspection_note && !compact ? (
        <p className="avatar-evolution-image-note">{review.inspection_note}</p>
      ) : null}
      {onReview ? (
        <button
          type="button"
          className="avatar-evolution-image-review-btn"
          data-testid="avatar-evolution-image-review-btn"
          onClick={onReview}
          disabled={reviewing}
        >
          {reviewing ? "Generating evolution image…" : "Review avatar evolution image"}
        </button>
      ) : null}
    </section>
  );
}
