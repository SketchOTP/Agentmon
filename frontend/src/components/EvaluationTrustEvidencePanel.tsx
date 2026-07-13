"use client";

import type { ProviderEvaluatorConfidenceEvidenceResponse } from "@/lib/api";

type EvaluationTrustEvidencePanelProps = {
  data: ProviderEvaluatorConfidenceEvidenceResponse | null;
  loading?: boolean;
  error?: string | null;
};

export default function EvaluationTrustEvidencePanel({
  data,
  loading = false,
  error = null,
}: EvaluationTrustEvidencePanelProps) {
  if (loading) {
    return (
      <section
        className="evaluation-trust-panel"
        aria-label="Evaluation Trust Evidence"
        aria-busy="true"
        data-testid="evaluation-trust-evidence-panel"
      >
        <p className="evaluation-trust-loading" role="status">
          Loading evaluation trust evidence…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="evaluation-trust-panel evaluation-trust-panel--error"
        aria-label="Evaluation Trust Evidence"
        data-testid="evaluation-trust-evidence-panel"
      >
        <p className="evaluation-trust-error" role="status">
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
      className="evaluation-trust-panel"
      aria-label="Evaluation Trust Evidence"
      data-testid="evaluation-trust-evidence-panel"
    >
      <header className="evaluation-trust-head">
        <h3 className="evaluation-trust-title">Evaluation Trust Evidence</h3>
      </header>
      <p className="evaluation-trust-note" data-testid="evaluation-trust-note">
        {data.inspection_note}
      </p>

      <dl className="evaluation-trust-summary" data-testid="evaluation-trust-summary">
        <div>
          <dt>Evidence records</dt>
          <dd>{data.summary.evaluation_evidence_count}</dd>
        </div>
        <div>
          <dt>Missing confidence</dt>
          <dd>{data.summary.evaluations_missing_confidence_count}</dd>
        </div>
        <div>
          <dt>Legacy missing</dt>
          <dd>{data.summary.legacy_evaluation_missing_evidence_count}</dd>
        </div>
        <div>
          <dt>Golden eval missing linkage</dt>
          <dd>{data.summary.golden_eval_runs_missing_confidence_count}</dd>
        </div>
      </dl>

      <ul className="evaluation-trust-records" data-testid="evaluation-trust-records">
        {data.records.length === 0 ? (
          <li className="evaluation-trust-empty">No evaluation trust evidence records.</li>
        ) : (
          data.records.map((record) => (
            <li
              key={record.evidence_id}
              className="evaluation-trust-record"
              data-testid={`evaluation-trust-record-${record.evidence_id}`}
            >
              <div className="evaluation-trust-record-head">
                <strong>{record.evaluation_type}</strong>
                <span>{record.evaluation_id}</span>
              </div>
              <dl className="evaluation-trust-record-meta">
                <div>
                  <dt>Provider</dt>
                  <dd>{record.provider_id ?? "missing"}</dd>
                </div>
                <div>
                  <dt>Model</dt>
                  <dd>{record.model_name ?? record.model_id ?? "missing"}</dd>
                </div>
                <div>
                  <dt>Evaluator</dt>
                  <dd>{record.evaluator_agent_id ?? "missing"}</dd>
                </div>
                <div>
                  <dt>Reliability</dt>
                  <dd>{record.reliability_status ?? "missing"}</dd>
                </div>
                <div>
                  <dt>Calibration</dt>
                  <dd>{record.calibration_status ?? "missing"}</dd>
                </div>
                <div>
                  <dt>Schema validation</dt>
                  <dd>{record.schema_validation_status}</dd>
                </div>
                <div>
                  <dt>Structured output valid</dt>
                  <dd>{record.structured_output_valid ? "yes" : "no"}</dd>
                </div>
                <div>
                  <dt>Fallback used</dt>
                  <dd>{record.fallback_used ? "yes" : "no"}</dd>
                </div>
                <div>
                  <dt>Evidence source</dt>
                  <dd>{record.evidence_source}</dd>
                </div>
                {record.golden_eval_run_id ? (
                  <div>
                    <dt>Golden eval run</dt>
                    <dd>{record.golden_eval_run_id}</dd>
                  </div>
                ) : null}
                {record.legacy_status ? (
                  <div>
                    <dt>Legacy status</dt>
                    <dd>{record.legacy_status}</dd>
                  </div>
                ) : null}
                {record.missing_fields.length > 0 ? (
                  <div>
                    <dt>Missing fields</dt>
                    <dd>{record.missing_fields.join(", ")}</dd>
                  </div>
                ) : null}
              </dl>
            </li>
          ))
        )}
      </ul>
    </section>
  );
}
