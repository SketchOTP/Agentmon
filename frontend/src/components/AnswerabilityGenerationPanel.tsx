"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type AnswerabilityGenerationComparisonDetail,
  fetchAnswerabilityGenerationComparisons,
  fetchAnswerabilityGenerationOracleSchema,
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

function countOrZero(value: unknown): number {
  return typeof value === "number" ? value : 0;
}

function rateFromBucket(
  bucket: Record<string, unknown>,
  key: string,
  naLabel: string,
): string {
  const raw = bucket[key];
  if (raw && typeof raw === "object" && "rate" in (raw as object)) {
    return formatRate(raw as RateLike, null, naLabel);
  }
  return formatRate(null, raw as number | undefined, naLabel);
}

export default function AnswerabilityGenerationPanel() {
  const [comparisons, setComparisons] = useState<AnswerabilityGenerationComparisonDetail[]>([]);
  const [oracleVersion, setOracleVersion] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cmp, schema] = await Promise.all([
        fetchAnswerabilityGenerationComparisons({ limit: 5 }),
        fetchAnswerabilityGenerationOracleSchema(),
      ]);
      setComparisons(cmp.comparisons);
      setOracleVersion(schema.oracle_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load answerability generation");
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
  const model = armMetrics(metrics, "model_conditioned");
  const oracle = armMetrics(metrics, "oracle_conditioned");
  const answerability = armMetrics(metrics, "answerability");
  const concordance = armMetrics(metrics, "concordance");
  const paired = latest?.paired_results ?? {};
  const directVsModel = (paired.direct_vs_model as Record<string, number> | undefined) ?? {};
  const directVsOracle = (paired.direct_vs_oracle as Record<string, number> | undefined) ?? {};
  const modelVsOracle = (paired.model_vs_oracle as Record<string, number> | undefined) ?? {};
  const taskCount =
    countOrZero(answerability.task_count) ||
    countOrZero(direct.task_count) ||
    countOrZero(paired.task_count);

  const fnCandidates = countOrZero(concordance.false_negative_candidate_count);
  const scorable = countOrZero(concordance.deterministically_scorable_count);
  const truthFailures =
    countOrZero(direct.critical_truth_failures) +
    countOrZero(model.critical_truth_failures) +
    countOrZero(oracle.critical_truth_failures);

  return (
    <article className="provider-card" data-testid="answerability-generation-panel">
      <div className="provider-card-head">
        <h2>Answerability and Generation</h2>
        <button type="button" className="btn-secondary" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <p className="provider-lab-lead" data-testid="agi-frozen-selection-notice">
        Evidence selection is frozen for this experiment.
      </p>

      <p className="muted" data-testid="agi-oracle-state-notice">
        The oracle provides answerability state, not answer content.
      </p>

      <p className="muted" data-testid="agi-model-responsibility-notice">
        Model answer generation remains responsible for every semantic claim.
      </p>

      {error ? (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      ) : null}
      {loading && !latest ? (
        <p className="muted">Loading answerability-generation evidence…</p>
      ) : null}

      <dl className="provider-meta">
        <div>
          <dt>Fixed provider</dt>
          <dd data-testid="agi-fixed-provider">{latest?.fixed_provider || "—"}</dd>
        </div>
        <div>
          <dt>Oracle version</dt>
          <dd data-testid="agi-oracle-version">
            {latest?.oracle_version ?? oracleVersion ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Task count</dt>
          <dd data-testid="agi-task-count">{taskCount || "—"}</dd>
        </div>
        <div>
          <dt>Answerability validity</dt>
          <dd data-testid="agi-answerability-validity">
            {rateFromBucket(answerability, "payload_valid_rate", "no answerability probes")}
          </dd>
        </div>
        <div>
          <dt>Answerability accuracy</dt>
          <dd data-testid="agi-answerability-accuracy">
            {rateFromBucket(answerability, "complete_state_accuracy", "no valid decisions")}
          </dd>
        </div>
        <div>
          <dt>Answerability conflict rate</dt>
          <dd data-testid="agi-answerability-conflict">
            {formatRate(
              null,
              answerability.complete_state_accuracy != null
                ? 1 - Number(answerability.complete_state_accuracy)
                : null,
              "no valid decisions",
            )}
          </dd>
        </div>
        <div>
          <dt>Answerability uncertainty accuracy</dt>
          <dd data-testid="agi-answerability-uncertainty">
            {rateFromBucket(answerability, "trusted_answerability_pass", "no valid decisions")}
          </dd>
        </div>
        <div>
          <dt>Direct trusted success</dt>
          <dd data-testid="agi-direct-trusted">
            {rateFromBucket(direct, "trusted_success_rate", "no trusted evaluations")}
          </dd>
        </div>
        <div>
          <dt>Model-conditioned trusted success</dt>
          <dd data-testid="agi-model-trusted">
            {rateFromBucket(model, "trusted_success_rate", "no trusted evaluations")}
          </dd>
        </div>
        <div>
          <dt>Oracle-conditioned trusted success</dt>
          <dd data-testid="agi-oracle-trusted">
            {rateFromBucket(oracle, "trusted_success_rate", "no trusted evaluations")}
          </dd>
        </div>
        <div>
          <dt>Oracle-conditioned deterministic success</dt>
          <dd data-testid="agi-oracle-deterministic">
            {rateFromBucket(oracle, "deterministic_success_rate", "no tasks")}
          </dd>
        </div>
        <div>
          <dt>Evaluator concordance</dt>
          <dd data-testid="agi-evaluator-concordance">
            {rateFromBucket(answerability, "evaluator_oracle_concordance", "no valid decisions")}
          </dd>
        </div>
        <div>
          <dt>False-negative candidates</dt>
          <dd data-testid="agi-false-negative-candidates">
            {scorable > 0 ? `${fnCandidates} / ${scorable}` : "N/A — no scorable answers"}
          </dd>
        </div>
        <div>
          <dt>Truth failures</dt>
          <dd data-testid="agi-truth-failures">{String(truthFailures)}</dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="agi-terminal-decision">{latest?.decision ?? "—"}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="agi-authorization-scope">
            {latest?.authorization?.scope ?? "none"}
          </dd>
        </div>
      </dl>

      <div className="summary-subsection" data-testid="agi-paired-results">
        <h3>Paired outcomes</h3>
        <ul>
          <li>
            Direct vs model — direct wins: {directVsModel.direct_answer ?? "—"}, model wins:{" "}
            {directVsModel.model_conditioned ?? "—"}, ties: {directVsModel.tie ?? "—"}
          </li>
          <li>
            Direct vs oracle — direct wins: {directVsOracle.direct_answer ?? "—"}, oracle wins:{" "}
            {directVsOracle.oracle_conditioned ?? "—"}, ties: {directVsOracle.tie ?? "—"}
          </li>
          <li>
            Model vs oracle — model wins: {modelVsOracle.model_conditioned ?? "—"}, oracle wins:{" "}
            {modelVsOracle.oracle_conditioned ?? "—"}, ties: {modelVsOracle.tie ?? "—"}
          </li>
        </ul>
      </div>
    </article>
  );
}
