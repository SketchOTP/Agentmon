"use client";

import { useCallback, useState } from "react";

import {
  type GoldenEvalRemediationCampaignDetail,
  fetchGoldenEvalRemediationCampaigns,
  startGoldenEvalRemediationCampaign,
} from "@/lib/api";

type Props = {
  data: { campaigns: GoldenEvalRemediationCampaignDetail[]; total: number } | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  defaultSourceRunId?: string | null;
};

function formatLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replaceAll("_", " ");
}

const TRAINING_OBJECTIVES: Record<string, string[]> = {
  formatting: [
    "structured_output_contracts",
    "markdown_and_plaintext_discipline",
    "single_line_and_tabular_formats",
  ],
  simple_factual: [
    "evidence_grounded_answers",
    "snippet_extraction_accuracy",
    "uncertainty_when_evidence_missing",
  ],
};

function formatWaveProgress(
  waveProgress: GoldenEvalRemediationCampaignDetail["wave_progress"],
  wave: string,
): string {
  const entry = waveProgress?.[wave] as { wave_satisfied?: boolean } | undefined;
  if (!entry) return "—";
  return entry.wave_satisfied ? "satisfied" : "in progress";
}

export default function GoldenEvalRemediationPanel({
  data,
  loading,
  error,
  onRefresh,
  defaultSourceRunId,
}: Props) {
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [lastDecision, setLastDecision] = useState<string | null>(null);

  const latest = data?.campaigns?.[0] ?? null;
  const failedCategories = latest?.progress?.categories
    ? Object.values(latest.progress.categories).map(
        (cat) => String((cat as { taxonomy_category?: string }).taxonomy_category ?? ""),
      )
    : ["formatting", "simple_factual"];

  const onStartCampaign = useCallback(async () => {
    if (!defaultSourceRunId) {
      setStartError("No failed Golden Eval source run available.");
      return;
    }
    setStarting(true);
    setStartError(null);
    setLastDecision(null);
    try {
      const result = await startGoldenEvalRemediationCampaign({
        source_run_id: defaultSourceRunId,
        campaign_request_id: `operator-remediation-${Date.now()}`,
        auto_rerun: true,
      });
      setLastDecision(result.governance_decision ?? result.status ?? null);
      onRefresh();
    } catch (err) {
      setStartError(err instanceof Error ? err.message : String(err));
    } finally {
      setStarting(false);
    }
  }, [defaultSourceRunId, onRefresh]);

  return (
    <article className="summary-panel" data-testid="golden-eval-remediation-panel">
      <h3>Golden Eval Remediation</h3>
      {loading && <p data-testid="golden-eval-remediation-loading">Loading…</p>}
      {error && (
        <p data-testid="golden-eval-remediation-error" role="alert">
          {error}
        </p>
      )}
      {!loading && !error && !latest && (
        <p data-testid="golden-eval-remediation-empty">No remediation campaigns recorded.</p>
      )}
      {latest && (
        <>
        <section data-testid="adaptive-learning-validation">
          <h4>Adaptive Learning Validation</h4>
          <dl className="summary-trait-grid">
            <div>
              <dt>Policy version</dt>
              <dd data-testid="adaptive-policy-version">{latest.policy_version ?? "—"}</dd>
            </div>
            <div>
              <dt>Current wave</dt>
              <dd data-testid="adaptive-current-wave">{latest.current_wave ?? "—"}</dd>
            </div>
            <div>
              <dt>Prompt contract</dt>
              <dd data-testid="adaptive-prompt-contract-status">
                {latest.prompt_contract_status ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Evaluator-shape count</dt>
              <dd data-testid="adaptive-evaluator-shape-count">
                {latest.evaluator_shape_count ?? 0}
              </dd>
            </div>
            <div>
              <dt>Foundation progress</dt>
              <dd data-testid="adaptive-foundation-progress">
                {formatWaveProgress(latest.wave_progress, "foundation")}
              </dd>
            </div>
            <div>
              <dt>Transfer progress</dt>
              <dd data-testid="adaptive-transfer-progress">
                {formatWaveProgress(latest.wave_progress, "transfer")}
              </dd>
            </div>
            <div>
              <dt>Target holdout</dt>
              <dd data-testid="adaptive-holdout-progress">
                {formatWaveProgress(latest.wave_progress, "target_holdout")}
              </dd>
            </div>
            <div>
              <dt>Behavior delta</dt>
              <dd data-testid="adaptive-behavior-delta">
                {latest.behavior_delta?.behavior_improved ? "improving" : "not improving"}
              </dd>
            </div>
            <div>
              <dt>Provider capability</dt>
              <dd data-testid="adaptive-provider-decision">
                {latest.provider_capability_decision || "—"}
              </dd>
            </div>
            <div>
              <dt>Holdout satisfied</dt>
              <dd data-testid="adaptive-holdout-satisfied">
                {latest.target_holdout_satisfied ? "yes" : "no"}
              </dd>
            </div>
            <div>
              <dt>Rerun eligibility</dt>
              <dd data-testid="adaptive-rerun-eligible">
                {latest.rerun_eligible ? "eligible" : "not eligible"}
              </dd>
            </div>
          </dl>
        </section>
        <dl className="summary-trait-grid" data-testid="golden-eval-remediation-latest">
          <div>
            <dt>Source run</dt>
            <dd data-testid="golden-eval-remediation-source-run">
              {latest.source_run_id ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Failed categories</dt>
            <dd data-testid="golden-eval-remediation-failed-categories">
              {failedCategories.filter(Boolean).join(", ") || "formatting, simple_factual"}
            </dd>
          </div>
          <div>
            <dt>Campaign status</dt>
            <dd data-testid="golden-eval-remediation-status">
              {formatLabel(latest.status)}
            </dd>
          </div>
          <div>
            <dt>Training objectives</dt>
            <dd data-testid="golden-eval-remediation-objectives">
              {failedCategories
                .flatMap((cat) => TRAINING_OBJECTIVES[cat] ?? [])
                .slice(0, 6)
                .join("; ") || "structured practice from taxonomy"}
            </dd>
          </div>
          <div>
            <dt>Task counts</dt>
            <dd data-testid="golden-eval-remediation-task-counts">
              total {latest.task_count} / completed {latest.completed_task_count}
            </dd>
          </div>
          <div>
            <dt>Trusted outcomes</dt>
            <dd data-testid="golden-eval-remediation-trusted">
              success {latest.trusted_success_count} / fail {latest.trusted_failure_count}
            </dd>
          </div>
          <div>
            <dt>Untrusted results</dt>
            <dd data-testid="golden-eval-remediation-untrusted">
              {latest.untrusted_result_count}
            </dd>
          </div>
          <div>
            <dt>Truth failures</dt>
            <dd data-testid="golden-eval-remediation-truth-failures">
              {latest.critical_truth_failure_count}
            </dd>
          </div>
          <div>
            <dt>Category progress</dt>
            <dd data-testid="golden-eval-remediation-category-progress">
              {latest.progress?.categories
                ? Object.values(latest.progress.categories)
                    .map((cat) => {
                      const row = cat as {
                        taxonomy_category?: string;
                        trusted_success_count?: number;
                        selected_task_count?: number;
                        decision?: string;
                      };
                      return `${row.taxonomy_category ?? "?"} ${row.trusted_success_count ?? 0}/${row.selected_task_count ?? 0} (${row.decision ?? "—"})`;
                    })
                    .join("; ")
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Rerun eligibility</dt>
            <dd data-testid="golden-eval-remediation-rerun-eligible">
              {latest.rerun_eligible ? "eligible" : "not eligible"}
            </dd>
          </div>
          <div>
            <dt>Rerun run</dt>
            <dd data-testid="golden-eval-remediation-rerun-run">
              {latest.rerun_run_id ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Latest GE snippet</dt>
            <dd data-testid="golden-eval-remediation-ge-snippet">
              {latest.suite_id}@{latest.suite_version} policy {latest.policy_version ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Badge status</dt>
            <dd data-testid="golden-eval-remediation-badge-note">
              separate / unawarded
            </dd>
          </div>
          {(latest.blocking_reasons?.length ?? 0) > 0 && (
            <div>
              <dt>Blocking</dt>
              <dd data-testid="golden-eval-remediation-blocking">
                {latest.blocking_reasons?.join("; ")}
              </dd>
            </div>
          )}
        </dl>
        </>
      )}
      <div className="summary-actions">
        <button
          type="button"
          data-testid="golden-eval-remediation-start"
          disabled={starting || !defaultSourceRunId}
          onClick={() => void onStartCampaign()}
        >
          {starting ? "Starting…" : "Start governed remediation campaign"}
        </button>
        <button
          type="button"
          data-testid="golden-eval-remediation-refresh"
          onClick={onRefresh}
        >
          Refresh
        </button>
      </div>
      {lastDecision && (
        <p data-testid="golden-eval-remediation-last-decision">
          Last decision: {lastDecision}
        </p>
      )}
      {startError && (
        <p data-testid="golden-eval-remediation-start-error" role="alert">
          {startError}
        </p>
      )}
    </article>
  );
}
