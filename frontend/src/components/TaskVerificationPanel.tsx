"use client";

import { useCallback, useEffect, useState } from "react";

import {
  type TaskVerificationDetail,
  fetchTaskVerifications,
} from "@/lib/api";

const DEFAULT_NOTICE =
  "Evidence-producing task verification replaces model-based Task Evaluator judgment. " +
  "Historical D-105–D-111 corpora and outcomes remain immutable. " +
  "Unverified means the system lacks sufficient objective proof. " +
  "It does not mean the task definitely passed or failed. " +
  "Model-only evaluator decisions are not authoritative verification evidence.";

const UNVERIFIED_EXPLANATION =
  "Unverified means the system lacks sufficient objective proof. It does not mean the task definitely passed or failed.";

const MODEL_ONLY_WARNING =
  "Model-only evaluator decisions are not authoritative verification evidence.";

const TERMINAL_STATES = [
  "verified_pass",
  "verified_fail",
  "unverified",
  "invalid_evidence",
  "verification_blocked",
] as const;

function requirementLine(req: Record<string, unknown>): string {
  const id = String(req.requirement_id ?? "—");
  const mode = String(req.verification_mode ?? "—");
  const crit = String(req.criticality ?? "—");
  const status = String(req.status ?? req.verification_status ?? "—");
  return `${id} (${mode}, ${crit}${status !== "—" ? `, ${status}` : ""})`;
}

function adapterLine(adapter: Record<string, unknown>): string {
  const id = String(adapter.adapter_id ?? "—");
  const version = String(adapter.adapter_version ?? "—");
  return `${id}@${version}`;
}

export default function TaskVerificationPanel() {
  const [verifications, setVerifications] = useState<TaskVerificationDetail[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchTaskVerifications({ limit: 5 });
      setVerifications(payload.verifications);
      setNotice(payload.notice ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load task verifications");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const latest = verifications[0] ?? null;
  const terminalState = String(latest?.terminal_state ?? "unverified");
  const plan = latest?.plan;
  const bundle = latest?.evidence_bundle;
  const researchStatus =
    latest?.research_line_status ??
    (latest?.research_line_closure?.status as string | undefined);

  return (
    <div className="task-verification-panel" data-testid="task-verification-panel">
      <h2>Task Verification</h2>

      <p className="notice" data-testid="global-evaluator-unchanged-notice">
        {notice ?? DEFAULT_NOTICE}
      </p>
      <p className="notice" data-testid="tv-unverified-explanation">
        {UNVERIFIED_EXPLANATION}
      </p>
      <p className="notice warning" data-testid="tv-model-only-warning">
        {MODEL_ONLY_WARNING}
      </p>

      {loading ? <p className="muted">Loading task verification…</p> : null}
      {error ? <p className="error">{error}</p> : null}

      {!loading && !error && !latest ? (
        <p className="muted">No task verifications recorded yet.</p>
      ) : null}

      {latest ? (
        <>
          <div className="tv-terminal-states" data-testid="tv-terminal-states">
            {TERMINAL_STATES.map((state) => (
              <span
                key={state}
                className={`tv-state ${state === terminalState ? "tv-state-active" : "tv-state-inactive"}`}
                data-testid={`tv-state-${state}`}
                aria-current={state === terminalState ? "true" : undefined}
              >
                {state.replace(/_/g, " ")}
              </span>
            ))}
          </div>

          <dl className="candidate-secondary">
            <div>
              <dt>Verification coverage</dt>
              <dd data-testid="tv-coverage">{latest.coverage ?? "—"}</dd>
            </div>
            <div>
              <dt>Verification plan</dt>
              <dd data-testid="tv-plan-summary">
                {plan?.plan_id ?? latest.plan_id ?? "—"} ({plan?.compiler_version ?? "—"};{" "}
                {String(plan?.requirement_count ?? plan?.requirements?.length ?? "—")} requirements)
              </dd>
            </div>
            <div>
              <dt>Plan requirements</dt>
              <dd data-testid="tv-plan-requirements">
                {(plan?.requirements ?? []).length
                  ? (plan?.requirements ?? []).map((r) => requirementLine(r)).join("; ")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Verifier adapters</dt>
              <dd data-testid="tv-verifier-adapters">
                {(latest.adapters ?? []).length
                  ? (latest.adapters ?? []).map((a) => adapterLine(a)).join("; ")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Evidence freshness</dt>
              <dd data-testid="tv-evidence-freshness">
                {bundle?.freshness ?? "—"}
                {bundle?.bundle_status ? ` (${bundle.bundle_status})` : ""}
              </dd>
            </div>
            <div>
              <dt>Evidence bundle</dt>
              <dd data-testid="tv-evidence-bundle">
                {bundle?.bundle_fingerprint ?? bundle?.bundle_id ?? "—"} (
                {String(bundle?.evidence_count ?? "—")} items)
              </dd>
            </div>
            <div>
              <dt>Verified requirements</dt>
              <dd data-testid="tv-verified-requirements">
                {(latest.verified_requirements ?? []).length
                  ? (latest.verified_requirements ?? []).map((r) => requirementLine(r)).join("; ")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Failed requirements</dt>
              <dd data-testid="tv-failed-requirements">
                {(latest.failed_requirements ?? []).length
                  ? (latest.failed_requirements ?? []).map((r) => requirementLine(r)).join("; ")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Unsupported requirements</dt>
              <dd data-testid="tv-unsupported-requirements">
                {(latest.unsupported_requirements ?? plan?.unsupported_requirements ?? []).length
                  ? (latest.unsupported_requirements ?? plan?.unsupported_requirements ?? [])
                      .map((r) => requirementLine(r))
                      .join("; ")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Final verification state</dt>
              <dd data-testid="tv-final-state">{terminalState.replace(/_/g, " ")}</dd>
            </div>
            <div>
              <dt>Research line status</dt>
              <dd data-testid="tv-research-line-status">{researchStatus ?? "—"}</dd>
            </div>
            {latest.reasons?.length ? (
              <div>
                <dt>Aggregation reasons</dt>
                <dd data-testid="tv-aggregation-reasons">{latest.reasons.join("; ")}</dd>
              </div>
            ) : null}
          </dl>
        </>
      ) : null}
    </div>
  );
}
