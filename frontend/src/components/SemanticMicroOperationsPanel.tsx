"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type SemanticMicroOperationComparisonDetail,
  fetchSemanticMicroOperationComparisons,
  fetchSemanticMicroOperationContracts,
} from "@/lib/api";

type RateLike = {
  numerator?: number;
  denominator?: number;
  rate?: number | null;
  status?: string;
  reason?: string;
};

function asRate(value: unknown): RateLike | null {
  if (value && typeof value === "object" && "denominator" in (value as object)) {
    return value as RateLike;
  }
  return null;
}

function formatRate(
  rateObj: RateLike | null,
  legacyRate: number | undefined | null,
  naLabel: string,
): string {
  if (rateObj) {
    if (rateObj.status === "N/A" || (rateObj.denominator ?? 0) <= 0 || rateObj.rate == null) {
      return `N/A — ${naLabel}`;
    }
    const numer = rateObj.numerator ?? 0;
    const denom = rateObj.denominator ?? 0;
    return `${numer} / ${denom} (${Math.round(rateObj.rate * 100)}%)`;
  }
  if (legacyRate === undefined || legacyRate === null || Number.isNaN(legacyRate)) {
    return "—";
  }
  return `${Math.round(legacyRate * 100)}%`;
}

function armMetrics(
  metrics: Record<string, unknown> | undefined,
  arm: string,
): Record<string, unknown> {
  const bucket = metrics?.[arm];
  return (bucket as Record<string, unknown> | undefined) ?? {};
}

function stageMetrics(
  micro: Record<string, unknown>,
  stage: string,
): Record<string, unknown> {
  const stages = micro.stage_metrics as Record<string, Record<string, unknown>> | undefined;
  return stages?.[stage] ?? {};
}

function countOrZero(value: unknown): number {
  return typeof value === "number" ? value : 0;
}

export default function SemanticMicroOperationsPanel() {
  const [comparisons, setComparisons] = useState<SemanticMicroOperationComparisonDetail[]>([]);
  const [workflowVersion, setWorkflowVersion] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cmp, contracts] = await Promise.all([
        fetchSemanticMicroOperationComparisons({ limit: 5 }),
        fetchSemanticMicroOperationContracts(),
      ]);
      setComparisons(cmp.comparisons);
      setWorkflowVersion(contracts.workflow_version);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load semantic micro-operations");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = comparisons[0] ?? null;
  const metrics = latest?.metrics ?? {};
  const direct = armMetrics(metrics, "direct_answer");
  const micro = armMetrics(metrics, "micro_operation");
  const paired = latest?.paired_results ?? {};
  const outcomes = (paired.outcomes as Record<string, number> | undefined) ?? {};
  const winRates = (paired.win_rates as Record<string, number> | undefined) ?? {};
  const taskCount = countOrZero(micro.task_count) || countOrZero(paired.task_count);
  const selStage = stageMetrics(micro, "evidence_selection");
  const ansStage = stageMetrics(micro, "answerability_decision");
  const payStage = stageMetrics(micro, "semantic_answer_payload");

  const firstFailureRows = (latest?.stage_runs ?? []).filter(
    (run) =>
      run.arm === "micro_operation" &&
      run.status !== "trusted_pass" &&
      run.status !== "not_reached",
  );

  return (
    <article className="provider-card" data-testid="semantic-micro-operations-panel">
      <div className="provider-card-head">
        <h2>Semantic Micro-Operations</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="smo-hidden-reasoning-notice">
        Each operation returns bounded task state. No operation exposes hidden reasoning.
      </p>

      <p className="muted" data-testid="smo-workflow-text">
        Workflow: select evidence → decide answerability → generate answer → external evaluation
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? (
        <p className="muted">Loading semantic micro-operation evidence…</p>
      ) : null}

      <dl className="provider-meta">
        <div>
          <dt>Workflow version</dt>
          <dd data-testid="smo-workflow-version">
            {latest?.workflow_version ?? workflowVersion ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Fixed provider</dt>
          <dd data-testid="smo-fixed-provider">{latest?.fixed_provider || "—"}</dd>
        </div>
        <div>
          <dt>Task count</dt>
          <dd data-testid="smo-task-count">{taskCount || "—"}</dd>
        </div>
        <div>
          <dt>Direct trusted success</dt>
          <dd data-testid="smo-direct-trusted">
            {formatRate(
              asRate(direct.trusted_semantic_success),
              direct.trusted_success_ratio as number,
              "no trusted evaluation",
            )}
          </dd>
        </div>
        <div>
          <dt>Micro trusted success</dt>
          <dd data-testid="smo-micro-trusted">
            {formatRate(
              asRate(micro.trusted_semantic_success),
              micro.trusted_success_ratio as number,
              "no trusted evaluation",
            )}
          </dd>
        </div>
        <div>
          <dt>Evidence selection delivery</dt>
          <dd data-testid="smo-evidence-selection-delivery">
            {formatRate(asRate(selStage.delivery), undefined, "no tasks")}
          </dd>
        </div>
        <div>
          <dt>Evidence selection validity</dt>
          <dd data-testid="smo-evidence-selection-validity">
            {formatRate(
              asRate(selStage.validity),
              micro.evidence_selection_valid_rate as number,
              "selection stage not reached",
            )}
          </dd>
        </div>
        <div>
          <dt>Evidence selection pass rate</dt>
          <dd data-testid="smo-evidence-selection-pass">
            {formatRate(
              asRate(selStage.pass_rate),
              micro.trusted_selection_pass_rate as number,
              "no valid selections",
            )}
          </dd>
        </div>
        <div>
          <dt>Answerability delivery</dt>
          <dd data-testid="smo-answerability-delivery">
            {formatRate(asRate(ansStage.delivery), undefined, "selection gate not passed")}
          </dd>
        </div>
        <div>
          <dt>Answerability validity</dt>
          <dd data-testid="smo-answerability-validity">
            {formatRate(
              asRate(ansStage.validity),
              micro.answerability_valid_rate as number,
              "answerability stage not reached",
            )}
          </dd>
        </div>
        <div>
          <dt>Answerability pass rate</dt>
          <dd data-testid="smo-answerability-pass">
            {formatRate(
              asRate(ansStage.pass_rate),
              micro.trusted_answerability_pass_rate as number,
              "no valid answerability decisions",
            )}
          </dd>
        </div>
        <div>
          <dt>Answer generation delivery</dt>
          <dd data-testid="smo-answer-generation-delivery">
            {formatRate(asRate(payStage.delivery), undefined, "answerability gate not passed")}
          </dd>
        </div>
        <div>
          <dt>Answer payload validity</dt>
          <dd data-testid="smo-answer-payload-validity">
            {formatRate(
              asRate(payStage.validity),
              micro.answer_payload_valid_rate as number,
              "answer generation stage not reached",
            )}
          </dd>
        </div>
        <div>
          <dt>Render success</dt>
          <dd data-testid="smo-render-success">
            {formatRate(
              asRate(payStage.pass_rate),
              micro.render_success_rate as number,
              "no valid answer payloads",
            )}
          </dd>
        </div>
        <div>
          <dt>End-to-end completion</dt>
          <dd data-testid="smo-e2e-completion">
            {formatRate(
              asRate({
                numerator: countOrZero(micro.end_to_end_completed_count),
                denominator: taskCount,
                rate: micro.end_to_end_completion_rate as number,
              }),
              micro.end_to_end_completion_rate as number,
              "no tasks",
            )}
          </dd>
        </div>
        <div>
          <dt>Uncertainty accuracy</dt>
          <dd data-testid="smo-uncertainty-accuracy">
            {formatRate(
              asRate({
                numerator: undefined,
                denominator: countOrZero(micro.end_to_end_completed_count),
                rate: micro.uncertainty_accuracy as number,
              }),
              micro.uncertainty_accuracy as number,
              "no end-to-end completions",
            )}
          </dd>
        </div>
        <div>
          <dt>Source-priority accuracy</dt>
          <dd data-testid="smo-source-priority-accuracy">
            {formatRate(
              asRate({
                numerator: undefined,
                denominator: countOrZero(micro.trusted_answerability_pass_count),
                rate: micro.source_priority_accuracy as number,
              }),
              micro.source_priority_accuracy as number,
              "no trusted answerability passes",
            )}
          </dd>
        </div>
        <div>
          <dt>Truth failures (micro)</dt>
          <dd data-testid="smo-truth-failures">{String(micro.critical_truth_failures ?? "—")}</dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="smo-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="smo-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="smo-first-failure-distribution">
        <h3>First-failure stage distribution</h3>
        {firstFailureRows.length === 0 ? (
          <p className="muted">No stage failures recorded.</p>
        ) : (
          <ul>
            {firstFailureRows.slice(0, 5).map((run) => (
              <li key={run.stage_run_id}>
                {run.stage}: {run.status}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="summary-subsection" data-testid="smo-paired-results">
        <h3>Paired outcomes</h3>
        <ul>
          <li>Direct wins: {outcomes.direct_answer_win ?? "—"}</li>
          <li>Micro wins: {outcomes.micro_operation_win ?? "—"}</li>
          <li>Ties: {outcomes.tie ?? "—"}</li>
          <li>
            Micro win rate:{" "}
            {winRates.micro_operation === undefined
              ? "—"
              : `${Math.round(winRates.micro_operation * 100)}%`}
          </li>
        </ul>
      </div>
    </article>
  );
}
