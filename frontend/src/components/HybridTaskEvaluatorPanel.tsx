"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type HybridTaskEvaluatorSelectionDetail,
  fetchHybridTaskEvaluatorSelections,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "Hybrid evaluation and transfer validation do not change the global evaluator configuration.";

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
  const variant = String(cand.hybrid_variant ?? "—");
  return `${id} (${route}/${provider}, ${variant})`;
}

function authorizationState(detail: HybridTaskEvaluatorSelectionDetail): string {
  const fromEvidence = detail.evidence?.authorization_state;
  if (typeof fromEvidence === "string" && fromEvidence) return fromEvidence;
  if (detail.holdout_run_id) return "consumed";
  if (detail.claim_id) return "claimed";
  if (detail.authorization_id) return "created";
  return "—";
}

function fixtureSummary(detail: HybridTaskEvaluatorSelectionDetail): string {
  const status = detail.deterministic_fixture_status ?? {};
  const allPassed = status._all_passed as Record<string, unknown> | undefined;
  if (!allPassed) return "—";
  const ok = allPassed.ok;
  const passed = allPassed.passed_count;
  const total = allPassed.fixture_count;
  return `${boolLabel(ok)} (${String(passed ?? "—")}/${String(total ?? "—")})`;
}

export default function HybridTaskEvaluatorPanel() {
  const [selections, setSelections] = useState<HybridTaskEvaluatorSelectionDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchHybridTaskEvaluatorSelections({ limit: 5 });
      setSelections(payload.selections);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load hybrid task evaluator selections");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = selections[0] ?? null;
  const rankedScreen = (latest?.screen_metrics?.ranked as Array<Record<string, unknown>> | undefined)?.[0];
  const rankedChallenge = (latest?.challenge_metrics?.ranked as Array<Record<string, unknown>> | undefined)?.[0];

  return (
    <div className="hybrid-task-evaluator-panel" data-testid="hybrid-task-evaluator-panel">
      <h2>Hybrid Task Evaluator Selection</h2>
      <p className="notice" data-testid="global-evaluator-unchanged-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>

      {loading ? <p className="muted">Loading hybrid task evaluator selection…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No hybrid task evaluator selections recorded yet.</p>
      ) : null}

      {latest ? (
        <dl className="candidate-secondary">
          <div>
            <dt>Deterministic gate version</dt>
            <dd data-testid="deterministic-gate-version">{latest.deterministic_gate_version ?? "—"}</dd>
          </div>
          <div>
            <dt>Aggregation policy</dt>
            <dd data-testid="aggregation-policy-version">{latest.aggregation_policy_version ?? "—"}</dd>
          </div>
          <div>
            <dt>Deterministic fixture result</dt>
            <dd data-testid="deterministic-fixture-status">{fixtureSummary(latest)}</dd>
          </div>
          <div>
            <dt>Semantic candidates</dt>
            <dd data-testid="semantic-candidates">
              {(latest.semantic_candidates ?? []).length
                ? (latest.semantic_candidates ?? []).map((c) => candidateLine(c)).join("; ")
                : "—"}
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
            <dt>Selected hybrid evaluator</dt>
            <dd data-testid="selected-candidate">{candidateLine(latest.selected_candidate)}</dd>
          </div>
          <div>
            <dt>Incumbent Truth Auditor</dt>
            <dd data-testid="incumbent-truth-auditor">{candidateLine(latest.incumbent_ta)}</dd>
          </div>
          <div>
            <dt>Pair holdout status</dt>
            <dd data-testid="pair-holdout-status">
              {latest.holdout_run_id ? (latest.pair_status ?? latest.terminal_decision ?? "—") : "not_run"}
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
        </dl>
      ) : null}
    </div>
  );
}
