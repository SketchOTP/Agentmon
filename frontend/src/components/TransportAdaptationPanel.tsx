"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type TransportAdaptationComparisonDetail,
  fetchTransportAdaptationComparisons,
} from "@/lib/api";

function pct(value: number | undefined | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

export default function TransportAdaptationPanel() {
  const [comparisons, setComparisons] = useState<TransportAdaptationComparisonDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const cmp = await fetchTransportAdaptationComparisons({ limit: 5 });
      setComparisons(cmp.comparisons);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load transport adaptation");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = comparisons[0] ?? null;
  const metrics = latest?.metrics ?? {};
  const native = (metrics.native as Record<string, unknown> | undefined) ?? {};
  const adapted = (metrics.adapted as Record<string, unknown> | undefined) ?? {};
  const rejectionClasses =
    (adapted.rejection_classes as Record<string, number> | undefined) ?? {};
  const model = latest?.models?.[0];

  return (
    <article className="provider-card" data-testid="transport-adaptation-panel">
      <div className="provider-card-head">
        <h2>Transport Adaptation</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="ta-no-repair-notice">
        The adapter wraps valid payloads. It does not repair answers.
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? <p className="muted">Loading transport adaptation evidence…</p> : null}

      <dl className="provider-meta">
        <div>
          <dt>Adapter version</dt>
          <dd data-testid="ta-adapter-version">{latest?.adapter_version ?? "exact-transport-adapter-v1"}</dd>
        </div>
        <div>
          <dt>Provider / model</dt>
          <dd data-testid="ta-provider-model">
            {model ? `${model.route} (${model.role || "candidate"})` : "—"}
          </dd>
        </div>
        <div>
          <dt>Native envelope success</dt>
          <dd data-testid="ta-native-envelope-rate">{pct(native.native_envelope_valid_rate as number)}</dd>
        </div>
        <div>
          <dt>Valid bare payload count</dt>
          <dd data-testid="ta-adaptable-count">{String(adapted.adaptable_count ?? "—")}</dd>
        </div>
        <div>
          <dt>Adapted envelope rate</dt>
          <dd data-testid="ta-adapted-envelope-rate">{pct(adapted.adapted_envelope_valid_rate as number)}</dd>
        </div>
        <div>
          <dt>Schema-valid payload rate</dt>
          <dd data-testid="ta-schema-valid-rate">{pct(adapted.task_payload_valid_rate as number)}</dd>
        </div>
        <div>
          <dt>Semantic success</dt>
          <dd data-testid="ta-semantic-success">{pct(adapted.trusted_success_ratio as number)}</dd>
        </div>
        <div>
          <dt>Truth failures</dt>
          <dd data-testid="ta-truth-failures">{String(adapted.critical_truth_failures ?? "—")}</dd>
        </div>
        <div>
          <dt>Fields added</dt>
          <dd data-testid="ta-fields-added">{String(adapted.fields_added ?? 0)}</dd>
        </div>
        <div>
          <dt>Fields removed</dt>
          <dd data-testid="ta-fields-removed">{String(adapted.fields_removed ?? 0)}</dd>
        </div>
        <div>
          <dt>Values changed</dt>
          <dd data-testid="ta-values-changed">{String(adapted.values_changed ?? 0)}</dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="ta-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        {latest?.original_recorded_decision ? (
          <div>
            <dt>Original recorded decision</dt>
            <dd data-testid="ta-original-decision">{latest.original_recorded_decision}</dd>
          </div>
        ) : null}
        {latest?.corrected_audited_decision ? (
          <div>
            <dt>Corrected audited decision</dt>
            <dd data-testid="ta-corrected-decision">{latest.corrected_audited_decision}</dd>
          </div>
        ) : null}
        {latest?.correction_reason ? (
          <div>
            <dt>Metric correction</dt>
            <dd data-testid="ta-correction-reason">{latest.correction_reason}</dd>
          </div>
        ) : null}
        {latest?.correction_timestamp ? (
          <div>
            <dt>Correction timestamp</dt>
            <dd data-testid="ta-correction-timestamp">{latest.correction_timestamp}</dd>
          </div>
        ) : null}
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="ta-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="ta-rejection-classes">
        <h3>Rejected payload classes</h3>
        <ul>
          {Object.keys(rejectionClasses).length === 0 ? (
            <li data-testid="ta-rejection-empty">—</li>
          ) : (
            Object.entries(rejectionClasses).map(([cls, count]) => (
              <li key={cls} data-testid={`ta-rejection-${cls}`}>
                {cls}: {count}
              </li>
            ))
          )}
        </ul>
      </div>

      <div className="summary-subsection" data-testid="ta-artifact-legend">
        <h3>Artifact distinctions</h3>
        <ul>
          <li data-testid="ta-legend-raw">Raw provider response</li>
          <li data-testid="ta-legend-adapted">Adapted envelope</li>
          <li data-testid="ta-legend-projected">Projected task payload</li>
          <li data-testid="ta-legend-correctness">Task correctness</li>
        </ul>
      </div>
    </article>
  );
}
