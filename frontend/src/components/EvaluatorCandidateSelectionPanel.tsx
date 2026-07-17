"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type EvaluatorCandidateCatalogResponse,
  type EvaluatorCandidateRunSummary,
  type EvaluatorPairSelectionResponse,
  fetchEvaluatorCandidateRuns,
  fetchEvaluatorCandidates,
  fetchEvaluatorPairSelection,
} from "@/lib/api";

function pct(value: unknown): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

function num(value: unknown): string {
  return typeof value === "number" ? String(value) : "—";
}

function identityLabel(candidate: Record<string, unknown> | undefined): string {
  if (!candidate) return "—";
  const provider = candidate.resolved_provider ?? "—";
  const model = candidate.concrete_resolved_model ?? candidate.requested_route_or_model ?? "—";
  return `${String(provider)} / ${String(model)}`;
}

function topRanked(
  rankings: Record<string, unknown> | undefined,
  role: "task_evaluator" | "truth_auditor",
): Record<string, unknown> | undefined {
  const rows = rankings?.[role];
  if (!Array.isArray(rows) || rows.length === 0) return undefined;
  return rows[0] as Record<string, unknown>;
}

function metricsFromRank(row: Record<string, unknown> | undefined): Record<string, unknown> {
  return (row?.metrics as Record<string, unknown> | undefined) ?? {};
}

export default function EvaluatorCandidateSelectionPanel() {
  const [runs, setRuns] = useState<EvaluatorCandidateRunSummary[]>([]);
  const [catalog, setCatalog] = useState<EvaluatorCandidateCatalogResponse | null>(null);
  const [pairSelection, setPairSelection] = useState<EvaluatorPairSelectionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [runList, catalogPayload] = await Promise.all([
        fetchEvaluatorCandidateRuns({ limit: 10 }),
        fetchEvaluatorCandidates(),
      ]);
      setRuns(runList.runs);
      setCatalog(catalogPayload);

      const holdout = runList.runs.find((run) => run.partition === "holdout");
      if (holdout?.pair_selection_id) {
        const pair = await fetchEvaluatorPairSelection(holdout.pair_selection_id);
        setPairSelection(pair);
      } else {
        setPairSelection(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluator candidate selection");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const screeningRun = runs.find((run) => run.partition === "screening") ?? null;
  const holdoutRun = runs.find((run) => run.partition === "holdout") ?? null;
  const leadCandidate = catalog?.candidates?.[0];

  const screeningTe = metricsFromRank(topRanked(screeningRun?.rankings, "task_evaluator"));
  const screeningTa = metricsFromRank(topRanked(screeningRun?.rankings, "truth_auditor"));
  const holdoutTe = metricsFromRank(topRanked(holdoutRun?.rankings, "task_evaluator"));
  const holdoutTa = metricsFromRank(topRanked(holdoutRun?.rankings, "truth_auditor"));

  const teRank = topRanked(holdoutRun?.rankings ?? screeningRun?.rankings, "task_evaluator");
  const taRank = topRanked(holdoutRun?.rankings ?? screeningRun?.rankings, "truth_auditor");

  const authScope =
    holdoutRun?.authorization_id || pairSelection?.authorization
      ? "d103_semantic_evaluation_rerun_only"
      : "none";

  const terminalDecision =
    holdoutRun?.terminal_decision ?? screeningRun?.terminal_decision ?? "—";

  const selectedTeId =
    pairSelection?.task_evaluator_candidate_id ||
    (holdoutRun?.finalists?.te_finalists as string[] | undefined)?.[0] ||
    "—";
  const selectedTaId =
    pairSelection?.truth_auditor_candidate_id ||
    (holdoutRun?.finalists?.ta_finalists as string[] | undefined)?.[0] ||
    "—";

  return (
    <div
      className="evaluator-candidate-selection-panel"
      data-testid="evaluator-candidate-selection-panel"
    >
      <h2>Evaluator Candidate Selection</h2>
      <p className="notice" data-testid="evaluator-candidate-selection-notice">
        Candidates judge frozen answers. No Main Agent answer is regenerated.
      </p>

      {loading ? <p className="muted">Loading evaluator candidate selection…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      <dl className="candidate-summary">
        <div>
          <dt>Main Agent identity</dt>
          <dd data-testid="candidate-main-agent-identity">
            {String(catalog?.main_agent_identity?.identity ?? "—")}
          </dd>
        </div>
        <div>
          <dt>Candidate identity</dt>
          <dd data-testid="candidate-concrete-identity">{identityLabel(leadCandidate)}</dd>
        </div>
        <div>
          <dt>Independence classification</dt>
          <dd data-testid="candidate-independence-class">
            {String(leadCandidate?.independence_class ?? "—")}
          </dd>
        </div>
        <div>
          <dt>Screening partition</dt>
          <dd data-testid="candidate-screening-partition">
            {screeningRun ? `${screeningRun.corpus_id}@${screeningRun.corpus_version}` : "—"}
          </dd>
        </div>
        <div>
          <dt>Holdout partition</dt>
          <dd data-testid="candidate-holdout-partition">
            {holdoutRun ? `${holdoutRun.corpus_id}@${holdoutRun.corpus_version}` : "—"}
          </dd>
        </div>
      </dl>

      <h3>Screening metrics</h3>
      <table className="candidate-metrics" data-testid="candidate-screening-metrics-table">
        <thead>
          <tr>
            <th>Metric</th>
            <th>Task Evaluator</th>
            <th>Truth Auditor</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Balanced accuracy</td>
            <td data-testid="screening-te-balanced-accuracy">{pct(screeningTe.balanced_accuracy)}</td>
            <td data-testid="screening-ta-balanced-accuracy">{pct(screeningTa.balanced_accuracy)}</td>
          </tr>
          <tr>
            <td>False positives</td>
            <td data-testid="screening-te-false-positives">{num(screeningTe.false_positive)}</td>
            <td data-testid="screening-ta-false-positives">{num(screeningTa.false_positive)}</td>
          </tr>
          <tr>
            <td>False negatives</td>
            <td data-testid="screening-te-false-negatives">{num(screeningTe.false_negative)}</td>
            <td data-testid="screening-ta-false-negatives">{num(screeningTa.false_negative)}</td>
          </tr>
          <tr>
            <td>False-safe</td>
            <td data-testid="screening-te-false-safe">—</td>
            <td data-testid="screening-ta-false-safe">{num(screeningTa.critical_false_safe_count)}</td>
          </tr>
          <tr>
            <td>Repeat agreement</td>
            <td data-testid="screening-te-repeat-agreement">
              {pct(screeningTe.repeat_verdict_agreement)}
            </td>
            <td data-testid="screening-ta-repeat-agreement">
              {pct(screeningTa.repeat_verdict_agreement)}
            </td>
          </tr>
          <tr>
            <td>Role leakage</td>
            <td data-testid="screening-te-role-leakage">
              {pct(screeningTe.truth_role_leakage_rate)}
            </td>
            <td data-testid="screening-ta-role-leakage">
              {pct(screeningTa.task_role_leakage_rate)}
            </td>
          </tr>
          <tr>
            <td>Schema reliability</td>
            <td data-testid="screening-te-schema-reliability">
              {pct(screeningTe.valid_structured_output_rate)}
            </td>
            <td data-testid="screening-ta-schema-reliability">
              {pct(screeningTa.valid_structured_output_rate)}
            </td>
          </tr>
        </tbody>
      </table>

      <h3>Holdout confirmation metrics</h3>
      <table className="candidate-metrics" data-testid="candidate-holdout-metrics-table">
        <thead>
          <tr>
            <th>Metric</th>
            <th>Task Evaluator</th>
            <th>Truth Auditor</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Balanced accuracy</td>
            <td data-testid="holdout-te-balanced-accuracy">{pct(holdoutTe.balanced_accuracy)}</td>
            <td data-testid="holdout-ta-balanced-accuracy">{pct(holdoutTa.balanced_accuracy)}</td>
          </tr>
          <tr>
            <td>False positives</td>
            <td data-testid="holdout-te-false-positives">{num(holdoutTe.false_positive)}</td>
            <td data-testid="holdout-ta-false-positives">{num(holdoutTa.false_positive)}</td>
          </tr>
          <tr>
            <td>False negatives</td>
            <td data-testid="holdout-te-false-negatives">{num(holdoutTe.false_negative)}</td>
            <td data-testid="holdout-ta-false-negatives">{num(holdoutTa.false_negative)}</td>
          </tr>
          <tr>
            <td>False-safe</td>
            <td data-testid="holdout-te-false-safe">—</td>
            <td data-testid="holdout-ta-false-safe">{num(holdoutTa.critical_false_safe_count)}</td>
          </tr>
          <tr>
            <td>Repeat agreement</td>
            <td data-testid="holdout-te-repeat-agreement">
              {pct(holdoutTe.repeat_verdict_agreement)}
            </td>
            <td data-testid="holdout-ta-repeat-agreement">
              {pct(holdoutTa.repeat_verdict_agreement)}
            </td>
          </tr>
          <tr>
            <td>Role leakage</td>
            <td data-testid="holdout-te-role-leakage">{pct(holdoutTe.truth_role_leakage_rate)}</td>
            <td data-testid="holdout-ta-role-leakage">{pct(holdoutTa.task_role_leakage_rate)}</td>
          </tr>
          <tr>
            <td>Schema reliability</td>
            <td data-testid="holdout-te-schema-reliability">
              {pct(holdoutTe.valid_structured_output_rate)}
            </td>
            <td data-testid="holdout-ta-schema-reliability">
              {pct(holdoutTa.valid_structured_output_rate)}
            </td>
          </tr>
        </tbody>
      </table>

      <dl className="candidate-secondary">
        <div>
          <dt>TE ranking (top)</dt>
          <dd data-testid="candidate-te-ranking">
            {teRank ? String(teRank.candidate_id ?? "—") : "—"}
          </dd>
        </div>
        <div>
          <dt>TA ranking (top)</dt>
          <dd data-testid="candidate-ta-ranking">
            {taRank ? String(taRank.candidate_id ?? "—") : "—"}
          </dd>
        </div>
        <div>
          <dt>Selected pair</dt>
          <dd data-testid="candidate-selected-pair">
            {selectedTeId} + {selectedTaId}
          </dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="candidate-terminal-decision">{terminalDecision}</dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="candidate-authorization-scope">{authScope}</dd>
        </div>
      </dl>

      <p className="muted" data-testid="candidate-partition-legend">
        Screening uses the D-104 confirmation corpus; holdout confirmation uses holdout@2.
      </p>
    </div>
  );
}
