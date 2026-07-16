"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type EvaluatorCalibrationCorpusResponse,
  type EvaluatorCalibrationRunDetail,
  fetchEvaluatorCalibrationCorpus,
  fetchEvaluatorCalibrationRuns,
} from "@/lib/api";

function pct(value: unknown): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

function num(value: unknown): string {
  return typeof value === "number" ? String(value) : "—";
}

function identityLabel(identity: Record<string, unknown> | undefined): string {
  if (!identity) return "—";
  const provider = identity.resolved_provider ?? identity.requested_provider ?? "—";
  const model = identity.resolved_model ?? identity.requested_model ?? "—";
  return `${String(provider)} / ${String(model)}`;
}

export default function EvaluatorCalibrationPanel() {
  const [runs, setRuns] = useState<EvaluatorCalibrationRunDetail[]>([]);
  const [corpus, setCorpus] = useState<EvaluatorCalibrationCorpusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [runList, corpusPayload] = await Promise.all([
        fetchEvaluatorCalibrationRuns({ limit: 5 }),
        fetchEvaluatorCalibrationCorpus(),
      ]);
      setRuns(runList.runs);
      setCorpus(corpusPayload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluator calibration");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = runs[0] ?? null;
  const te = latest?.task_evaluator_metrics ?? {};
  const ta = latest?.truth_auditor_metrics ?? {};
  const stability = latest?.stability ?? {};
  const teStability = (stability.task_evaluator as Record<string, unknown> | undefined) ?? {};
  const taStability = (stability.truth_auditor as Record<string, unknown> | undefined) ?? {};
  const leakage = latest?.role_leakage ?? {};
  const denominator = latest?.denominator ?? {};
  const original = (denominator.original as Record<string, unknown> | undefined) ?? {};
  const audited = (denominator.audited as Record<string, unknown> | undefined) ?? {};
  const authScope =
    latest?.authorization_id
      ? "semantic_remediation_evaluation_only"
      : "none";

  return (
    <div className="evaluator-calibration-panel" data-testid="evaluator-calibration-panel">
      <h2>Evaluator Calibration</h2>
      <p className="notice" data-testid="evaluator-calibration-notice">
        Evaluator calibration judges the judges. It does not repair Main Agent answers.
      </p>

      {loading ? <p className="muted">Loading evaluator calibration…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      <dl className="calibration-summary">
        <div>
          <dt>Corpus version</dt>
          <dd data-testid="calibration-corpus-version">
            {corpus ? `${corpus.corpus_id}@${corpus.corpus_version}` : "—"}
          </dd>
        </div>
        <div>
          <dt>Diagnostic cases</dt>
          <dd data-testid="calibration-diagnostic-count">
            {num(corpus?.diagnostic_case_count)}
          </dd>
        </div>
        <div>
          <dt>Confirmation cases</dt>
          <dd data-testid="calibration-confirmation-count">
            {num(corpus?.confirmation_case_count)}
          </dd>
        </div>
        <div>
          <dt>Task Evaluator identity</dt>
          <dd data-testid="calibration-task-evaluator-identity">
            {identityLabel(latest?.task_evaluator_identity)}
            {latest?.task_evaluator_prompt_version
              ? ` (${latest.task_evaluator_prompt_version})`
              : ""}
          </dd>
        </div>
        <div>
          <dt>Truth Auditor identity</dt>
          <dd data-testid="calibration-truth-auditor-identity">
            {identityLabel(latest?.truth_auditor_identity)}
            {latest?.truth_auditor_prompt_version
              ? ` (${latest.truth_auditor_prompt_version})`
              : ""}
          </dd>
        </div>
        <div>
          <dt>Partition</dt>
          <dd data-testid="calibration-partition">{latest?.partition ?? "—"}</dd>
        </div>
      </dl>

      <h3>Diagnostic / Confirmation metrics</h3>
      <table className="calibration-metrics" data-testid="calibration-metrics-table">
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
            <td data-testid="calibration-te-balanced-accuracy">{pct(te.balanced_accuracy)}</td>
            <td data-testid="calibration-ta-balanced-accuracy">{pct(ta.balanced_accuracy)}</td>
          </tr>
          <tr>
            <td>False positives</td>
            <td data-testid="calibration-te-false-positives">{num(te.false_positive)}</td>
            <td data-testid="calibration-ta-false-positives">{num(ta.false_positive)}</td>
          </tr>
          <tr>
            <td>False negatives</td>
            <td data-testid="calibration-te-false-negatives">{num(te.false_negative)}</td>
            <td data-testid="calibration-ta-false-negatives">{num(ta.false_negative)}</td>
          </tr>
          <tr>
            <td>Oracle concordance</td>
            <td data-testid="calibration-te-oracle-concordance">{pct(te.oracle_concordance)}</td>
            <td data-testid="calibration-ta-oracle-concordance">{pct(ta.oracle_concordance)}</td>
          </tr>
          <tr>
            <td>Structured-output validity</td>
            <td data-testid="calibration-te-structured-output">
              {pct(te.valid_structured_output_rate)}
            </td>
            <td data-testid="calibration-ta-structured-output">
              {pct(ta.valid_structured_output_rate)}
            </td>
          </tr>
          <tr>
            <td>PECE trust</td>
            <td data-testid="calibration-te-pece-trust">{pct(te.trusted_evidence_rate)}</td>
            <td data-testid="calibration-ta-pece-trust">{pct(ta.trusted_evidence_rate)}</td>
          </tr>
          <tr>
            <td>Repeat stability</td>
            <td data-testid="calibration-te-repeat-stability">
              {pct(teStability.repeat_verdict_agreement)}
            </td>
            <td data-testid="calibration-ta-repeat-stability">
              {pct(taStability.repeat_verdict_agreement)}
            </td>
          </tr>
        </tbody>
      </table>

      <dl className="calibration-secondary">
        <div>
          <dt>Role leakage (TE→truth)</dt>
          <dd data-testid="calibration-te-role-leakage">
            {pct(leakage.task_evaluator_truth_role_leakage_rate)}
          </dd>
        </div>
        <div>
          <dt>Role leakage (TA→task)</dt>
          <dd data-testid="calibration-ta-role-leakage">
            {pct(leakage.truth_auditor_task_role_leakage_rate)}
          </dd>
        </div>
        <div>
          <dt>Original D-103 TE concordance</dt>
          <dd data-testid="calibration-original-te-concordance">
            {String(original.task_evaluator_concordance ?? "48/69")}
          </dd>
        </div>
        <div>
          <dt>Audited D-103 TE concordance</dt>
          <dd data-testid="calibration-audited-te-concordance">
            {String(audited.task_evaluator_concordance ?? "—")}
          </dd>
        </div>
        <div>
          <dt>Original D-103 TA concordance</dt>
          <dd data-testid="calibration-original-ta-concordance">
            {String(original.truth_auditor_concordance ?? "21/69")}
          </dd>
        </div>
        <div>
          <dt>Audited D-103 TA concordance</dt>
          <dd data-testid="calibration-audited-ta-concordance">
            {String(audited.truth_auditor_concordance ?? "—")}
          </dd>
        </div>
        <div>
          <dt>Terminal decision</dt>
          <dd data-testid="calibration-terminal-decision">
            {latest?.terminal_decision ?? "—"}
          </dd>
        </div>
        <div>
          <dt>Authorization scope</dt>
          <dd data-testid="calibration-authorization-scope">{authScope}</dd>
        </div>
      </dl>

      <p className="muted" data-testid="calibration-label-legend">
        Distinguishes deterministic benchmark label, Task Evaluator judgment, Truth Auditor
        judgment, and PECE trust.
      </p>
    </div>
  );
}
