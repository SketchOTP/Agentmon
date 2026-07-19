"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type TaskEvaluatorReselectionDetail,
  fetchTaskEvaluatorReselections,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "Candidate selection and transfer validation do not change the global evaluator configuration.";

const FAILED_TE_ID = "cand-fallback-antigravity";
const INCUMBENT_TA_ID = "cand-routerbot-local-codex";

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

function candidateLine(cand: Record<string, unknown> | undefined | null): string {
  if (!cand || Object.keys(cand).length === 0) return "—";
  const id = String(cand.candidate_id ?? "—");
  const route = String(cand.requested_route_or_model ?? "—");
  const provider = String(cand.resolved_provider ?? "—");
  const eligibility = String(cand.eligibility ?? cand.eligibility_reason ?? "—");
  return `${id} (${route}/${provider}) — ${eligibility}`;
}

function authorizationState(detail: TaskEvaluatorReselectionDetail): string {
  const fromEvidence = detail.evidence?.authorization_state;
  if (typeof fromEvidence === "string" && fromEvidence) return fromEvidence;
  if (detail.holdout_run_id) return "consumed";
  if (detail.claim_id) return "claimed";
  if (detail.authorization_id) return "created";
  return "—";
}

export default function TaskEvaluatorReselectionPanel() {
  const [selections, setSelections] = useState<TaskEvaluatorReselectionDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchTaskEvaluatorReselections({ limit: 5 });
      setSelections(payload.selections);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load task evaluator reselection");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = selections[0] ?? null;
  const discovery = latest?.discovery;
  const eligible = discovery?.eligible_for_screen ?? [];

  return (
    <div
      className="task-evaluator-reselection-panel"
      data-testid="task-evaluator-reselection-panel"
    >
      <h2>Task Evaluator Reselection</h2>
      <p className="notice" data-testid="global-evaluator-unchanged-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>

      {loading ? <p className="muted">Loading task evaluator reselection…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No task evaluator reselections recorded yet.</p>
      ) : null}

      {latest ? (
        <dl className="candidate-secondary">
          <div>
            <dt>Failed incumbent Task Evaluator</dt>
            <dd data-testid="failed-incumbent-te">
              {FAILED_TE_ID} (fallback/antigravity)
            </dd>
          </div>
          <div>
            <dt>Candidate identities</dt>
            <dd data-testid="candidate-identities">
              {(discovery?.candidates ?? []).length
                ? (discovery?.candidates ?? []).map((c) => candidateLine(c)).join("; ")
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Eligibility</dt>
            <dd data-testid="candidate-eligibility">
              {eligible.length
                ? eligible.map((c) => candidateLine(c)).join("; ")
                : `eligible ${String(discovery?.eligible_count ?? 0)} / discovered ${String(discovery?.discovered_count ?? 0)}`}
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
              {metricsSummary(
                (latest.screen_metrics?.ranked as Array<Record<string, unknown>> | undefined)?.[0]
                  ?.metrics as Record<string, unknown> | undefined,
              )}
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
              {metricsSummary(
                (latest.challenge_metrics?.ranked as Array<Record<string, unknown>> | undefined)?.[0]
                  ?.metrics as Record<string, unknown> | undefined,
              )}
            </dd>
          </div>
          <div>
            <dt>Selected candidate</dt>
            <dd data-testid="selected-candidate">{candidateLine(latest.selected_candidate)}</dd>
          </div>
          <div>
            <dt>Incumbent Truth Auditor</dt>
            <dd data-testid="incumbent-truth-auditor">
              {candidateLine(latest.incumbent_ta) !== "—"
                ? candidateLine(latest.incumbent_ta)
                : `${INCUMBENT_TA_ID} (routerbot-local/codex)`}
            </dd>
          </div>
          <div>
            <dt>Pair holdout status</dt>
            <dd data-testid="pair-holdout-status">
              {latest.holdout_run ? (latest.pair_status ?? latest.terminal_decision ?? "—") : "not_run"}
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
            <dt>Pair transfer decision</dt>
            <dd data-testid="pair-transfer-decision">{latest.terminal_decision ?? "—"}</dd>
          </div>
          <div>
            <dt>Promotion status</dt>
            <dd data-testid="promotion-status">
              {latest.promotion_status ?? "promotion_not_authorized"}
            </dd>
          </div>
          <div>
            <dt>Pipeline OK</dt>
            <dd data-testid="pipeline-ok">{boolLabel(latest.pipeline_ok)}</dd>
          </div>
        </dl>
      ) : null}
    </div>
  );
}
