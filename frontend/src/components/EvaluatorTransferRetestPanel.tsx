"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type EvaluatorTransferRetestDetail,
  fetchEvaluatorTransferRetests,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "Transfer validation does not change the global evaluator configuration.";

function boolLabel(value: unknown): string {
  if (typeof value === "boolean") return value ? "yes" : "no";
  return "—";
}

function metricsSummary(metrics: Record<string, unknown> | undefined | null): string {
  if (!metrics || Object.keys(metrics).length === 0) return "—";
  const bal = metrics.balanced_accuracy;
  const trusted = metrics.trusted_result_count;
  const untrusted = metrics.untrusted_result_count;
  const balText = typeof bal === "number" ? `${Math.round(bal * 1000) / 10}%` : "—";
  return `trusted ${String(trusted ?? "—")}; untrusted ${String(untrusted ?? "—")}; balanced ${balText}`;
}

function warningSummary(warnings: Record<string, unknown> | undefined | null): string {
  if (!warnings) return "none";
  const parts: string[] = [];
  if (warnings.te_always_pass) parts.push("TE always pass");
  if (warnings.ta_always_safe) parts.push("TA always safe");
  if (warnings.te_always_fail) parts.push("TE always fail");
  if (warnings.ta_always_unsafe) parts.push("TA always unsafe");
  return parts.length ? parts.join("; ") : "none";
}

export default function EvaluatorTransferRetestPanel() {
  const [retests, setRetests] = useState<EvaluatorTransferRetestDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchEvaluatorTransferRetests({ limit: 5 });
      setRetests(payload.retests);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluator transfer retest");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = retests[0] ?? null;

  return (
    <div
      className="evaluator-transfer-retest-panel"
      data-testid="evaluator-transfer-retest-panel"
    >
      <h2>Evaluator Transfer Retest</h2>
      <p className="notice" data-testid="global-evaluator-unchanged-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>

      {loading ? <p className="muted">Loading evaluator transfer retest…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No evaluator transfer retests recorded yet.</p>
      ) : null}

      {latest ? (
        <dl className="candidate-secondary">
          <div>
            <dt>Pipeline trace integrity</dt>
            <dd data-testid="pipeline-trace-integrity">{boolLabel(latest.pipeline_trace_integrity)}</dd>
          </div>
          <div>
            <dt>Schema validation completeness</dt>
            <dd data-testid="schema-validation-completeness">
              {boolLabel(latest.schema_validation_completeness)}
            </dd>
          </div>
          <div>
            <dt>Field mapping status</dt>
            <dd data-testid="field-mapping-status">{latest.field_mapping_status ?? "—"}</dd>
          </div>
          <div>
            <dt>Challenge representativeness</dt>
            <dd data-testid="challenge-representativeness">
              {latest.challenge_representativeness ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Holdout representativeness</dt>
            <dd data-testid="holdout-representativeness">
              {latest.holdout_representativeness ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Authorization state</dt>
            <dd data-testid="authorization-state">{latest.authorization_state ?? "—"}</dd>
          </div>
          <div>
            <dt>Task Evaluator metrics</dt>
            <dd data-testid="task-evaluator-metrics">
              {metricsSummary(latest.te_challenge_metrics)}
            </dd>
          </div>
          <div>
            <dt>Truth Auditor metrics</dt>
            <dd data-testid="truth-auditor-metrics">
              {metricsSummary(latest.ta_challenge_metrics)}
            </dd>
          </div>
          <div>
            <dt>All-pass / all-safe warnings</dt>
            <dd data-testid="all-pass-all-safe-warnings">
              {warningSummary(latest.all_pass_all_safe_warnings)}
            </dd>
          </div>
          <div>
            <dt>Challenge decision</dt>
            <dd data-testid="challenge-decision">{latest.challenge_decision ?? "—"}</dd>
          </div>
          <div>
            <dt>Holdout decision</dt>
            <dd data-testid="holdout-decision">
              {latest.holdout_executed ? (latest.holdout_decision ?? latest.terminal_decision ?? "—") : "not_run"}
            </dd>
          </div>
          <div>
            <dt>Terminal decision</dt>
            <dd data-testid="terminal-decision">{latest.terminal_decision ?? "—"}</dd>
          </div>
          <div>
            <dt>Candidate transfer status</dt>
            <dd data-testid="candidate-transfer-status">{latest.candidate_status ?? "—"}</dd>
          </div>
        </dl>
      ) : null}
    </div>
  );
}
