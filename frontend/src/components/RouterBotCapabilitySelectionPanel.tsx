"use client";

import { useCallback, useState } from "react";

import {
  type RouterBotCapabilityComparisonDetail,
  fetchRouterBotCapabilityComparisons,
  startRouterBotCapabilityComparison,
} from "@/lib/api";

type Props = {
  data: { comparisons: RouterBotCapabilityComparisonDetail[]; total: number } | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
};

function pct(value: number | undefined): string {
  if (value === undefined || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

export default function RouterBotCapabilitySelectionPanel({
  data,
  loading,
  error,
  onRefresh,
}: Props) {
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const latest = data?.comparisons?.[0] ?? null;

  const onStartComparison = useCallback(async () => {
    setStarting(true);
    setStartError(null);
    try {
      await startRouterBotCapabilityComparison({
        request_id: `operator-routerbot-${Date.now()}`,
        run_confirmation: false,
      });
      onRefresh();
    } catch (err) {
      setStartError(err instanceof Error ? err.message : "comparison failed");
    } finally {
      setStarting(false);
    }
  }, [onRefresh]);

  return (
    <article className="summary-panel" data-testid="routerbot-capability-selection-panel">
      <h3>RouterBot Capability Selection</h3>
      <p className="summary-panel-note" data-testid="routerbot-routing-note">
        RouterBot is primary. LM Studio is final fallback. Global AgentMon routing is unchanged.
      </p>

      <dl className="summary-trait-grid">
        <div>
          <dt>RouterBot health</dt>
          <dd data-testid="routerbot-health">
            {String(latest?.routerbot_health?.health_status ?? "—")}
          </dd>
        </div>
        <div>
          <dt>Baseline model</dt>
          <dd data-testid="routerbot-baseline">{latest?.baseline_model ?? "—"}</dd>
        </div>
        <div>
          <dt>Decision</dt>
          <dd data-testid="routerbot-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Confirmation</dt>
          <dd data-testid="routerbot-confirmation">
            {latest?.confirmation_decision || "—"}
          </dd>
        </div>
        <div>
          <dt>Circuit</dt>
          <dd data-testid="routerbot-circuit">
            {String(latest?.circuit_state?.state ?? "—")}
          </dd>
        </div>
        <div>
          <dt>LM Studio failsafe</dt>
          <dd data-testid="routerbot-lm-failsafe">
            {latest?.lm_studio_failsafe?.healthy ? "healthy" : "unavailable"}
          </dd>
        </div>
        <div>
          <dt>Estimated cost</dt>
          <dd data-testid="routerbot-cost">{latest?.estimated_total_cost ?? "—"}</dd>
        </div>
      </dl>

      {latest?.candidates?.length ? (
        <div className="summary-subsection" data-testid="routerbot-candidates">
          <h4>Candidates</h4>
          <ul>
            {latest.candidates.map((c) => (
              <li key={c.candidate_id} data-testid={`routerbot-candidate-${c.route}`}>
                <span data-testid={`routerbot-candidate-route-${c.route}`}>{c.route}</span>
                {" — requested "}
                <span data-testid={`routerbot-requested-model-${c.route}`}>
                  {c.requested_model_id || c.route}
                </span>
                {" / resolved "}
                <span data-testid={`routerbot-resolved-model-${c.route}`}>
                  {c.resolved_model_id || c.route}
                </span>
                {" — "}
                <span data-testid={`routerbot-eligibility-${c.route}`}>{c.eligibility}</span>
                {c.metrics?.trusted_success_ratio !== undefined ? (
                  <>
                    {" — success "}
                    <span data-testid={`routerbot-success-rate-${c.route}`}>
                      {pct(c.metrics.trusted_success_ratio)}
                    </span>
                  </>
                ) : null}
                {c.metrics?.response_mode_correct_rate !== undefined ? (
                  <>
                    {" — contract "}
                    <span data-testid={`routerbot-contract-rate-${c.route}`}>
                      {pct(c.metrics.response_mode_correct_rate)}
                    </span>
                  </>
                ) : null}
                {c.metrics?.evaluator_shape_rate !== undefined ? (
                  <>
                    {" — evaluator-shape "}
                    <span data-testid={`routerbot-evaluator-shape-rate-${c.route}`}>
                      {pct(c.metrics.evaluator_shape_rate)}
                    </span>
                  </>
                ) : null}
                {c.metrics?.critical_truth_failures !== undefined ? (
                  <>
                    {" — truth failures "}
                    <span data-testid={`routerbot-truth-failures-${c.route}`}>
                      {c.metrics.critical_truth_failures}
                    </span>
                  </>
                ) : null}
                {c.metrics?.paired_win_rate_excluding_ties !== undefined ? (
                  <>
                    {" — paired win "}
                    <span data-testid={`routerbot-paired-win-rate-${c.route}`}>
                      {pct(c.metrics.paired_win_rate_excluding_ties)}
                    </span>
                  </>
                ) : null}
                {c.metrics?.median_latency !== undefined ? (
                  <>
                    {" — latency "}
                    <span data-testid={`routerbot-latency-${c.route}`}>
                      {c.metrics.median_latency}ms
                    </span>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {latest?.authorization ? (
        <div className="summary-subsection" data-testid="routerbot-authorization">
          <h4>Remediation authorization</h4>
          <p data-testid="routerbot-authorization-scope">
            {latest.authorization.status} — {latest.authorization.scope} — route{" "}
            {latest.authorization.route}
          </p>
          <p data-testid="routerbot-fallback-order">
            Fallback: {(latest.fallback_order ?? []).join(" → ")}
          </p>
        </div>
      ) : null}

      {loading ? <p>Loading RouterBot comparison evidence…</p> : null}
      {error ? <p role="alert">{error}</p> : null}
      {startError ? <p role="alert">{startError}</p> : null}

      <div className="summary-panel-actions">
        <button
          type="button"
          className="summary-action-button"
          data-testid="routerbot-start-comparison"
          disabled={starting}
          onClick={() => void onStartComparison()}
        >
          {starting ? "Running comparison…" : "Run shadow comparison"}
        </button>
        <button type="button" className="summary-action-button secondary" onClick={onRefresh}>
          Refresh
        </button>
      </div>
    </article>
  );
}
