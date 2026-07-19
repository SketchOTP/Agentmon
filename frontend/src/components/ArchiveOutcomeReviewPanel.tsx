"use client";

import type { SkillArchiveOutcomeReviewsResponse } from "@/lib/api";

type ArchiveOutcomeReviewPanelProps = {
  data: SkillArchiveOutcomeReviewsResponse | null;
  loading?: boolean;
  error?: string | null;
  compact?: boolean;
};

function statusClass(status: string): string {
  return `archive-outcome-status archive-outcome-status--${status.replace(/_/g, "-")}`;
}

export default function ArchiveOutcomeReviewPanel({
  data,
  loading = false,
  error = null,
  compact = false,
}: ArchiveOutcomeReviewPanelProps) {
  if (loading) {
    return (
      <section
        className="archive-outcome-panel"
        aria-label="Archive Outcome Review"
        aria-busy="true"
        data-testid="archive-outcome-review-panel"
      >
        <p className="archive-outcome-loading" role="status">
          Reviewing archive outcomes…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="archive-outcome-panel archive-outcome-panel--error"
        aria-label="Archive Outcome Review"
        data-testid="archive-outcome-review-panel"
      >
        <p className="archive-outcome-error" role="status">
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
      className={`archive-outcome-panel${compact ? " archive-outcome-panel--compact" : ""}`}
      aria-label="Archive Outcome Review"
      data-testid="archive-outcome-review-panel"
    >
      <header className="archive-outcome-head">
        <h3 className="archive-outcome-title">Archive Outcome Review</h3>
        <span className={statusClass(data.overall_status)} data-testid="archive-outcome-overall">
          {data.overall_status}
        </span>
      </header>
      <p className="archive-outcome-note" data-testid="archive-outcome-note">
        Read-only integrity inspection across SQLite, tombstones, Kuzu projection, selector
        eligibility, and proposal reconciliation. No repair or retry controls.
      </p>

      {data.missing_signals.length > 0 ? (
        <p className="archive-outcome-muted" data-testid="archive-outcome-missing-signals">
          missing signals: {data.missing_signals.join(", ")}
        </p>
      ) : null}

      {data.reviews.length === 0 ? (
        <p className="archive-outcome-muted" data-testid="archive-outcome-empty">
          No executed archive outcomes to review within current bounds.
        </p>
      ) : (
        <ul className="archive-outcome-list">
          {data.reviews.map((review) => (
            <li
              key={review.review_id}
              className="archive-outcome-item"
              data-testid={`archive-outcome-review-${review.status}`}
            >
              <div className="archive-outcome-item-head">
                <span className={statusClass(review.status)} data-testid="archive-outcome-status">
                  {review.status}
                </span>
                <span className="archive-outcome-decision" data-testid="archive-outcome-decision">
                  decision: {review.execution_decision}
                </span>
              </div>

              <p className="archive-outcome-pair" data-testid="archive-outcome-candidate-retain">
                candidate: {review.candidate_skill.name} ({review.candidate_skill.id}) · status:{" "}
                {review.candidate_skill.current_status} → retain: {review.retain_skill.name} (
                {review.retain_skill.id}) · status: {review.retain_skill.current_status}
              </p>

              <p className="archive-outcome-muted" data-testid="archive-outcome-tombstone">
                tombstone:{" "}
                {review.evidence.tombstone_id ? review.evidence.tombstone_id : "missing"} · single
                tombstone check: {review.checks.single_tombstone_exists ? "pass" : "fail"}
              </p>

              <p className="archive-outcome-muted" data-testid="archive-outcome-kuzu">
                Kuzu SKILL_HAS_TOMBSTONE:{" "}
                {!review.evidence.kuzu_available
                  ? "limited — Kuzu unavailable"
                  : review.checks.kuzu_tombstone_link_exists
                    ? "present"
                    : "missing"}
                · SKILL_ARCHIVED_AS: unsupported
              </p>

              <p className="archive-outcome-muted" data-testid="archive-outcome-selector">
                selector exclusion:{" "}
                {review.checks.candidate_selector_ineligible ? "archived candidate ineligible" : "leak detected"}
                · retain not boosted: {review.checks.retain_skill_not_boosted ? "yes" : "no"}
              </p>

              <p className="archive-outcome-muted" data-testid="archive-outcome-proposal-state">
                proposal not re-executable: {review.checks.proposal_not_reexecutable ? "yes" : "no"}
              </p>

              {review.inconsistencies.length > 0 ? (
                <ul
                  className="archive-outcome-warnings"
                  data-testid="archive-outcome-inconsistencies"
                >
                  {review.inconsistencies.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              ) : null}

              {review.missing_signals.length > 0 ? (
                <p className="archive-outcome-muted" data-testid="archive-outcome-review-missing">
                  review missing signals: {review.missing_signals.join(", ")}
                </p>
              ) : null}

              <p className="archive-outcome-action" data-testid="archive-outcome-recommended-action">
                {review.recommended_action}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
