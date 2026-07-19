"use client";

import { useCallback, useEffect, useState } from "react";

import ContractEnforcementPanel from "@/components/ContractEnforcementPanel";
import SemanticAnswerRepresentationPanel from "@/components/SemanticAnswerRepresentationPanel";
import SemanticFramingPanel from "@/components/SemanticFramingPanel";
import AnswerabilityGenerationPanel from "@/components/AnswerabilityGenerationPanel";
import EvaluatorCalibrationPanel from "@/components/EvaluatorCalibrationPanel";
import EvaluatorCandidateSelectionPanel from "@/components/EvaluatorCandidateSelectionPanel";
import AuthorizedEvaluationReplayPanel from "@/components/AuthorizedEvaluationReplayPanel";
import EvaluatorTransferAuditPanel from "@/components/EvaluatorTransferAuditPanel";
import EvaluatorTransferRetestPanel from "@/components/EvaluatorTransferRetestPanel";
import TaskEvaluatorReselectionPanel from "@/components/TaskEvaluatorReselectionPanel";
import HybridTaskEvaluatorPanel from "@/components/HybridTaskEvaluatorPanel";
import TaskObligationAdjudicationPanel from "@/components/TaskObligationAdjudicationPanel";
import TaskVerificationPanel from "@/components/TaskVerificationPanel";
import TaskOutcomeShadowGovernancePanel from "@/components/TaskOutcomeShadowGovernancePanel";
import VerificationGovernanceReadinessPanel from "@/components/VerificationGovernanceReadinessPanel";
import ExactResponseAuthorityTrialPanel from "@/components/ExactResponseAuthorityTrialPanel";
import ExactResponseAuthorityCanaryPanel from "@/components/ExactResponseAuthorityCanaryPanel";
import ExactResponseProductionAuthorityPanel from "@/components/ExactResponseProductionAuthorityPanel";
import SemanticMicroOperationsPanel from "@/components/SemanticMicroOperationsPanel";
import TransportAdaptationPanel from "@/components/TransportAdaptationPanel";
import { PixelButton, PixelPanel } from "@/components/pixel";
import {
  type ProviderLabStatus,
  apiBaseUrl,
  fetchJson,
} from "@/lib/api";

import "../operator-pages.css";
import "./provider-lab.css";

function statusClass(status: string): string {
  return status === "connected" ? "status-pill status-ok" : "status-pill status-bad";
}

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export default function ProviderLabPage() {
  const [data, setData] = useState<ProviderLabStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [probing, setProbing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const status = await fetchJson<ProviderLabStatus>("/api/provider-lab/status");
      setData(status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Provider Lab status");
      setData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function rerunProbes() {
    setProbing(true);
    setError(null);
    try {
      await fetchJson("/api/provider-lab/probe", { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Probe run failed");
    } finally {
      setProbing(false);
    }
  }

  const roles = data ? Object.entries(data.providers_by_role) : [];
  const searchMode = data?.search_mode;

  return (
    <section className="provider-lab operator-page provider-lab-page">
      <header className="provider-lab-header">
        <div>
          <h1>Provider Lab</h1>
          <p className="provider-lab-lead page-lead">
            Live provider status, capability probes, and connection health from the AgentMon Brain API.
          </p>
        </div>
        <div className="provider-lab-actions">
          <PixelButton variant="ghost" onClick={() => void load()} disabled={loading}>
            Refresh
          </PixelButton>
          <PixelButton onClick={() => void rerunProbes()} disabled={probing}>
            {probing ? "Probing…" : "Re-run probes"}
          </PixelButton>
        </div>
      </header>

      <p className="provider-lab-api-hint">
        API: <code>{apiBaseUrl()}</code>
      </p>

      {error && (
        <div className="alert alert-error" role="alert">
          <strong>Connection error</strong>
          <p>{error}</p>
        </div>
      )}

      {searchMode && searchMode.mode === "keyword_only" && (
        <div className="alert alert-warn" role="alert">
          <strong>Embedding provider offline — search degraded</strong>
          <p>
            Semantic search is disabled. Brain search falls back to keyword-only matching.
            {searchMode.reason ? ` Reason: ${searchMode.reason}` : ""}
          </p>
        </div>
      )}

      {loading && !data && <p className="muted">Loading provider status…</p>}

      {data && (
        <>
          <PixelPanel title="Provider roles" testId="provider-lab-roles-panel">
            <div className="provider-grid">
            {roles.map(([role, roleStatus]) => (
              <article key={role} className="provider-card">
                <div className="provider-card-head">
                  <h2>{role}</h2>
                  <span className={statusClass(roleStatus.status)}>{roleStatus.status}</span>
                </div>
                <dl className="provider-meta">
                  <div>
                    <dt>Name</dt>
                    <dd>{roleStatus.provider.name}</dd>
                  </div>
                  <div>
                    <dt>Model</dt>
                    <dd>{roleStatus.provider.default_model || "—"}</dd>
                  </div>
                  <div>
                    <dt>Structured output</dt>
                    <dd>{roleStatus.provider.structured_output_mode}</dd>
                  </div>
                  <div>
                    <dt>Endpoint</dt>
                    <dd className="mono">{roleStatus.provider.base_url || "prompt-only"}</dd>
                  </div>
                  <div>
                    <dt>Last success</dt>
                    <dd>{formatTime(roleStatus.last_success)}</dd>
                  </div>
                  <div>
                    <dt>Last failure</dt>
                    <dd>{formatTime(roleStatus.last_failure)}</dd>
                  </div>
                  <div>
                    <dt>Avg latency</dt>
                    <dd>
                      {roleStatus.average_latency_ms != null
                        ? `${roleStatus.average_latency_ms} ms`
                        : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt>Failure rate</dt>
                    <dd>{(roleStatus.failure_rate * 100).toFixed(1)}%</dd>
                  </div>
                </dl>
                {roleStatus.latest_report && (
                  <details className="provider-report">
                    <summary>Latest capability report</summary>
                    <pre>{JSON.stringify(roleStatus.latest_report, null, 2)}</pre>
                  </details>
                )}
              </article>
            ))}
            </div>
          </PixelPanel>

          <section className="contract-enforcement-section" data-testid="contract-enforcement-section">
            <ContractEnforcementPanel />
          </section>

          <section className="transport-adaptation-section" data-testid="transport-adaptation-section">
            <TransportAdaptationPanel />
          </section>

          <section className="semantic-framing-section" data-testid="semantic-framing-section">
            <SemanticFramingPanel />
          </section>

          <section
            className="semantic-answer-representation-section"
            data-testid="semantic-answer-representation-section"
          >
            <SemanticAnswerRepresentationPanel />
          </section>

          <section
            className="semantic-micro-operations-section"
            data-testid="semantic-micro-operations-section"
          >
            <SemanticMicroOperationsPanel />
          </section>

          <section
            className="answerability-generation-section"
            data-testid="answerability-generation-section"
          >
            <AnswerabilityGenerationPanel />
          </section>

          <section
            className="evaluator-calibration-section"
            data-testid="evaluator-calibration-section"
          >
            <EvaluatorCalibrationPanel />
          </section>

          <section
            className="evaluator-candidate-selection-section"
            data-testid="evaluator-candidate-selection-section"
          >
            <EvaluatorCandidateSelectionPanel />
          </section>

          <section
            className="authorized-evaluation-replay-section"
            data-testid="authorized-evaluation-replay-section"
          >
            <AuthorizedEvaluationReplayPanel />
          </section>

          <section
            className="evaluator-transfer-audit-section"
            data-testid="evaluator-transfer-audit-section"
          >
            <EvaluatorTransferAuditPanel />
          </section>

          <section
            className="evaluator-transfer-retest-section"
            data-testid="evaluator-transfer-retest-section"
          >
            <EvaluatorTransferRetestPanel />
          </section>

          <section
            className="task-evaluator-reselection-section"
            data-testid="task-evaluator-reselection-section"
          >
            <TaskEvaluatorReselectionPanel />
          </section>

          <section
            className="hybrid-task-evaluator-section"
            data-testid="hybrid-task-evaluator-section"
          >
            <HybridTaskEvaluatorPanel />
          </section>

          <section
            className="task-obligation-adjudication-section"
            data-testid="task-obligation-adjudication-section"
          >
            <TaskObligationAdjudicationPanel />
          </section>

          <section
            className="task-verification-section"
            data-testid="task-verification-section"
          >
            <TaskVerificationPanel />
          </section>

          <section
            className="task-outcome-shadow-governance-section"
            data-testid="task-outcome-shadow-governance-section"
          >
            <TaskOutcomeShadowGovernancePanel />
          </section>

          <section
            className="verification-governance-readiness-section"
            data-testid="verification-governance-readiness-section"
          >
            <VerificationGovernanceReadinessPanel />
          </section>

          <section
            className="exact-response-authority-trial-section"
            data-testid="exact-response-authority-trial-section"
          >
            <ExactResponseAuthorityTrialPanel />
          </section>

          <section
            className="exact-response-authority-canary-section"
            data-testid="exact-response-authority-canary-section"
          >
            <ExactResponseAuthorityCanaryPanel />
            <ExactResponseProductionAuthorityPanel />
          </section>

          <PixelPanel title="Capability test history" testId="provider-lab-capability-history">
            {data.capability_test_history.length === 0 ? (
              <p className="muted">No capability tests recorded yet.</p>
            ) : (
              <div className="operator-table-wrap">
                <table className="capability-table ledger-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Provider</th>
                      <th>Test</th>
                      <th>Model</th>
                      <th>Result</th>
                      <th>Latency</th>
                      <th>Tier</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.capability_test_history.map((test) => (
                      <tr key={test.id}>
                        <td>{formatTime(test.tested_at)}</td>
                        <td className="mono">{test.provider_id}</td>
                        <td>{test.test_name}</td>
                        <td>{test.model_name}</td>
                        <td>
                          <span className={test.passed ? "status-pill status-ok" : "status-pill status-bad"}>
                            {test.passed ? "pass" : "fail"}
                          </span>
                        </td>
                        <td>{test.latency_ms != null ? `${test.latency_ms} ms` : "—"}</td>
                        <td>{test.capability_tier ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </PixelPanel>
        </>
      )}
    </section>
  );
}
