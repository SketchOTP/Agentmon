"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type TaskObligationEvaluatorSelectionDetail,
  fetchTaskObligationEvaluatorSelections,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "Task-obligation evaluation and transfer validation do not change the global evaluator configuration.";

function boolLabel(value: unknown): string {
  if (typeof value === "boolean") return value ? "yes" : "no";
  return "—";
}

function metricsSummary(metrics: Record<string, unknown> | undefined | null): string {
  if (!metrics || Object.keys(metrics).length === 0) return "—";
  const bal = metrics.balanced_accuracy;
  const trusted = metrics.trusted_result_count;
  const untrusted = metrics.untrusted_result_count;
  const compliance = metrics.atomic_protocol_compliance_rate;
  const balText = typeof bal === "number" ? `${Math.round(bal * 1000) / 10}%` : "—";
  const compText =
    typeof compliance === "number" ? `${Math.round(compliance * 1000) / 10}%` : "—";
  return `trusted ${String(trusted ?? "—")}; untrusted ${String(untrusted ?? "—")}; balanced ${balText}; atomic ${compText}`;
}

function candidateLine(cand: Record<string, unknown> | undefined | null): string {
  if (!cand || Object.keys(cand).length === 0) return "—";
  const id = String(cand.candidate_id ?? "—");
  const route = String(cand.requested_route_or_model ?? "—");
  const provider = String(cand.resolved_provider ?? "—");
  const variant = String(cand.obligation_variant ?? cand.hybrid_variant ?? "—");
  return `${id} (${route}/${provider}, ${variant})`;
}

function authorizationState(detail: TaskObligationEvaluatorSelectionDetail): string {
  const fromEvidence = detail.evidence?.authorization_state;
  if (typeof fromEvidence === "string" && fromEvidence) return fromEvidence;
  if (detail.holdout_run_id) return "consumed";
  if (detail.claim_id) return "claimed";
  if (detail.authorization_id) return "created";
  return "—";
}

function fixtureSummary(status: Record<string, unknown> | undefined | null): string {
  if (!status || Object.keys(status).length === 0) return "—";
  const ok = status.passed ?? (status._all_passed as Record<string, unknown> | undefined)?.ok;
  const passed = status.passed_count;
  const total = status.total ?? status.fixture_count;
  return `${boolLabel(ok)} (${String(passed ?? "—")}/${String(total ?? "—")})`;
}

export default function TaskObligationAdjudicationPanel() {
  const [selections, setSelections] = useState<TaskObligationEvaluatorSelectionDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchTaskObligationEvaluatorSelections({ limit: 5 });
      setSelections(payload.selections);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load task obligation adjudication selections",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = selections[0] ?? null;
  const rankedScreen = (
    latest?.screen_metrics?.ranked as Array<Record<string, unknown>> | undefined
  )?.[0];
  const rankedChallenge = (
    latest?.challenge_metrics?.ranked as Array<Record<string, unknown>> | undefined
  )?.[0];
  const diagnosis = latest?.d110_diagnosis ?? {};
  const objCount =
    (latest?.evidence?.objective_obligation_count as number | undefined) ??
    (rankedScreen?.metrics as Record<string, unknown> | undefined)?.objective_only_resolution_count;
  const semCount =
    (latest?.evidence?.semantic_obligation_count as number | undefined) ??
    (rankedScreen?.metrics as Record<string, unknown> | undefined)?.semantic_obligation_count;

  return (
    <div
      className="task-obligation-adjudication-panel"
      data-testid="task-obligation-adjudication-panel"
    >
      <h2>Task Obligation Adjudication</h2>
      <p className="notice" data-testid="global-evaluator-unchanged-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>

      {loading ? <p className="muted">Loading task obligation adjudication…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No task obligation adjudication selections recorded yet.</p>
      ) : null}

      {latest ? (
        <dl className="candidate-secondary">
          <div>
            <dt>D-110 failure diagnosis</dt>
            <dd data-testid="d110-failure-diagnosis">
              {String(diagnosis.architectural_pattern ?? diagnosis.diagnosis_id ?? "—")}; shared
              pipeline defect: {boolLabel(diagnosis.shared_pipeline_defect)}; classifications:{" "}
              {JSON.stringify(diagnosis.primary_classification_counts ?? {})}
            </dd>
          </div>
          <div>
            <dt>Obligation compiler version</dt>
            <dd data-testid="obligation-compiler-version">
              {latest.obligation_compiler_version ?? "—"}
            </dd>
          </div>
          <div>
            <dt>Obligation examples</dt>
            <dd data-testid="obligation-examples">
              objective vs semantic obligations; atomic SATISFIED / NOT_SATISFIED / INDETERMINATE
            </dd>
          </div>
          <div>
            <dt>Objective vs semantic obligation counts</dt>
            <dd data-testid="obligation-counts">
              objective {String(objCount ?? "—")}; semantic {String(semCount ?? "—")}
            </dd>
          </div>
          <div>
            <dt>Atomic protocol status</dt>
            <dd data-testid="atomic-protocol-status">
              {fixtureSummary(latest.atomic_fixture_status)} ({latest.atomic_protocol_version ?? "—"})
            </dd>
          </div>
          <div>
            <dt>Candidate identities</dt>
            <dd data-testid="semantic-candidates">
              {(latest.semantic_candidates ?? []).length
                ? (latest.semantic_candidates ?? []).map((c) => candidateLine(c)).join("; ")
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Atomic compliance rates</dt>
            <dd data-testid="atomic-compliance-rates">
              {String(
                (rankedScreen?.metrics as Record<string, unknown> | undefined)
                  ?.atomic_protocol_compliance_rate ?? "—",
              )}
            </dd>
          </div>
          <div>
            <dt>Screen status</dt>
            <dd data-testid="screen-status">
              {String(latest.screen_metrics?.qualified_count ?? "—")} qualified /{" "}
              {String(latest.screen_metrics?.candidate_count ?? "—")} screened
            </dd>
          </div>
          <div>
            <dt>Screen metrics</dt>
            <dd data-testid="screen-metrics">
              {metricsSummary(rankedScreen?.metrics as Record<string, unknown> | undefined)}
            </dd>
          </div>
          <div>
            <dt>Challenge status</dt>
            <dd data-testid="challenge-status">
              {String(latest.challenge_metrics?.qualified_count ?? "—")} qualified /{" "}
              {String(latest.challenge_metrics?.candidate_count ?? "—")} challenged
            </dd>
          </div>
          <div>
            <dt>Challenge metrics</dt>
            <dd data-testid="challenge-metrics">
              {metricsSummary(rankedChallenge?.metrics as Record<string, unknown> | undefined)}
            </dd>
          </div>
          <div>
            <dt>Selected evaluator</dt>
            <dd data-testid="selected-candidate">{candidateLine(latest.selected_candidate)}</dd>
          </div>
          <div>
            <dt>Incumbent Truth Auditor</dt>
            <dd data-testid="incumbent-truth-auditor">{candidateLine(latest.incumbent_ta)}</dd>
          </div>
          <div>
            <dt>Pair holdout status</dt>
            <dd data-testid="pair-holdout-status">
              {latest.holdout_run_id
                ? (latest.pair_status ?? latest.terminal_decision ?? "—")
                : "not_run"}
            </dd>
          </div>
          <div>
            <dt>TE holdout metrics</dt>
            <dd data-testid="te-holdout-metrics">{metricsSummary(latest.te_holdout_metrics)}</dd>
          </div>
          <div>
            <dt>TA holdout metrics</dt>
            <dd data-testid="ta-holdout-metrics">{metricsSummary(latest.ta_holdout_metrics)}</dd>
          </div>
          <div>
            <dt>Authorization status</dt>
            <dd data-testid="authorization-status">{authorizationState(latest)}</dd>
          </div>
          <div>
            <dt>Terminal decision</dt>
            <dd data-testid="terminal-decision">{latest.terminal_decision ?? "—"}</dd>
          </div>
          <div>
            <dt>Promotion status</dt>
            <dd data-testid="promotion-status">
              {latest.promotion_status ?? "promotion_not_authorized"}
            </dd>
          </div>
          <div>
            <dt>Pair transfer state</dt>
            <dd data-testid="pair-transfer-state">{latest.pair_status ?? "—"}</dd>
          </div>
        </dl>
      ) : null}
    </div>
  );
}
