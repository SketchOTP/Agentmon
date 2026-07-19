"use client";

import { useCallback, useState } from "react";

import {
  type GoldenEvalRunDetail,
  fetchGoldenEvalRuns,
  runGovernedGoldenEval,
} from "@/lib/api";

type Props = {
  data: { runs: GoldenEvalRunDetail[]; total: number } | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
};

function formatLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replaceAll("_", " ");
}

export default function GoldenEvalRunsPanel({ data, loading, error, onRefresh }: Props) {
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [lastDecision, setLastDecision] = useState<string | null>(null);

  const latest = data?.runs?.[0] ?? null;

  const onGovernedRun = useCallback(async () => {
    setRunning(true);
    setRunError(null);
    setLastDecision(null);
    try {
      const result = await runGovernedGoldenEval({
        suite_id: "core-specialist",
        suite_version: "1",
        execution_request_id: `operator-${Date.now()}`,
        request_reason: "operator governed golden eval",
      });
      setLastDecision(result.governance_decision ?? result.run_status ?? null);
      onRefresh();
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }, [onRefresh]);

  const domains = latest?.aggregation?.domain_results
    ? Object.keys(latest.aggregation.domain_results)
    : [];

  return (
    <article
      className="summary-panel"
      data-testid="golden-eval-runs-panel"
    >
      <h3>Golden Eval Runs</h3>
      {loading && <p data-testid="golden-eval-runs-loading">Loading…</p>}
      {error && (
        <p data-testid="golden-eval-runs-error" role="alert">
          {error}
        </p>
      )}
      {!loading && !error && !latest && (
        <p data-testid="golden-eval-runs-empty">No Golden Eval runs recorded.</p>
      )}
      {latest && (
        <dl className="summary-trait-grid" data-testid="golden-eval-runs-latest">
          <div>
            <dt>Suite</dt>
            <dd data-testid="golden-eval-runs-suite">
              {latest.suite_id}@{latest.suite_version}
            </dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd data-testid="golden-eval-runs-status">
              {formatLabel(latest.run_status ?? latest.status)}
            </dd>
          </div>
          <div>
            <dt>Score</dt>
            <dd data-testid="golden-eval-runs-score">
              {latest.score ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Cases</dt>
            <dd data-testid="golden-eval-runs-cases">
              pass {latest.case_counts?.passed ?? latest.aggregation?.passed_case_count ?? 0}
              {" / fail "}
              {latest.case_counts?.failed ?? latest.aggregation?.failed_case_count ?? 0}
              {" / invalid "}
              {latest.case_counts?.invalid ?? latest.aggregation?.invalid_case_count ?? 0}
              {" / required "}
              {latest.case_counts?.required ?? latest.aggregation?.required_case_count ?? 0}
            </dd>
          </div>
          <div>
            <dt>Domains</dt>
            <dd data-testid="golden-eval-runs-domains">
              {domains.length ? domains.join(", ") : "—"}
            </dd>
          </div>
          <div>
            <dt>PECE</dt>
            <dd data-testid="golden-eval-runs-pece">
              {latest.confidence_evidence_id ?? "none"}
            </dd>
          </div>
          <div>
            <dt>Main / Evaluator</dt>
            <dd data-testid="golden-eval-runs-provenance">
              {latest.main_provider_id ?? "—"} / {latest.evaluator_provider_id ?? "—"}
              {latest.evaluator_agent_id ? ` (${latest.evaluator_agent_id})` : ""}
            </dd>
          </div>
          <div>
            <dt>Selected by readiness</dt>
            <dd data-testid="golden-eval-runs-selected">
              {latest.selected_by_readiness ? "yes" : "no"}
            </dd>
          </div>
          {(latest.blocking_reasons?.length ?? 0) > 0 && (
            <div>
              <dt>Governance</dt>
              <dd data-testid="golden-eval-runs-blocked">
                {latest.governance_decision}: {latest.blocking_reasons?.join("; ")}
              </dd>
            </div>
          )}
          {latest.governance_decision?.startsWith("blocked_") && (
            <div>
              <dt>Blocked decision</dt>
              <dd data-testid="golden-eval-runs-governance-decision">
                {latest.governance_decision}
              </dd>
            </div>
          )}
        </dl>
      )}
      <div className="summary-actions">
        <button
          type="button"
          data-testid="golden-eval-runs-trigger"
          disabled={running}
          onClick={() => void onGovernedRun()}
        >
          {running ? "Running…" : "Run governed Golden Eval"}
        </button>
        <button type="button" data-testid="golden-eval-runs-refresh" onClick={onRefresh}>
          Refresh
        </button>
      </div>
      {lastDecision && (
        <p data-testid="golden-eval-runs-last-decision">Last decision: {lastDecision}</p>
      )}
      {runError && (
        <p data-testid="golden-eval-runs-run-error" role="alert">
          {runError}
        </p>
      )}
    </article>
  );
}
