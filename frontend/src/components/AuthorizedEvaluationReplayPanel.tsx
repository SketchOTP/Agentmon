"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type AnswerabilityGenerationEvaluationReplayDetail,
  fetchAnswerabilityGenerationEvaluationReplays,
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
  const id = candidate.candidate_id ?? "—";
  const provider = candidate.resolved_provider ?? "—";
  const model = candidate.concrete_resolved_model ?? candidate.requested_route_or_model ?? "—";
  return `${String(id)} (${String(provider)} / ${String(model)})`;
}

function conditionedSummary(
  bucket: Record<string, unknown> | undefined,
): string {
  if (!bucket) return "—";
  const eligible = num(bucket.eligible);
  const trusted = num(bucket.trusted_semantic_success);
  const deterministic = num(bucket.deterministic_success);
  const teValid = num(bucket.te_valid);
  const taValid = num(bucket.ta_valid);
  const bothPece = num(bucket.both_pece_trusted);
  return `eligible ${eligible}; trusted semantic ${trusted}; deterministic ${deterministic}; TE valid ${teValid}; TA valid ${taValid}; both PECE trusted ${bothPece}`;
}

function concordanceSummary(bucket: Record<string, unknown> | undefined): string {
  if (!bucket) return "—";
  const agree = num(bucket.agree);
  const eligible = num(bucket.eligible);
  const rate = pct(bucket.rate);
  return `${agree} / ${eligible} (${rate})`;
}

export default function AuthorizedEvaluationReplayPanel() {
  const [replays, setReplays] = useState<AnswerabilityGenerationEvaluationReplayDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchAnswerabilityGenerationEvaluationReplays({ limit: 5 });
      setReplays(payload.replays);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load authorized evaluation replay");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = replays[0] ?? null;

  const trustedSemanticSuccesses = latest
    ? `model ${num(latest.model_conditioned?.trusted_semantic_success)}; oracle ${num(latest.oracle_conditioned?.trusted_semantic_success)}`
    : "—";

  return (
    <div
      className="authorized-evaluation-replay-panel"
      data-testid="authorized-evaluation-replay-panel"
    >
      <h2>Authorized D-103 Evaluation Replay</h2>
      <p className="notice" data-testid="authorized-evaluation-replay-notice">
        {notice ??
          "Existing Main Agent answers were re-evaluated. No answer was regenerated or repaired."}
      </p>

      {loading ? <p className="muted">Loading authorized evaluation replay…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No authorized evaluation replays recorded yet.</p>
      ) : null}

      {latest ? (
        <>
          <dl className="candidate-summary">
            <div>
              <dt>Source comparison</dt>
              <dd data-testid="replay-source-comparison">
                {latest.source_comparison_id ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Authorization</dt>
              <dd data-testid="replay-authorization">
                {latest.authorization_id ?? "—"}
                {latest.authorization_claim_id
                  ? ` (claim ${latest.authorization_claim_id})`
                  : ""}
              </dd>
            </div>
            <div>
              <dt>Selected Task Evaluator</dt>
              <dd data-testid="replay-selected-task-evaluator">
                {identityLabel(latest.task_evaluator_identity)}
              </dd>
            </div>
            <div>
              <dt>Selected Truth Auditor</dt>
              <dd data-testid="replay-selected-truth-auditor">
                {identityLabel(latest.truth_auditor_identity)}
              </dd>
            </div>
            <div>
              <dt>Eligible answers</dt>
              <dd data-testid="replay-eligible-answers">{num(latest.eligible_answer_count)}</dd>
            </div>
            <div>
              <dt>Excluded answers</dt>
              <dd data-testid="replay-excluded-answers">{num(latest.excluded_answer_count)}</dd>
            </div>
          </dl>

          <h3>Model-conditioned replay results</h3>
          <p data-testid="replay-model-conditioned">{conditionedSummary(latest.model_conditioned)}</p>

          <h3>Oracle-conditioned replay results</h3>
          <p data-testid="replay-oracle-conditioned">{conditionedSummary(latest.oracle_conditioned)}</p>

          <h3>Direct arm</h3>
          <p data-testid="replay-direct-arm">
            accepted {String(latest.direct_arm?.accepted_answers ?? "—")};{" "}
            {String(latest.direct_arm?.semantic_metrics ?? "N/A — no rendered answers")}
          </p>

          <dl className="candidate-secondary">
            <div>
              <dt>Task Evaluator concordance</dt>
              <dd data-testid="replay-te-concordance">
                {concordanceSummary(latest.task_evaluator_concordance)}
              </dd>
            </div>
            <div>
              <dt>Truth Auditor concordance</dt>
              <dd data-testid="replay-ta-concordance">
                {concordanceSummary(latest.truth_auditor_concordance)}
              </dd>
            </div>
            <div>
              <dt>Trusted semantic successes</dt>
              <dd data-testid="replay-trusted-semantic-successes">{trustedSemanticSuccesses}</dd>
            </div>
            <div>
              <dt>Original terminal decision</dt>
              <dd data-testid="replay-original-terminal">
                {latest.original_terminal ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Audited replay decision</dt>
              <dd data-testid="replay-audited-terminal">
                {latest.audited_replay_terminal ?? "—"}
              </dd>
            </div>
            <div>
              <dt>Authorization consumption status</dt>
              <dd data-testid="replay-authorization-status">
                {latest.authorization_status ?? "—"}
              </dd>
            </div>
          </dl>
        </>
      ) : null}
    </div>
  );
}
