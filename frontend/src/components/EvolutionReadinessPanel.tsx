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
  const brainHealth = readiness.brain_health;
  const goldenEval = readiness.golden_eval;
  const taskConfidence = readiness.task_performance_confidence;
  const truthConfidence = readiness.truth_audit_confidence;
  const domainBadgeEvidence = readiness.domain_badge_evidence;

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
      {brainHealth ? (
        <div
          className="evolution-readiness-brain-health"
          data-testid="evolution-readiness-brain-health"
        >
          <p data-testid="evolution-readiness-brain-health-gate">
            Brain Health gate: <strong>{formatLabel(brainHealth.gate_status)}</strong>
            {brainHealth.source_status ? (
              <>
                {" "}
                (source: <span data-testid="evolution-readiness-brain-health-source">{brainHealth.source_status}</span>)
              </>
            ) : null}
          </p>
          <p data-testid="evolution-readiness-brain-health-required">
            Required: {brainHealth.required ? "yes" : "no"} · Satisfied:{" "}
            {brainHealth.satisfied ? "yes" : "no"}
          </p>
          {brainHealth.blocking_reasons.length > 0 ? (
            <p data-testid="evolution-readiness-brain-health-blocking">
              Brain Health blocking: {brainHealth.blocking_reasons.join("; ")}
            </p>
          ) : null}
          {brainHealth.warnings.length > 0 ? (
            <p data-testid="evolution-readiness-brain-health-warnings">
              Brain Health warnings: {brainHealth.warnings.join("; ")}
            </p>
          ) : null}
          {brainHealth.excluded_categories.length > 0 && !compact ? (
            <p data-testid="evolution-readiness-brain-health-excluded">
              Excluded circular categories:{" "}
              {brainHealth.excluded_categories.map((item) => item.category).join(", ")}
            </p>
          ) : null}
          {brainHealth.source_fingerprint ? (
            <p data-testid="evolution-readiness-brain-health-fingerprint">
              Source fingerprint: {brainHealth.source_fingerprint}
            </p>
          ) : null}
        </div>
      ) : null}
      {goldenEval ? (
        <div
          className="evolution-readiness-golden-eval"
          data-testid="evolution-readiness-golden-eval"
        >
          <p data-testid="evolution-readiness-golden-eval-gate">
            Golden Eval gate: <strong>{formatLabel(goldenEval.gate_status)}</strong>
            {goldenEval.selected_run_id ? (
              <>
                {" "}
                (run:{" "}
                <span data-testid="evolution-readiness-golden-eval-run">
                  {goldenEval.selected_run_id}
                </span>
                )
              </>
            ) : null}
          </p>
          <p data-testid="evolution-readiness-golden-eval-required">
            Required: {goldenEval.required ? "yes" : "no"} · Satisfied:{" "}
            {goldenEval.satisfied ? "yes" : "no"}
          </p>
          {goldenEval.score != null ? (
            <p data-testid="evolution-readiness-golden-eval-score">
              Score: {goldenEval.score}% · Samples: {goldenEval.sample_count ?? "—"} · Fresh:{" "}
              {goldenEval.fresh ? "yes" : "no"}
            </p>
          ) : null}
          {goldenEval.reliability_status ? (
            <p data-testid="evolution-readiness-golden-eval-reliability">
              Reliability: {goldenEval.reliability_status}
              {goldenEval.calibration_status
                ? ` · Calibration: ${goldenEval.calibration_status}`
                : ""}
            </p>
          ) : null}
          {goldenEval.failed_required_domains.length > 0 ? (
            <p data-testid="evolution-readiness-golden-eval-domains">
              Failed required domains: {goldenEval.failed_required_domains.join(", ")}
            </p>
          ) : null}
          {goldenEval.blocking_reasons.length > 0 ? (
            <p data-testid="evolution-readiness-golden-eval-blocking">
              Golden Eval blocking: {goldenEval.blocking_reasons.join("; ")}
            </p>
          ) : null}
          {goldenEval.source_fingerprint ? (
            <p data-testid="evolution-readiness-golden-eval-fingerprint">
              Source fingerprint: {goldenEval.source_fingerprint}
            </p>
          ) : null}
          {goldenEval.confidence ? (
            <div
              className="evolution-readiness-golden-eval-confidence"
              data-testid="evolution-readiness-golden-eval-confidence"
            >
              <p data-testid="evolution-readiness-golden-eval-confidence-decision">
                Confidence: <strong>{formatLabel(goldenEval.confidence.decision)}</strong>
                {goldenEval.confidence.evidence_id ? (
                  <>
                    {" "}
                    (PECE:{" "}
                    <span data-testid="evolution-readiness-golden-eval-pece-id">
                      {goldenEval.confidence.evidence_id}
                    </span>
                    )
                  </>
                ) : null}
              </p>
              {goldenEval.confidence.provider_id || goldenEval.confidence.model_name ? (
                <p data-testid="evolution-readiness-golden-eval-confidence-provenance">
                  Provider: {goldenEval.confidence.provider_id ?? "missing"} · Model:{" "}
                  {goldenEval.confidence.model_name ?? goldenEval.confidence.model_id ?? "missing"} ·
                  Evaluator: {goldenEval.confidence.evaluator_agent_id ?? "missing"}
                </p>
              ) : null}
              {goldenEval.confidence.fallback_used || (goldenEval.confidence.retry_count ?? 0) > 0 ? (
                <p data-testid="evolution-readiness-golden-eval-confidence-fallback">
                  Fallback: {goldenEval.confidence.fallback_used ? "yes" : "no"} · Retries:{" "}
                  {goldenEval.confidence.retry_count ?? 0}
                </p>
              ) : null}
              {goldenEval.confidence.missing_fields.length > 0 ? (
                <p data-testid="evolution-readiness-golden-eval-confidence-missing">
                  Missing fields: {goldenEval.confidence.missing_fields.join(", ")}
                </p>
              ) : null}
              {goldenEval.confidence.blocking_reasons.length > 0 ? (
                <p data-testid="evolution-readiness-golden-eval-confidence-blocking">
                  Confidence blocking: {goldenEval.confidence.blocking_reasons.join("; ")}
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
      {taskConfidence ? (
        <div
          className="evolution-readiness-task-confidence"
          data-testid="evolution-readiness-task-confidence"
        >
          <p data-testid="evolution-readiness-task-confidence-decision">
            Task Performance Trust: <strong>{formatLabel(taskConfidence.decision)}</strong>
          </p>
          <p data-testid="evolution-readiness-task-confidence-counts">
            Selected: {taskConfidence.selected_evaluation_count} · Trusted:{" "}
            {taskConfidence.trusted_evaluation_count} · Missing/untrusted:{" "}
            {taskConfidence.missing_evidence_count + taskConfidence.untrusted_evaluation_count}
          </p>
          <p data-testid="evolution-readiness-task-confidence-coverage">
            Coverage: {(taskConfidence.trusted_coverage_ratio * 100).toFixed(0)}% (min{" "}
            {(taskConfidence.minimum_trusted_coverage_ratio * 100).toFixed(0)}%)
          </p>
          {taskConfidence.legacy_missing_count > 0 ? (
            <p data-testid="evolution-readiness-task-confidence-legacy">
              Legacy missing evidence: {taskConfidence.legacy_missing_count}
            </p>
          ) : null}
          {taskConfidence.records[0]?.provider_id ? (
            <p data-testid="evolution-readiness-task-confidence-provenance">
              Provider: {String(taskConfidence.records[0].provider_id)} · Model:{" "}
              {String(taskConfidence.records[0].model_id ?? "missing")} · Evaluator:{" "}
              {String(taskConfidence.records[0].evaluator_agent_id ?? "missing")}
            </p>
          ) : null}
          {taskConfidence.blocking_reasons.length > 0 ? (
            <p data-testid="evolution-readiness-task-confidence-blocking">
              Task trust blocking: {taskConfidence.blocking_reasons.join("; ")}
            </p>
          ) : null}
        </div>
      ) : null}
      {truthConfidence ? (
        <div
          className="evolution-readiness-truth-confidence"
          data-testid="evolution-readiness-truth-confidence"
        >
          <p data-testid="evolution-readiness-truth-confidence-decision">
            Truth Audit Trust: <strong>{formatLabel(truthConfidence.decision)}</strong>
          </p>
          <p data-testid="evolution-readiness-truth-confidence-counts">
            Selected: {truthConfidence.selected_audit_count} · Trusted:{" "}
            {truthConfidence.trusted_audit_count}
          </p>
          <p data-testid="evolution-readiness-truth-confidence-critical">
            Trusted critical failures: {truthConfidence.trusted_critical_failure_count} ·
            Untrusted critical claims: {truthConfidence.untrusted_critical_claim_count}
          </p>
          <p data-testid="evolution-readiness-truth-confidence-coverage">
            Coverage: {(truthConfidence.trusted_coverage_ratio * 100).toFixed(0)}%
          </p>
          {truthConfidence.legacy_missing_count > 0 ? (
            <p data-testid="evolution-readiness-truth-confidence-legacy">
              Legacy missing evidence: {truthConfidence.legacy_missing_count}
            </p>
          ) : null}
          {truthConfidence.blocking_reasons.length > 0 ? (
            <p data-testid="evolution-readiness-truth-confidence-blocking">
              Truth trust blocking: {truthConfidence.blocking_reasons.join("; ")}
            </p>
          ) : null}
        </div>
      ) : null}
      {domainBadgeEvidence ? (
        <div
          className="evolution-readiness-domain-badge"
          data-testid="evolution-readiness-domain-badge"
        >
          <p data-testid="evolution-readiness-domain-badge-decision">
            Domain Badge Evidence: <strong>{formatLabel(domainBadgeEvidence.decision)}</strong>
          </p>
          <p data-testid="evolution-readiness-domain-badge-required">
            Required: {domainBadgeEvidence.required ? "yes" : "no"} · Satisfied:{" "}
            {domainBadgeEvidence.satisfied ? "yes" : "no"}
          </p>
          <p data-testid="evolution-readiness-domain-badge-counts">
            Required count: {domainBadgeEvidence.required_badge_count} · Qualifying:{" "}
            {domainBadgeEvidence.qualifying_badge_count} · Selected:{" "}
            {domainBadgeEvidence.selected_badge_count}
          </p>
          {domainBadgeEvidence.required_domains.length > 0 ? (
            <p data-testid="evolution-readiness-domain-badge-required-domains">
              Required domains: {domainBadgeEvidence.required_domains.join(", ")}
            </p>
          ) : null}
          {domainBadgeEvidence.qualifying_domains.length > 0 ? (
            <p data-testid="evolution-readiness-domain-badge-qualifying-domains">
              Qualifying domains: {domainBadgeEvidence.qualifying_domains.join(", ")}
            </p>
          ) : null}
          {!domainBadgeEvidence.required ? (
            <p data-testid="evolution-readiness-domain-badge-not-required">
              Domain badges not required at current stage.
            </p>
          ) : null}
          {domainBadgeEvidence.blocking_reasons.length > 0 ? (
            <p data-testid="evolution-readiness-domain-badge-blocking">
              Domain badge blocking: {domainBadgeEvidence.blocking_reasons.join("; ")}
            </p>
          ) : null}
          {domainBadgeEvidence.badges.length > 0 && !compact ? (
            <ul
              className="evolution-readiness-domain-badge-list"
              data-testid="evolution-readiness-domain-badge-list"
            >
              {domainBadgeEvidence.badges.map((badge) => (
                <li
                  key={`${badge.badge_id ?? "unknown"}-${badge.award_event_id ?? badge.source_fingerprint ?? "row"}`}
                  data-testid={`evolution-readiness-domain-badge-item-${badge.badge_id ?? "unknown"}`}
                >
                  <span data-testid="evolution-readiness-domain-badge-exists">
                    {badge.sqlite_present || badge.kuzu_present ? "exists" : "missing"}
                  </span>
                  {" · "}
                  <span data-testid="evolution-readiness-domain-badge-qualifies">
                    {badge.qualifies_for_evolution ? "qualifies" : "does not qualify"}
                  </span>
                  {" · "}
                  <span data-testid="evolution-readiness-domain-badge-classification">
                    {formatLabel(badge.classification)}
                  </span>
                  {badge.domain ? (
                    <>
                      {" · domain: "}
                      <span data-testid="evolution-readiness-domain-badge-domain">{badge.domain}</span>
                    </>
                  ) : null}
                  {badge.golden_eval.run_id ? (
                    <>
                      {" · GE: "}
                      <span data-testid="evolution-readiness-domain-badge-ge-run">
                        {badge.golden_eval.run_id}
                      </span>
                    </>
                  ) : null}
                  {badge.golden_eval.confidence_evidence_id ? (
                    <>
                      {" · PECE: "}
                      <span data-testid="evolution-readiness-domain-badge-pece">
                        {badge.golden_eval.confidence_evidence_id}
                      </span>
                    </>
                  ) : null}
                  {badge.kuzu_consistent === false ? (
                    <span data-testid="evolution-readiness-domain-badge-inconsistent">
                      {" · sqlite/kuzu inconsistent"}
                    </span>
                  ) : badge.sqlite_present && badge.kuzu_present ? (
                    <span data-testid="evolution-readiness-domain-badge-consistent">
                      {" · sqlite/kuzu consistent"}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          {domainBadgeEvidence.source_fingerprint ? (
            <p data-testid="evolution-readiness-domain-badge-fingerprint">
              Source fingerprint: {domainBadgeEvidence.source_fingerprint}
            </p>
          ) : null}
        </div>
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
